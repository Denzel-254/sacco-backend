import enum
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, Date, Enum, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import TimestampMixin


class LoanStatus(str, enum.Enum):
    PENDING = "pending"              # application received
    APPROVED = "approved"            # awaiting disbursement
    ACTIVE = "active"                # disbursed, repaying
    CLOSED = "closed"                # fully repaid
    DEFAULTED = "defaulted"          # written off / overdue beyond threshold
    REJECTED = "rejected"


class ScheduleStatus(str, enum.Enum):
    PENDING = "pending"
    PARTIAL = "partial"
    PAID = "paid"
    OVERDUE = "overdue"
    WAIVED = "waived"


class Loan(Base, TimestampMixin):
    __tablename__ = "loans"

    id: Mapped[int] = mapped_column(primary_key=True)
    loan_number: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    member_id: Mapped[int] = mapped_column(
        ForeignKey("members.id", ondelete="RESTRICT"), index=True, nullable=False
    )

    principal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    interest_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)  # annual %
    term_months: Mapped[int] = mapped_column(Integer, nullable=False)
    total_repayable: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    outstanding_balance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    status: Mapped[LoanStatus] = mapped_column(
        Enum(LoanStatus, name="loan_status"), default=LoanStatus.PENDING, nullable=False
    )
    purpose: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    disbursed_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    maturity_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    next_follow_up: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    member = relationship("Member", lazy="select")
    schedules = relationship("LoanSchedule", back_populates="loan", cascade="all, delete-orphan")
    collection_notes = relationship(
        "CollectionNote", back_populates="loan", cascade="all, delete-orphan"
    )


class LoanSchedule(Base, TimestampMixin):
    __tablename__ = "loan_schedules"

    id: Mapped[int] = mapped_column(primary_key=True)
    loan_id: Mapped[int] = mapped_column(
        ForeignKey("loans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    installment_number: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    amount_due: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    amount_paid: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    status: Mapped[ScheduleStatus] = mapped_column(
        Enum(ScheduleStatus, name="schedule_status"),
        default=ScheduleStatus.PENDING,
        nullable=False,
    )
    penalty_applied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    loan = relationship("Loan", back_populates="schedules")


class CollectionNote(Base, TimestampMixin):
    __tablename__ = "collection_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    loan_id: Mapped[int] = mapped_column(
        ForeignKey("loans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    body: Mapped[str] = mapped_column(String(1000), nullable=False)
    next_follow_up: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    loan = relationship("Loan", back_populates="collection_notes")
