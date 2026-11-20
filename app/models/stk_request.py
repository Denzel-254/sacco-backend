from decimal import Decimal
from typing import Optional

from sqlalchemy import ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.base import TimestampMixin


class StkRequest(Base, TimestampMixin):
    __tablename__ = "stk_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkout_request_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    merchant_request_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    account_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    member_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("members.id", ondelete="SET NULL"), nullable=True
    )
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
