from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class CollectionNoteCreate(BaseModel):
    body: str = Field(min_length=2, max_length=1000)
    next_follow_up: Optional[date] = None


class CollectionNoteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    loan_id: int
    body: str
    next_follow_up: Optional[date] = None
    created_by_user_id: Optional[int] = None
    created_at: datetime


class DueItem(BaseModel):
    loan_id: int
    loan_number: str
    member_id: int
    member_name: Optional[str] = None
    member_phone: Optional[str] = None
    installment_number: int
    due_date: date
    amount_due: Decimal
    amount_paid: Decimal
    outstanding: Decimal
    status: str
    days_overdue: int = 0
    loan_status: str
    next_follow_up: Optional[date] = None


class RemindRequest(BaseModel):
    scope: str = Field(default="overdue")  # overdue | due_soon
    dry_run: bool = False
