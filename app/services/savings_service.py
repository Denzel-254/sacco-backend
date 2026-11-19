from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.savings import SavingsAccount, SavingsType
from app.models.transaction import PaymentMethod, Transaction, TransactionStatus, TransactionType


def _generate_reference(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def get_account(
    db: Session, member_id: int, account_type: SavingsType
) -> Optional[SavingsAccount]:
    return db.scalar(
        select(SavingsAccount).where(
            SavingsAccount.member_id == member_id,
            SavingsAccount.account_type == account_type,
        )
    )


def get_or_create_account(
    db: Session, member_id: int, account_type: SavingsType
) -> SavingsAccount:
    account = get_account(db, member_id, account_type)
    if account is not None:
        return account
    account = SavingsAccount(
        member_id=member_id, account_type=account_type, balance=Decimal("0.00")
    )
    db.add(account)
    db.flush()
    return account


def _lock_account(db: Session, account_id: int) -> SavingsAccount:
    return db.scalar(
        select(SavingsAccount).where(SavingsAccount.id == account_id).with_for_update()
    )


def deposit(
    db: Session,
    *,
    member_id: int,
    account_type: SavingsType,
    amount: Decimal,
    payment_method: PaymentMethod,
    recorded_by_user_id: Optional[int],
    notes: Optional[str] = None,
    mpesa_receipt: Optional[str] = None,
) -> Transaction:
    if amount <= 0:
        raise ValueError("Amount must be positive")

    account = get_or_create_account(db, member_id, account_type)
    account = _lock_account(db, account.id)
    account.balance = Decimal(account.balance) + amount

    txn = Transaction(
        reference=_generate_reference("DEP"),
        member_id=member_id,
        transaction_type=TransactionType.SAVINGS_DEPOSIT,
        payment_method=payment_method,
        status=TransactionStatus.COMPLETED,
        amount=amount,
        mpesa_receipt=mpesa_receipt,
        recorded_by_user_id=recorded_by_user_id,
        occurred_at=datetime.now(timezone.utc),
        notes=notes,
    )
    db.add(txn)
    return txn


def withdraw(
    db: Session,
    *,
    member_id: int,
    account_type: SavingsType,
    amount: Decimal,
    payment_method: PaymentMethod,
    recorded_by_user_id: Optional[int],
    notes: Optional[str] = None,
) -> Transaction:
    if amount <= 0:
        raise ValueError("Amount must be positive")

    account = get_account(db, member_id, account_type)
    if account is None:
        raise ValueError("No such savings account")

    account = _lock_account(db, account.id)
    if Decimal(account.balance) < amount:
        raise ValueError("Insufficient funds")

    account.balance = Decimal(account.balance) - amount

    txn = Transaction(
        reference=_generate_reference("WDR"),
        member_id=member_id,
        transaction_type=TransactionType.SAVINGS_WITHDRAWAL,
        payment_method=payment_method,
        status=TransactionStatus.COMPLETED,
        amount=amount,
        recorded_by_user_id=recorded_by_user_id,
        occurred_at=datetime.now(timezone.utc),
        notes=notes,
    )
    db.add(txn)
    return txn
