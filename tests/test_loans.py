from datetime import date
from decimal import Decimal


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


def test_schedule_generation_zero_interest():
    from app.services import loan_service

    rows, total = loan_service.build_schedule(
        principal=Decimal("1200.00"),
        annual_rate=Decimal("0"),
        term_months=12,
        start_date=date(2026, 1, 1),
    )
    assert len(rows) == 12
    assert total == Decimal("1200.00")
    assert all(r["amount_due"] == Decimal("100.00") for r in rows)


def test_schedule_generation_with_interest():
    from app.services import loan_service

    rows, total = loan_service.build_schedule(
        principal=Decimal("12000.00"),
        annual_rate=Decimal("12"),
        term_months=12,
        start_date=date(2026, 1, 1),
    )
    assert len(rows) == 12
    assert Decimal("12700") < total < Decimal("12900")
    assert sum(r["amount_due"] for r in rows) == total
    assert rows[0]["due_date"] == date(2026, 2, 1)
    assert rows[11]["due_date"] == date(2027, 1, 1)


def test_loan_create_approve_disburse_happy_path(client, admin_user):
    headers = _login(client, admin_user)
    m = _create_member(client, headers, "Borrower One", "+254711000001")

    r = client.post(
        "/api/v1/loans",
        headers=headers,
        json={
            "member_id": m["id"],
            "principal": "10000.00",
            "interest_rate": "12",
            "term_months": 10,
        },
    )
    assert r.status_code == 201, r.text
    loan = r.json()
    assert loan["status"] == "pending"
    loan_id = loan["id"]

    r = client.post(f"/api/v1/loans/{loan_id}/approve", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "approved"

    r = client.post(
        f"/api/v1/loans/{loan_id}/disburse",
        headers=headers,
        json={"disbursement_date": "2026-01-01"},
    )
    assert r.status_code == 200, r.text
    disbursed = r.json()
    assert disbursed["status"] == "active"
    assert Decimal(disbursed["total_repayable"]) > Decimal("10000")
    assert Decimal(disbursed["outstanding_balance"]) == Decimal(disbursed["total_repayable"])
    assert disbursed["maturity_date"] is not None

    sched = client.get(f"/api/v1/loans/{loan_id}/schedule", headers=headers).json()
    assert len(sched) == 10
    assert all(s["status"] == "pending" for s in sched)

    bal = client.get(f"/api/v1/savings/{m['id']}/deposits", headers=headers).json()
    assert Decimal(bal["balance"]) == Decimal("10000.00")


def test_disburse_requires_approved_status(client, admin_user):
    headers = _login(client, admin_user)
    m = _create_member(client, headers, "Borrower Two", "+254711000002")
    loan = client.post(
        "/api/v1/loans",
        headers=headers,
        json={
            "member_id": m["id"],
            "principal": "5000.00",
            "interest_rate": "10",
            "term_months": 5,
        },
    ).json()

    r = client.post(
        f"/api/v1/loans/{loan['id']}/disburse", headers=headers, json={}
    )
    assert r.status_code == 400
    detail = r.json()["detail"].lower()
    assert "cannot disburse" in detail


def test_reject_pending_loan(client, admin_user):
    headers = _login(client, admin_user)
    m = _create_member(client, headers, "Borrower Three", "+254711000003")
    loan = client.post(
        "/api/v1/loans",
        headers=headers,
        json={
            "member_id": m["id"],
            "principal": "3000.00",
            "interest_rate": "0",
            "term_months": 3,
        },
    ).json()

    r = client.post(f"/api/v1/loans/{loan['id']}/reject", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"


def test_loan_requires_auth(client):
    r = client.post(
        "/api/v1/loans",
        json={"member_id": 1, "principal": "100", "interest_rate": "0", "term_months": 1},
    )
    assert r.status_code == 401
