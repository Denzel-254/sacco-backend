"""MPESA integration tests — no live Daraja calls. httpx is monkeypatched."""
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.models.savings import SavingsAccount, SavingsType
from app.models.transaction import Transaction
from app.services import reconciliation_service


def _login(client, admin_user):
    r = client.post(
        "/api/v1/auth/login",
        json={"email": admin_user.email, "password": "Password123!"},
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_member(client, headers, phone="+254700000001"):
    r = client.post(
        "/api/v1/members",
        headers=headers,
        json={"full_name": "MPESA Test", "phone": phone},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_c2b_confirm_matched_member_creates_deposit(client, admin_user, db):
    """Simulate Safaricom confirming a Paybill payment for a real member."""
    headers = _login(client, admin_user)
    member = _make_member(client, headers)

    payload = {
        "TransactionType": "Pay Bill",
        "TransID": "TEST123ABC",
        "TransTime": "20260101120000",
        "TransAmount": "500.00",
        "BusinessShortCode": "174379",
        "BillRefNumber": member["member_number"],
        "MSISDN": "254700000001",
        "FirstName": "MPESA",
    }

    with patch(
        "app.api.v1.mpesa.sms_service.send_sms", return_value={"ok": True}
    ):
        r = client.post("/api/v1/lipa/c2b/confirm", json=payload)

    assert r.status_code == 200, r.text
    assert r.json()["ResultCode"] == 0

    # Transaction recorded
    txn = db.scalar(
        select(Transaction).where(Transaction.mpesa_receipt == "TEST123ABC")
    )
    assert txn is not None
    assert Decimal(txn.amount) == Decimal("500.00")
    assert txn.payment_method.value == "mpesa"

    # Savings balance increased
    acct = db.scalar(
        select(SavingsAccount).where(
            SavingsAccount.member_id == member["id"],
            SavingsAccount.account_type == SavingsType.DEPOSITS,
        )
    )
    assert Decimal(acct.balance) == Decimal("500.00")


def test_c2b_confirm_idempotent_on_retry(client, admin_user, db):
    """Safaricom retries — same TransID twice → only one transaction."""
    headers = _login(client, admin_user)
    member = _make_member(client, headers)

    payload = {
        "TransID": "RETRY123",
        "TransAmount": "100.00",
        "BillRefNumber": member["member_number"],
        "MSISDN": "254700000001",
    }

    with patch("app.api.v1.mpesa.sms_service.send_sms", return_value={"ok": True}):
        r1 = client.post("/api/v1/lipa/c2b/confirm", json=payload)
        r2 = client.post("/api/v1/lipa/c2b/confirm", json=payload)

    assert r1.status_code == 200
    assert r2.status_code == 200  # still 200 so Safaricom stops retrying

    txns = list(
        db.scalars(select(Transaction).where(Transaction.mpesa_receipt == "RETRY123"))
    )
    assert len(txns) == 1


def test_c2b_confirm_unmatched_member_returns_200_no_txn(client, admin_user, db):
    """Unknown BillRefNumber → 200 to Safaricom (don't retry), no transaction."""
    payload = {
        "TransID": "UNMATCHED1",
        "TransAmount": "999.00",
        "BillRefNumber": "MBR-999999",
        "MSISDN": "254700000099",
    }
    r = client.post("/api/v1/lipa/c2b/confirm", json=payload)
    assert r.status_code == 200

    txn = db.scalar(
        select(Transaction).where(Transaction.mpesa_receipt == "UNMATCHED1")
    )
    assert txn is None


def test_c2b_validate_returns_accept(client, admin_user):
    r = client.post("/api/v1/lipa/c2b/validate", json={})
    assert r.status_code == 200
    assert r.json()["ResultCode"] == 0


def test_c2b_confirm_matches_hyphenless_member_number(client, admin_user, db):
    headers = _login(client, admin_user)
    member = _make_member(client, headers)
    hyphenated = member["member_number"][:3] + "-" + member["member_number"][3:]
    payload = {
        "TransID": "HYPHEN1",
        "TransAmount": "250.00",
        "BillRefNumber": hyphenated,
        "MSISDN": "254700000001",
    }
    with patch("app.api.v1.mpesa.sms_service.send_sms", return_value={"ok": True}):
        r = client.post("/api/v1/lipa/c2b/confirm", json=payload)
    assert r.status_code == 200, r.text
    txn = db.scalar(select(Transaction).where(Transaction.mpesa_receipt == "HYPHEN1"))
    assert txn is not None
    assert txn.member_id == member["id"]


def test_stkpush_calls_daraja(client, admin_user):
    headers = _login(client, admin_user)
    member = _make_member(client, headers)
    with patch(
        "app.api.v1.mpesa.mpesa_service.stk_push",
        new=AsyncMock(return_value={
            "MerchantRequestID": "mock-1",
            "CheckoutRequestID": "ws_CO_mock",
            "ResponseCode": "0",
            "ResponseDescription": "Success",
        }),
    ):
        r = client.post(
            "/api/v1/lipa/stkpush",
            headers=headers,
            json={
                "phone": "254708374149",
                "amount": 100,
                "account_reference": member["member_number"],
            },
        )
    assert r.status_code == 200, r.text
    assert r.json()["ResponseCode"] == "0"


def test_sms_service_skips_when_unconfigured(monkeypatch):
    """When AT_API_KEY is empty, SMS silently skips — never raises."""
    from app.services import sms_service
    monkeypatch.setattr("app.core.config.settings.AT_API_KEY", "")
    sms_service._initialized = False
    result = sms_service.send_sms("+254700000000", "test")
    assert result.get("Skipped") is True
