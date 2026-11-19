from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict

from app.models.transaction import PaymentMethod, TransactionStatus, TransactionType


class TransactionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reference: str
    member_id: int
    loan_id: Optional[int] = None
    transaction_type: TransactionType
    payment_method: PaymentMethod
    status: TransactionStatus
    amount: Decimal
    mpesa_receipt: Optional[str] = None
    recorded_by_user_id: Optional[int] = None
    occurred_at: datetime
    notes: Optional[str] = None
    created_at: datetime
