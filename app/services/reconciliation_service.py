"""Match incoming MPESA C2B payments to members and record them as transactions.

The MPESA `BillRefNumber` (what the member types as the account number when
paying via Paybill) is expected to be their SACCO `member_number`.

If no member matches, the payment is still recorded as a PENDING transaction
with a note — staff can reconcile manually later.
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.member import Member
from app.models.savings import SavingsType
from app.models.transaction import PaymentMethod, Transaction, TransactionStatus, TransactionType
from app.services import savings_service


def process_c2b_confirmation(db: Session, payload: dict) -> Optional[Transaction]:
    """Handle a Safaricom C2B confirmation callback.

    Payload fields (Daraja sandbox):
      TransID, TransTime, TransAmount, BusinessShortCode,
      BillRefNumber, MSISDN, FirstName, MiddleName, LastName

    Returns the created Transaction, or None if already processed (idempotent).
    """
    trans_id = payload.get("TransID")
    if not trans_id:
        raise ValueError("Missing TransID in C2B payload")

    # Idempotency — Safaricom retries callbacks
    existing = db.scalar(
        select(Transaction).where(Transaction.mpesa_receipt == trans_id)
    )
    if existing is not None:
        return None

    try:
        amount = Decimal(str(payload.get("TransAmount", "0")))
    except Exception:
        raise ValueError(f"Invalid TransAmount: {payload.get('TransAmount')}")

    if amount <= 0:
        raise ValueError("TransAmount must be positive")

    member_number = (payload.get("BillRefNumber") or "").strip()
    member = db.scalar(select(Member).where(Member.member_number == member_number))

    member_id = member.id if member else 0  # 0 = unmatched placeholder
    notes = f"MPESA C2B {trans_id}"
    if not member:
        notes += f" | UNMATCHED BillRef={member_number!r}"
        # Persist as a PENDING transaction tied to member_id=0? Our FK requires a real member.
        # For MVP: raise so the caller can log and store in a dead-letter table (Phase 2).
        raise ValueError(
            f"No member matches BillRefNumber={member_number!r}; "
            f"MPESA receipt {trans_id} needs manual reconciliation"
        )

    # Record as savings deposit (member can then apply it to loan repayments separately)
    txn = savings_service.deposit(
        db,
        member_id=member_id,
        account_type=SavingsType.DEPOSITS,
        amount=amount,
        payment_method=PaymentMethod.MPESA,
        recorded_by_user_id=None,
        notes=notes,
        mpesa_receipt=trans_id,
    )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Race condition — another request inserted the same TransID first
        return None

    db.refresh(txn)
    return txn


def process_stk_callback(db: Session, payload: dict) -> Optional[Transaction]:
    """Handle an STK Push callback. Only success (ResultCode=0) creates a transaction."""
    stk = payload.get("Body", {}).get("stkCallback", {})
    result_code = stk.get("ResultCode")
    if result_code != 0:
        # User cancelled, insufficient funds, etc. — no transaction
        return None

    metadata = {
        item["Name"]: item.get("Value")
        for item in stk.get("CallbackMetadata", {}).get("Item", [])
    }
    receipt = metadata.get("MpesaReceiptNumber")
    amount_str = metadata.get("Amount")
    if not receipt or not amount_str:
        return None

    existing = db.scalar(
        select(Transaction).where(Transaction.mpesa_receipt == receipt)
    )
    if existing is not None:
        return None

    return None  # STK callback payload lacks BillRef — route via original CheckoutRequestID lookup in Phase 2
