import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.models.audit_log import AuditLog
from app.models.savings import SavingsAccount, SavingsType
from app.services import savings_service


def _login(client, admin_user):
    r = client.post(
        "/api/v1/auth/login",
        json={"email": admin_user.email, "password": "Password123!"},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _create_member(client, headers, name, phone):
    r = client.post(
        "/api/v1/members",
        headers=headers,
        json={"full_name": name, "phone": phone},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_create_member_assigns_member_number(client, admin_user):
    headers = _login(client, admin_user)
    m = _create_member(client, headers, "Jane Wanjiru", "+254700000001")
    assert m["member_number"].startswith("MBR")
    assert "-" not in m["member_number"]
    assert m["full_name"] == "Jane Wanjiru"


def test_list_members(client, admin_user):
    headers = _login(client, admin_user)
    _create_member(client, headers, "Alice Mwangi", "+254700000001")
    _create_member(client, headers, "Brian Otieno", "+254700000002")
    r = client.get("/api/v1/members", headers=headers)
    assert r.status_code == 200
    assert len(r.json()) == 2


def test_deposit_increases_balance_and_writes_audit(client, admin_user, db):
    headers = _login(client, admin_user)
    m = _create_member(client, headers, "Depositor", "+254700000003")
    member_id = m["id"]

    r = client.post(
        "/api/v1/savings/deposit",
        headers=headers,
        json={
            "member_id": member_id,
            "account_type": "deposits",
            "amount": "1000.00",
            "payment_method": "cash",
        },
    )
    assert r.status_code == 200, r.text
    txn = r.json()
    assert txn["transaction_type"] == "savings_deposit"
    assert Decimal(txn["amount"]) == Decimal("1000.00")

    acct = db.scalar(
        select(SavingsAccount).where(
            SavingsAccount.member_id == member_id,
            SavingsAccount.account_type == SavingsType.DEPOSITS,
        )
    )
    assert acct is not None
    assert Decimal(acct.balance) == Decimal("1000.00")

    logs = list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.entity_type == "savings_account",
                AuditLog.action == "deposit",
            )
        )
    )
    assert len(logs) == 1


def test_withdraw_without_account_returns_400(client, admin_user):
    headers = _login(client, admin_user)
    m = _create_member(client, headers, "Poor", "+254700000004")
    r = client.post(
        "/api/v1/savings/withdraw",
        headers=headers,
        json={"member_id": m["id"], "amount": "10.00", "payment_method": "cash"},
    )
    assert r.status_code == 400
    assert "No such savings account" in r.json()["detail"]


def test_withdraw_after_deposit_succeeds(client, admin_user):
    headers = _login(client, admin_user)
    m = _create_member(client, headers, "Saver", "+254700000005")
    mid = m["id"]

    client.post(
        "/api/v1/savings/deposit",
        headers=headers,
        json={"member_id": mid, "amount": "500.00", "payment_method": "cash"},
    )

    r = client.post(
        "/api/v1/savings/withdraw",
        headers=headers,
        json={"member_id": mid, "amount": "200.00", "payment_method": "cash"},
    )
    assert r.status_code == 200, r.text

    bal = client.get(f"/api/v1/savings/{mid}/deposits", headers=headers).json()
    assert Decimal(bal["balance"]) == Decimal("300.00")


def test_deposit_zero_rejected_by_schema(client, admin_user):
    headers = _login(client, admin_user)
    m = _create_member(client, headers, "Zero", "+254700000006")
    r = client.post(
        "/api/v1/savings/deposit",
        headers=headers,
        json={"member_id": m["id"], "amount": "0", "payment_method": "cash"},
    )
    assert r.status_code == 422


def test_concurrent_withdrawals_cannot_overdraw(admin_user, db):
    """Two simultaneous withdrawals of 80 against a 100 balance — exactly one succeeds."""
    engine = create_engine(os.environ["DATABASE_URL"], future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    # Seed member + funded account
    setup = SessionLocal()
    try:
        from app.models.member import Member, MemberStatus
        from datetime import date

        member = Member(
            member_number="MBR-CONC-1",
            full_name="Concurrent Test",
            phone="+254700000099",
            date_joined=date.today(),
            status=MemberStatus.ACTIVE,
        )
        setup.add(member)
        setup.commit()
        setup.refresh(member)
        mid = member.id

        setup.add(
            SavingsAccount(
                member_id=mid,
                account_type=SavingsType.DEPOSITS,
                balance=Decimal("100.00"),
            )
        )
        setup.commit()
    finally:
        setup.close()

    results = []

    def try_withdraw():
        s = SessionLocal()
        try:
            txn = savings_service.withdraw(
                s,
                member_id=mid,
                account_type=SavingsType.DEPOSITS,
                amount=Decimal("80.00"),
                payment_method=savings_service.PaymentMethod.CASH,
                recorded_by_user_id=None,
            )
            s.commit()
            return ("ok", txn.reference)
        except ValueError as e:
            s.rollback()
            return ("error", str(e))
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as ex:
        f1 = ex.submit(try_withdraw)
        f2 = ex.submit(try_withdraw)
        results = [f1.result(), f2.result()]

    successes = [r for r in results if r[0] == "ok"]
    failures = [r for r in results if r[0] == "error"]
    assert len(successes) == 1, f"Expected exactly 1 success, got {results}"
    assert len(failures) == 1
    assert "Insufficient funds" in failures[0][1]

    # Final balance must be 20, never negative
    check = SessionLocal()
    try:
        acct = check.scalar(
            select(SavingsAccount).where(
                SavingsAccount.member_id == mid,
                SavingsAccount.account_type == SavingsType.DEPOSITS,
            )
        )
        assert Decimal(acct.balance) == Decimal("20.00"), f"Balance is {acct.balance}"
    finally:
        check.close()


def test_suspend_member_blocks_deposits_and_loans(client, admin_user):
    headers = _login(client, admin_user)
    m = _create_member(client, headers, "Frozen Member", "+254700000099")
    member_id = m["id"]

    r = client.post(
        f"/api/v1/members/{member_id}/suspend",
        headers=headers,
        json={"reason": "Missed KYC review"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "suspended"
    assert "Missed KYC review" in (r.json().get("notes") or "")

    dep = client.post(
        "/api/v1/savings/deposit",
        headers=headers,
        json={
            "member_id": member_id,
            "account_type": "deposits",
            "amount": "500.00",
            "payment_method": "cash",
        },
    )
    assert dep.status_code == 400
    assert "suspended" in dep.json()["detail"].lower()

    loan = client.post(
        "/api/v1/loans",
        headers=headers,
        json={
            "member_id": member_id,
            "principal": "10000.00",
            "interest_rate": "12.00",
            "term_months": 6,
        },
    )
    assert loan.status_code == 400

    again = client.post(
        f"/api/v1/members/{member_id}/suspend",
        headers=headers,
        json={},
    )
    assert again.status_code == 400

    act = client.post(
        f"/api/v1/members/{member_id}/activate",
        headers=headers,
        json={"reason": "KYC cleared"},
    )
    assert act.status_code == 200, act.text
    assert act.json()["status"] == "active"

    dep2 = client.post(
        "/api/v1/savings/deposit",
        headers=headers,
        json={
            "member_id": member_id,
            "account_type": "deposits",
            "amount": "500.00",
            "payment_method": "cash",
        },
    )
    assert dep2.status_code == 200, dep2.text
