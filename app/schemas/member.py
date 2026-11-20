from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.member import MemberStatus
from app.schemas.loan import LoanRead
from app.schemas.savings import SavingsAccountRead
from app.schemas.transaction import TransactionRead


class MemberCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
    phone: str = Field(min_length=10, max_length=20)
    email: Optional[str] = None
    national_id: Optional[str] = Field(default=None, max_length=32)
    date_joined: Optional[date] = None
    notes: Optional[str] = None


class MemberUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    phone: Optional[str] = Field(default=None, min_length=10, max_length=20)
    email: Optional[str] = None
    national_id: Optional[str] = None
    status: Optional[MemberStatus] = None
    notes: Optional[str] = None


class MemberSuspendRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


class MemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    member_number: str
    full_name: str
    phone: str
    email: Optional[str] = None
    national_id: Optional[str] = None
    date_joined: date
    status: MemberStatus
    notes: Optional[str] = None
    created_at: datetime
    savings_balance: Decimal = Decimal("0.00")
    shares_balance: Decimal = Decimal("0.00")
    active_loans: int = 0
    outstanding_loans: Decimal = Decimal("0.00")


class MemberProfile(BaseModel):
    member: MemberRead
    savings: list[SavingsAccountRead] = []
    loans: list[LoanRead] = []
    recent_transactions: list[TransactionRead] = []
