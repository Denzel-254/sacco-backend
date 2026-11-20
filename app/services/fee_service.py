from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.fee import Fee, FeeType
from app.models.loan import Loan
from app.models.transaction import PaymentMethod, Transaction, TransactionStatus, TransactionType


TWO = Decimal("0.01")


def _money(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def list_fees(db: Session, active_only: bool = False) -> list[Fee]:
    stmt = select(Fee).order_by(Fee.id)
    if active_only:
        stmt = stmt.where(Fee.is_active.is_(True))
    return list(db.scalars(stmt))


def ensure_default_fees(db: Session) -> list[Fee]:
    existing = list_fees(db)
    if existing:
        return existing
    defaults = [
        Fee(name="Membership joining fee", fee_type=FeeType.MEMBERSHIP, fixed_amount=Decimal("500.00"), is_active=True),
        Fee(name="Loan processing fee", fee_type=FeeType.PROCESSING, percentage=Decimal("2.00"), is_active=True),
        Fee(name="Late payment penalty", fee_type=FeeType.PENALTY, percentage=Decimal("5.00"), is_active=True),
    ]
    for fee in defaults:
        db.add(fee)
    db.flush()
    return defaults


def get_active(db: Session, fee_type: FeeType) -> Optional[Fee]:
    return db.scalar(
        select(Fee).where(Fee.fee_type == fee_type, Fee.is_active.is_(True)).order_by(Fee.id)
    )


def compute_amount(fee: Fee, base: Decimal) -> Decimal:
    amount = Decimal("0.00")
    if fee.fixed_amount:
        amount += Decimal(fee.fixed_amount)
    if fee.percentage:
        amount += _money(base * Decimal(fee.percentage) / Decimal("100"))
    return _money(amount)


def charge_fee(
    db: Session,
    *,
    member_id: int,
    fee: Fee,
    base_amount: Decimal,
    loan_id: Optional[int] = None,
    payment_method: PaymentMethod = PaymentMethod.CASH,
    recorded_by_user_id: Optional[int] = None,
    notes: Optional[str] = None,
) -> Optional[Transaction]:
    amount = compute_amount(fee, base_amount)
    if amount <= 0:
        return None

    txn_type = (
        TransactionType.PENALTY_PAYMENT
        if fee.fee_type == FeeType.PENALTY
        else TransactionType.FEE_PAYMENT
    )
    txn = Transaction(
        reference=f"FEE-{uuid4().hex[:12].upper()}",
        member_id=member_id,
        loan_id=loan_id,
        transaction_type=txn_type,
        payment_method=payment_method,
        status=TransactionStatus.COMPLETED,
        amount=amount,
        recorded_by_user_id=recorded_by_user_id,
        occurred_at=datetime.now(timezone.utc),
        notes=notes or fee.name,
    )
    db.add(txn)

    if loan_id and fee.fee_type in (FeeType.PROCESSING, FeeType.PENALTY):
        loan = db.get(Loan, loan_id)
        if loan is not None:
            loan.outstanding_balance = _money(Decimal(loan.outstanding_balance) + amount)
            if fee.fee_type == FeeType.PENALTY:
                loan.total_repayable = _money(Decimal(loan.total_repayable) + amount)

    return txn


def create_fee(db: Session, data) -> Fee:
    fee = Fee(**data.model_dump())
    db.add(fee)
    db.flush()
    return fee


def update_fee(db: Session, fee: Fee, data) -> Fee:
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(fee, key, value)
    db.flush()
    return fee
