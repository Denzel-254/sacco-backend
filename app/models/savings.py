import enum
from decimal import Decimal

from sqlalchemy import Enum, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import TimestampMixin


class SavingsType(str, enum.Enum):
    SHARES = "shares"
    DEPOSITS = "deposits"
    FIXED = "fixed"


class SavingsAccount(Base, TimestampMixin):
    __tablename__ = "savings_accounts"
    __table_args__ = (
        UniqueConstraint("member_id", "account_type", name="uq_savings_member_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(
        ForeignKey("members.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    account_type: Mapped[SavingsType] = mapped_column(
        Enum(SavingsType, name="savings_type"), nullable=False
    )
    balance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )

    member = relationship("Member", lazy="select")
