from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.savings import SavingsType
from app.models.transaction import PaymentMethod


class DepositRequest(BaseModel):
    member_id: int
    account_type: SavingsType = SavingsType.DEPOSITS
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    payment_method: PaymentMethod = PaymentMethod.CASH
    mpesa_receipt: Optional[str] = None
    notes: Optional[str] = None


class WithdrawRequest(BaseModel):
    member_id: int
    account_type: SavingsType = SavingsType.DEPOSITS
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    payment_method: PaymentMethod = PaymentMethod.CASH
    notes: Optional[str] = None


class SavingsAccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    member_id: int
    account_type: SavingsType
    balance: Decimal
