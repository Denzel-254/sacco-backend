from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.models.loan import Loan, LoanStatus, ScheduleStatus
from app.models.savings import SavingsAccount, SavingsType
from app.models.transaction import PaymentMethod, Transaction, TransactionType
from app.services import loan_service


def _login(client, admin_user):
    r = client.post(
        "/api/v1/auth/login",
        json={"email": admin_user.email, "password": "Password123!"},
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _create_member(client, headers, name, phone):
    return client.post(
        "/api/v1/members",
        headers=headers,
        json={"full_name": name, "phone": phone},
    ).json()


def _setup_active_loan(client, headers, *, principal="1000.00", rate="0", term=10):
    m = _create_member(client, headers, "Repayer", "+254722000001")
    loan = client.post(
        "/api/v1/loans",
        headers=headers,
        json={
            "member_id": m["id"],
            "principal": principal,
            "interest_rate": rate,
            "term_months": term,
        },
    ).json()
    client.post(f"/api/v1/loans/{loan['id']}/approve", headers=headers)
    disb = client.post(
        f"/api/v1/loans/{loan['id']}/disburse",
        headers=headers,
        json={"disbursement_date": "2026-01-01"},
    ).json()
    return m, disb


def test_exact_first_installment_marks_paid(client, admin_user, db):
    headers = _login(client, admin_user)
    m, loan = _setup_active_loan(client, headers)

    # Zero-interest 1000 / 10 = 100 per installment
    r = client.post(
        f"/api/v1/loans/{loan['id']}/repay",
        headers=headers,
        json={"amount": "100.00", "payment_method": "cash"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert Decimal(body["transaction"]["amount"]) == Decimal("100.00")
    assert Decimal(body["excess_credited_to_savings"]) == Decimal("0.00")

    # First schedule row → PAID, second → PENDING
    rows = client.get(
        f"/api/v1/loans/{loan['id']}/schedule", headers=headers
    ).json()
    assert rows[0]["status"] == "paid"
    assert Decimal(rows[0]["amount_paid"]) == Decimal("100.00")
    assert rows[1]["status"] == "pending"

    # outstanding reduced
    loan_now = client.get(f"/api/v1/loans/{loan['id']}", headers=headers).json()
    assert Decimal(loan_now["outstanding_balance"]) == Decimal("900.00")
    assert loan_now["status"] == "active"


def test_partial_payment_marks_partial(client, admin_user):
    headers = _login(client, admin_user)
    _, loan = _setup_active_loan(client, headers)

    r = client.post(
        f"/api/v1/loans/{loan['id']}/repay",
        headers=headers,
        json={"amount": "50.00", "payment_method": "cash"},
    )
    assert r.status_code == 200

    rows = client.get(
        f"/api/v1/loans/{loan['id']}/schedule", headers=headers
    ).json()
    assert rows[0]["status"] == "partial"
    assert Decimal(rows[0]["amount_paid"]) == Decimal("50.00")
    assert rows[1]["status"] == "pending"


def test_overpayment_rolls_to_next_installment(client, admin_user):
    headers = _login(client, admin_user)
    _, loan = _setup_active_loan(client, headers)

    # Pay 250 against 100-per-installment: 100+100 paid, 50 partial on third
    r = client.post(
        f"/api/v1/loans/{loan['id']}/repay",
        headers=headers,
        json={"amount": "250.00", "payment_method": "cash"},
    )
    assert r.status_code == 200

    rows = client.get(
        f"/api/v1/loans/{loan['id']}/schedule", headers=headers
    ).json()
    assert rows[0]["status"] == "paid"
    assert rows[1]["status"] == "paid"
    assert rows[2]["status"] == "partial"
    assert Decimal(rows[2]["amount_paid"]) == Decimal("50.00")

    loan_now = client.get(f"/api/v1/loans/{loan['id']}", headers=headers).json()
    assert Decimal(loan_now["outstanding_balance"]) == Decimal("750.00")


def test_full_repayment_closes_loan(client, admin_user):
    headers = _login(client, admin_user)
    _, loan = _setup_active_loan(client, headers)

    r = client.post(
        f"/api/v1/loans/{loan['id']}/repay",
        headers=headers,
        json={"amount": "1000.00", "payment_method": "cash"},
    )
    assert r.status_code == 200, r.text

    loan_now = client.get(f"/api/v1/loans/{loan['id']}", headers=headers).json()
    assert loan_now["status"] == "closed"
    assert Decimal(loan_now["outstanding_balance"]) == Decimal("0.00")

    rows = client.get(
        f"/api/v1/loans/{loan['id']}/schedule", headers=headers
    ).json()
    assert all(s["status"] == "paid" for s in rows)


def test_overpayment_credits_excess_to_savings(client, admin_user):
    headers = _login(client, admin_user)
    m, loan = _setup_active_loan(client, headers)

    # Pay 1100 against 1000 loan → 100 excess credited to savings
    r = client.post(
        f"/api/v1/loans/{loan['id']}/repay",
        headers=headers,
        json={"amount": "1100.00", "payment_method": "cash"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert Decimal(body["excess_credited_to_savings"]) == Decimal("100.00")

    # Loan closed, no negative balance
    loan_now = client.get(f"/api/v1/loans/{loan['id']}", headers=headers).json()
    assert loan_now["status"] == "closed"
    assert Decimal(loan_now["outstanding_balance"]) == Decimal("0.00")

    # Savings balance: 1000 (disbursed in) + 100 (excess) = 1100
    bal = client.get(f"/api/v1/savings/{m['id']}/deposits", headers=headers).json()
    assert Decimal(bal["balance"]) == Decimal("1100.00")


def test_repay_closed_loan_rejected(client, admin_user):
    headers = _login(client, admin_user)
    _, loan = _setup_active_loan(client, headers)

    client.post(
        f"/api/v1/loans/{loan['id']}/repay",
        headers=headers,
        json={"amount": "1000.00", "payment_method": "cash"},
    )

    r = client.post(
        f"/api/v1/loans/{loan['id']}/repay",
        headers=headers,
        json={"amount": "10.00", "payment_method": "cash"},
    )
    assert r.status_code == 400
    assert "closed" in r.json()["detail"].lower()


def test_total_paid_equals_total_repayable_after_full_series(client, admin_user):
    """The core invariant: every cent of total_repayable is accounted for."""
    headers = _login(client, admin_user)
    m, loan = _setup_active_loan(
        client, headers, principal="12000.00", rate="12", term=12
    )
    total = Decimal(loan["total_repayable"])

    schedule = client.get(
        f"/api/v1/loans/{loan['id']}/schedule", headers=headers
    ).json()
    paid_so_far = Decimal("0")
    for sched in schedule:
        due = Decimal(sched["amount_due"]) - Decimal(sched["amount_paid"])
        if due <= 0:
            continue
        r = client.post(
            f"/api/v1/loans/{loan['id']}/repay",
            headers=headers,
            json={"amount": str(due), "payment_method": "cash"},
        )
        assert r.status_code == 200, r.text
        paid_so_far += due

    assert paid_so_far == total

    final = client.get(f"/api/v1/loans/{loan['id']}", headers=headers).json()
    assert final["status"] == "closed"
    assert Decimal(final["outstanding_balance"]) == Decimal("0.00")


def test_concurrent_repayments_cannot_double_apply(admin_user, db):
    """Two simultaneous full repayments — one succeeds, one is rejected."""
    import os

    engine = create_engine(os.environ["DATABASE_URL"], future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    # Seed member + active loan directly
    s0 = SessionLocal()
    try:
        from app.models.member import Member, MemberStatus

        m = Member(
            member_number="MBR-REPAY-1",
            full_name="Concurrent Repayer",
            phone="+254722999999",
            date_joined=date.today(),
            status=MemberStatus.ACTIVE,
        )
        s0.add(m)
        s0.commit()
        s0.refresh(m)

        from app.models.transaction import Transaction as _Tx
        from uuid import uuid4

        loan = Loan(
            loan_number="LON-CONC-1",
            member_id=m.id,
            principal=Decimal("1000.00"),
            interest_rate=Decimal("0"),
            term_months=10,
            total_repayable=Decimal("1000.00"),
            outstanding_balance=Decimal("1000.00"),
            status=LoanStatus.ACTIVE,
            disbursed_at=date(2026, 1, 1),
            maturity_date=date(2026, 11, 1),
        )
        s0.add(loan)
        s0.commit()
        s0.refresh(loan)
        loan_id = loan.id

        from app.models.loan import LoanSchedule
        from datetime import timedelta

        for i in range(1, 11):
            s0.add(
                LoanSchedule(
                    loan_id=loan.id,
                    installment_number=i,
                    due_date=date(2026, 1, 1) + timedelta(days=30 * i),
                    amount_due=Decimal("100.00"),
                    amount_paid=Decimal("0.00"),
                    status=ScheduleStatus.PENDING,
                )
            )
        s0.commit()
    finally:
        s0.close()

    results = []

    def try_repay():
        s = SessionLocal()
        try:
            txn, excess = loan_service.apply_repayment(
                s,
                loan_id=loan_id,
                amount=Decimal("1000.00"),
                payment_method=PaymentMethod.CASH,
                recorded_by_user_id=None,
            )
            s.commit()
            return ("ok", txn.reference)
        except ValueError as e:
            s.rollback()
            return ("error", str(e))
        finally:
            s.close()

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=2) as ex:
        f1 = ex.submit(try_repay)
        f2 = ex.submit(try_repay)
        results = [f1.result(), f2.result()]

    successes = [r for r in results if r[0] == "ok"]
    failures = [r for r in results if r[0] == "error"]
    assert len(successes) == 1, f"Expected exactly 1 success, got {results}"
    assert len(failures) == 1

    # Final state: closed, zero balance
    check = SessionLocal()
    try:
        loan = check.get(Loan, loan_id)
        assert loan.status == LoanStatus.CLOSED
        assert Decimal(loan.outstanding_balance) == Decimal("0.00")
    finally:
        check.close()
