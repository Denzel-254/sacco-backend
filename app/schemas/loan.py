from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.loan import LoanStatus, ScheduleStatus
from app.models.transaction import PaymentMethod


class LoanCreate(BaseModel):
    member_id: int
    principal: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    interest_rate: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    term_months: int = Field(gt=0, le=120)


class LoanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    loan_number: str
    member_id: int
    principal: Decimal
    interest_rate: Decimal
    term_months: int
    total_repayable: Decimal
    outstanding_balance: Decimal
    status: LoanStatus
    disbursed_at: Optional[date] = None
    maturity_date: Optional[date] = None
    created_at: datetime


class LoanScheduleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    loan_id: int
    installment_number: int
    due_date: date
    amount_due: Decimal
    amount_paid: Decimal
    status: ScheduleStatus


class DisburseRequest(BaseModel):
    disbursement_date: Optional[date] = None


class RepaymentRequest(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    payment_method: PaymentMethod = PaymentMethod.CASH
    mpesa_receipt: Optional[str] = None
    notes: Optional[str] = None


class RepaymentTransactionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reference: str
    loan_id: Optional[int] = None
    amount: Decimal
    payment_method: PaymentMethod
    occurred_at: datetime


class RepaymentResponse(BaseModel):
    transaction: RepaymentTransactionRead
    excess_credited_to_savings: Decimal
