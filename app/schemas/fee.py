from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.fee import FeeType


class FeeCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    fee_type: FeeType
    fixed_amount: Optional[Decimal] = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    percentage: Optional[Decimal] = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    is_active: bool = True


class FeeUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    fixed_amount: Optional[Decimal] = None
    percentage: Optional[Decimal] = None
    is_active: Optional[bool] = None


class FeeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    fee_type: FeeType
    fixed_amount: Optional[Decimal] = None
    percentage: Optional[Decimal] = None
    is_active: bool
