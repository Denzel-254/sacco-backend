"""Safaricom Daraja client — OAuth, C2B registration, STK Push.

Uses httpx directly (no SDK) so we control the exact HTTP shape and can
mock it cleanly in tests.
"""
import base64
from datetime import datetime
from typing import Optional

import httpx

from app.core.config import settings

SANDBOX_BASE = "https://sandbox.safaricom.co.ke"
PRODUCTION_BASE = "https://api.safaricom.co.ke"


def _base_url() -> str:
    return SANDBOX_BASE if settings.MPESA_ENV == "sandbox" else PRODUCTION_BASE


async def get_access_token() -> str:
    """OAuth token — cached by the caller (we fetch fresh here for simplicity)."""
    url = f"{_base_url()}/oauth/v1/generate?grant_type=client_credentials"
    auth = base64.b64encode(
        f"{settings.MPESA_CONSUMER_KEY}:{settings.MPESA_CONSUMER_SECRET}".encode()
    ).decode()
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(url, headers={"Authorization": f"Basic {auth}"})
        r.raise_for_status()
        return r.json()["access_token"]


async def register_c2b_urls(
    *, confirmation_url: str, validation_url: str, response_type: str = "Completed"
) -> dict:
    """Register C2B confirmation/validation URLs with Safaricom. Call once per shortcode."""
    token = await get_access_token()
    url = f"{_base_url()}/mpesa/c2b/v1/registerurl"
    payload = {
        "ShortCode": settings.MPESA_SHORTCODE,
        "ResponseType": response_type,
        "ConfirmationURL": confirmation_url,
        "ValidationURL": validation_url,
    }
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            url, json=payload, headers={"Authorization": f"Bearer {token}"}
        )
        r.raise_for_status()
        return r.json()


async def stk_push(
    *,
    phone: str,
    amount: int,
    account_reference: str,
    description: str,
    callback_url: str,
) -> dict:
    """Lipa Na M-PESA Online — prompts the phone for PIN entry."""
    token = await get_access_token()
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(
        f"{settings.MPESA_SHORTCODE}{settings.MPESA_PASSKEY}{timestamp}".encode()
    ).decode()

    payload = {
        "BusinessShortCode": settings.MPESA_SHORTCODE,
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": "CustomerPayBillOnline",
        "Amount": amount,
        "PartyA": phone,
        "PartyB": settings.MPESA_SHORTCODE,
        "PhoneNumber": phone,
        "CallBackURL": callback_url,
        "AccountReference": account_reference,
        "TransactionDesc": description,
    }
    url = f"{_base_url()}/mpesa/stkpush/v1/processrequest"
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            url, json=payload, headers={"Authorization": f"Bearer {token}"}
        )
        r.raise_for_status()
        return r.json()
