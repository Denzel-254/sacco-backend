import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.member import Member
from app.models.stk_request import StkRequest
from app.models.transaction import PaymentMethod, Transaction
from app.models.user import User
from app.services import member_service, mpesa_service, reconciliation_service, sms_service

logger = logging.getLogger(__name__)
# Daraja rejects callback URLs that contain the word "mpesa".
router = APIRouter(prefix="/lipa", tags=["mpesa"])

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


def _check_callback_secret(request: Request) -> None:
    secret = settings.MPESA_CALLBACK_SECRET
    if not secret:
        return
    if request.query_params.get("s") != secret:
        raise HTTPException(status_code=403, detail="bad secret")


def lipa_callback_url(path: str) -> str:
    base = (settings.PUBLIC_BASE_URL or "").rstrip("/")
    if not base:
        if settings.APP_ENV == "production":
            raise ValueError("PUBLIC_BASE_URL is required in production")
        base = "http://localhost:8000"
    url = f"{base}{settings.API_V1_PREFIX}/lipa{path}"
    if settings.MPESA_CALLBACK_SECRET:
        url = f"{url}?s={settings.MPESA_CALLBACK_SECRET}"
    return url


@router.post("/c2b/validate")
def c2b_validate(request: Request, payload: dict):
    ip = _client_ip(request)
    if ip not in SAFARICOM_IPS:
        logger.warning("C2B validate from IP: %s", ip)
    _check_callback_secret(request)
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


@router.post("/c2b/confirm")
def c2b_confirm(
    request: Request,
    payload: dict,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    ip = _client_ip(request)
    if ip not in SAFARICOM_IPS:
        logger.warning("C2B confirm from IP: %s", ip)
    _check_callback_secret(request)

    try:
        txn = reconciliation_service.process_c2b_confirmation(db, payload)
        if txn is not None:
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
async def stkpush(
    body: StkPushRequest,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    member = member_service.find_member_by_account_ref(db, body.account_reference)
    try:
        callback = lipa_callback_url("/stk/callback")
        result = await mpesa_service.stk_push(
            phone=body.phone,
            amount=body.amount,
            account_reference=member_service.normalize_account_ref(body.account_reference)
            or body.account_reference,
            description=body.description,
            callback_url=callback,
        )
    except Exception as e:
        logger.error("STK Push failed: %s", e)
        raise HTTPException(status_code=502, detail=f"Daraja error: {e}")

    checkout_id = result.get("CheckoutRequestID")
    if checkout_id:
        db.add(
            StkRequest(
                checkout_request_id=str(checkout_id),
                merchant_request_id=str(result.get("MerchantRequestID") or "") or None,
                account_reference=body.account_reference,
                member_id=member.id if member else None,
                phone=body.phone,
                amount=body.amount,
                status="pending",
            )
        )
        db.commit()
    return result


@router.post("/stk/callback")
def stk_callback(
    request: Request,
    payload: dict,
    db: Session = Depends(get_db),
):
    ip = _client_ip(request)
    if ip not in SAFARICOM_IPS:
        logger.warning("STK callback from IP: %s", ip)
    _check_callback_secret(request)
    try:
        reconciliation_service.process_stk_callback(db, payload)
    except Exception as e:
        logger.error("STK callback processing error: %s | payload=%s", e, payload)
        db.rollback()
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


@router.get("/transactions")
def list_mpesa_transactions(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    limit: int = 100,
):
    rows = db.execute(
        select(Transaction, Member.member_number, Member.full_name)
        .join(Member, Member.id == Transaction.member_id)
        .where(Transaction.payment_method == PaymentMethod.MPESA)
        .order_by(Transaction.id.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": t.id,
            "reference": t.reference,
            "member_id": t.member_id,
            "member_number": number,
            "member_name": name,
            "amount": str(t.amount),
            "mpesa_receipt": t.mpesa_receipt,
            "transaction_type": t.transaction_type.value,
            "status": t.status.value,
            "occurred_at": t.occurred_at.isoformat(),
            "notes": t.notes,
        }
        for t, number, name in rows
    ]
