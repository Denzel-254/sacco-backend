from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.savings import SavingsType
from app.models.user import User
from app.schemas.savings import DepositRequest, SavingsAccountRead, WithdrawRequest
from app.schemas.transaction import TransactionRead
from app.services import audit_service, member_service, savings_service

router = APIRouter(prefix="/savings", tags=["savings"])


def _client_meta(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


@router.post("/deposit", response_model=TransactionRead)
def deposit(
    body: DepositRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        member_service.require_active_member(db, body.member_id)
        txn = savings_service.deposit(
            db,
            member_id=body.member_id,
            account_type=body.account_type,
            amount=body.amount,
            payment_method=body.payment_method,
            recorded_by_user_id=user.id,
            notes=body.notes,
            mpesa_receipt=body.mpesa_receipt,
        )
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))

    ip, ua = _client_meta(request)
    audit_service.record(
        db,
        user_id=user.id,
        action="deposit",
        entity_type="savings_account",
        entity_id=body.member_id,
        new_value={
            "amount": str(body.amount),
            "account_type": body.account_type.value,
            "reference": txn.reference,
        },
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(txn)
    return txn


@router.post("/withdraw", response_model=TransactionRead)
def withdraw(
    body: WithdrawRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        member_service.require_active_member(db, body.member_id)
        txn = savings_service.withdraw(
            db,
            member_id=body.member_id,
            account_type=body.account_type,
            amount=body.amount,
            payment_method=body.payment_method,
            recorded_by_user_id=user.id,
            notes=body.notes,
        )
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))

    ip, ua = _client_meta(request)
    audit_service.record(
        db,
        user_id=user.id,
        action="withdraw",
        entity_type="savings_account",
        entity_id=body.member_id,
        new_value={
            "amount": str(body.amount),
            "account_type": body.account_type.value,
            "reference": txn.reference,
        },
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(txn)
    return txn


@router.get("/{member_id}/{account_type}", response_model=SavingsAccountRead)
def get_balance(
    member_id: int,
    account_type: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    try:
        atype = SavingsType(account_type)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid account type")

    account = savings_service.get_account(db, member_id, atype)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return account
