import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.db.session import get_db
from app.services import mpesa_service, reconciliation_service, sms_service

logger = logging.getLogger(__name__)
# Daraja rejects callback URLs that contain the word "mpesa".
router = APIRouter(prefix="/lipa", tags=["mpesa"])

# Safaricom's documented callback source IPs (2026).
SAFARICOM_IPS = {
    "196.201.214.200", "196.201.214.206", "196.201.213.114",
    "196.201.214.207", "196.201.214.208", "196.201.213.44",
    "196.201.212.127", "196.201.212.138", "196.201.212.129",
    "196.201.212.136", "196.201.212.74", "196.201.212.69",
}


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else ""


def _ip_allowed(request: Request) -> bool:
    if settings.APP_ENV != "production":
        return True  # dev/test bypass
    return _client_ip(request) in SAFARICOM_IPS


def _check_secret(request: Request) -> None:
    if settings.APP_ENV != "production":
        return
    if request.query_params.get("s") != settings.MPESA_CALLBACK_SECRET:
        raise HTTPException(status_code=403, detail="bad secret")


@router.post("/c2b/validate")
def c2b_validate(request: Request, payload: dict):
    """Validation callback — Safaricom asks 'should we accept this payment?'

    Return `{"ResultCode": 0}` to accept, `{"ResultCode": "C2B00012"}` to reject.
    MVP: accept all. Phase 2: reject unknown BillRefNumbers.
    """
    if not _ip_allowed(request):
        logger.warning("C2B validate from disallowed IP: %s", _client_ip(request))
        return {"ResultCode": 0, "ResultDesc": "Accepted"}
    _check_secret(request)

    # MVP accepts everything; reconciliation happens at confirmation time.
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


@router.post("/c2b/confirm")
def c2b_confirm(
    request: Request,
    payload: dict,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Confirmation callback — Safaricom says 'money arrived'.

    Always return 200 quickly so Safaricom doesn't retry. Any errors are
    logged and the callback is considered consumed.
    """
    if not _ip_allowed(request):
        logger.warning("C2B confirm from disallowed IP: %s", _client_ip(request))
        return {"ResultCode": 0, "ResultDesc": "Accepted"}
    _check_secret(request)

    try:
        txn = reconciliation_service.process_c2b_confirmation(db, payload)
        if txn is not None:
            # Fire SMS confirmation in the background
            phone = payload.get("MSISDN")
            if phone:
                background.add_task(
                    sms_service.send_sms,
                    phone,
                    f"SACCO: Received KES {payload.get('TransAmount')}. "
                    f"Ref {payload.get('TransID')}. Asante.",
                )
    except Exception as e:
        logger.error("C2B confirm processing error: %s | payload=%s", e, payload)
        db.rollback()

    return {"ResultCode": 0, "ResultDesc": "Accepted"}


class StkPushRequest(BaseModel):
    phone: str
    amount: int
    account_reference: str
    description: str = "SACCO repayment"


@router.post("/stkpush")
async def stkpush(body: StkPushRequest, request: Request):
    """Initiate STK Push to prompt member's phone for PIN."""
    if not _ip_allowed(request):
        raise HTTPException(status_code=403, detail="IP not allowed")

    try:
        result = await mpesa_service.stk_push(
            phone=body.phone,
            amount=body.amount,
            account_reference=body.account_reference,
            description=body.description,
            callback_url=f"https://yourdomain.com/api/v1/lipa/stk/callback",
        )
    except Exception as e:
        logger.error("STK Push failed: %s", e)
        raise HTTPException(status_code=502, detail=f"Daraja error: {e}")

    return result


@router.post("/stk/callback")
def stk_callback(
    request: Request,
    payload: dict,
    db: Session = Depends(get_db),
):
    if not _ip_allowed(request):
        logger.warning("STK callback from disallowed IP: %s", _client_ip(request))
        return {"ResultCode": 0, "ResultDesc": "Accepted"}
    _check_secret(request)
    try:
        reconciliation_service.process_stk_callback(db, payload)
    except Exception as e:
        logger.error("STK callback processing error: %s | payload=%s", e, payload)
        db.rollback()
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


@router.get("/transactions")
def list_mpesa_transactions(
    request: Request,
    db: Session = Depends(get_db),
    limit: int = 100,
):
    """List transactions that came in via MPESA (C2B or STK)."""
    from sqlalchemy import select
    from app.models.transaction import PaymentMethod, Transaction

    rows = list(
        db.scalars(
            select(Transaction)
            .where(Transaction.payment_method == PaymentMethod.MPESA)
            .order_by(Transaction.id.desc())
            .limit(limit)
        )
    )
    return [
        {
            "id": t.id,
            "reference": t.reference,
            "member_id": t.member_id,
            "amount": str(t.amount),
            "mpesa_receipt": t.mpesa_receipt,
            "transaction_type": t.transaction_type.value,
            "status": t.status.value,
            "occurred_at": t.occurred_at.isoformat(),
            "notes": t.notes,
        }
        for t in rows
    ]
