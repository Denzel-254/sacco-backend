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
    purpose: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=1000)


class LoanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    loan_number: str
    member_id: int
    member_name: Optional[str] = None
    member_number: Optional[str] = None
    principal: Decimal
    interest_rate: Decimal
    term_months: int
    total_repayable: Decimal
    outstanding_balance: Decimal
    status: LoanStatus
    purpose: Optional[str] = None
    notes: Optional[str] = None
    disbursed_at: Optional[date] = None
    maturity_date: Optional[date] = None
    next_follow_up: Optional[date] = None
    created_at: datetime

    @classmethod
    def from_loan(cls, loan) -> "LoanRead":
        member = getattr(loan, "member", None)
        data = cls.model_validate(loan)
        return data.model_copy(
            update={
                "member_name": getattr(member, "full_name", None),
                "member_number": getattr(member, "member_number", None),
            }
        )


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
