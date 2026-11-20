from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.member import Member
from app.models.transaction import PaymentMethod, Transaction, TransactionType
from app.models.user import User
from app.schemas.transaction import TransactionRead

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("")
def list_transactions(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    skip: int = 0,
    limit: int = Query(100, le=500),
    type_filter: TransactionType | None = None,
    method_filter: PaymentMethod | None = None,
    member_id: int | None = None,
):
    stmt = (
        select(Transaction, Member.full_name, Member.member_number)
        .join(Member, Member.id == Transaction.member_id)
        .order_by(Transaction.occurred_at.desc())
    )
    if type_filter:
        stmt = stmt.where(Transaction.transaction_type == type_filter)
    if method_filter:
        stmt = stmt.where(Transaction.payment_method == method_filter)
    if member_id:
        stmt = stmt.where(Transaction.member_id == member_id)

    rows = db.execute(stmt.offset(skip).limit(limit)).all()
    return [
        {
            **TransactionRead.model_validate(txn).model_dump(mode="json"),
            "member_name": name,
            "member_number": number,
        }
        for txn, name, number in rows
    ]
