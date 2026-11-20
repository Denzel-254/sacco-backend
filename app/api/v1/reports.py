from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.loan import Loan, LoanSchedule, LoanStatus, ScheduleStatus
from app.models.member import Member, MemberStatus
from app.models.savings import SavingsAccount, SavingsType
from app.models.transaction import PaymentMethod, Transaction, TransactionType
from app.models.user import User

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/summary")
def summary(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """High-level SACCO health snapshot."""
    total_members = db.scalar(select(func.count(Member.id)).where(Member.status == MemberStatus.ACTIVE)) or 0
    total_savings = db.scalar(select(func.coalesce(func.sum(SavingsAccount.balance), 0))) or Decimal(0)
    active_loans_count = db.scalar(
        select(func.count(Loan.id)).where(Loan.status == LoanStatus.ACTIVE)
    ) or 0
    portfolio_outstanding = db.scalar(
        select(func.coalesce(func.sum(Loan.outstanding_balance), 0)).where(
            Loan.status == LoanStatus.ACTIVE
        )
    ) or Decimal(0)
    total_disbursed = db.scalar(
        select(func.coalesce(func.sum(Loan.principal), 0)).where(
            Loan.status.in_([LoanStatus.ACTIVE, LoanStatus.CLOSED])
        )
    ) or Decimal(0)
    overdue_installments = db.scalar(
        select(func.count(LoanSchedule.id)).where(LoanSchedule.status == ScheduleStatus.OVERDUE)
    ) or 0
    pending_loans = db.scalar(
        select(func.count(Loan.id)).where(Loan.status == LoanStatus.PENDING)
    ) or 0

    return {
        "total_members": int(total_members),
        "total_savings": str(total_savings),
        "active_loans": int(active_loans_count),
        "pending_loans": int(pending_loans),
        "overdue_installments": int(overdue_installments),
        "portfolio_outstanding": str(portfolio_outstanding),
        "total_disbursed": str(total_disbursed),
        "as_of": datetime.now(timezone.utc).date().isoformat(),
    }


@router.get("/income")
def income_statement(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    start: date | None = Query(None),
    end: date | None = Query(None),
):
    """Simple income statement: interest earned, fees collected.

    For MVP, we treat interest as the difference between total repayable and
    principal for closed loans, plus outstanding interest for active loans.
    True interest accrual requires an interest_accruals table — Phase 2.
    """
    start_dt = datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc) if start else None
    end_dt = datetime.combine(end, datetime.max.time(), tzinfo=timezone.utc) if end else None

    loans_q = select(Loan).where(Loan.status.in_([LoanStatus.ACTIVE, LoanStatus.CLOSED]))
    if start_dt:
        loans_q = loans_q.where(Loan.disbursed_at >= start)
    if end_dt:
        loans_q = loans_q.where(Loan.disbursed_at <= end)

    loans = list(db.scalars(loans_q))
    interest_earned = sum(
        (Decimal(l.total_repayable) - Decimal(l.principal) for l in loans if Decimal(l.total_repayable) > 0),
        Decimal(0),
    )

    deposits_total = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.transaction_type == TransactionType.SAVINGS_DEPOSIT,
            *([Transaction.occurred_at >= start_dt] if start_dt else []),
            *([Transaction.occurred_at <= end_dt] if end_dt else []),
        )
    ) or Decimal(0)

    repayments_total = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.transaction_type == TransactionType.LOAN_REPAYMENT,
            *([Transaction.occurred_at >= start_dt] if start_dt else []),
            *([Transaction.occurred_at <= end_dt] if end_dt else []),
        )
    ) or Decimal(0)

    withdrawals_total = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.transaction_type == TransactionType.SAVINGS_WITHDRAWAL,
            *([Transaction.occurred_at >= start_dt] if start_dt else []),
            *([Transaction.occurred_at <= end_dt] if end_dt else []),
        )
    ) or Decimal(0)

    disbursements_total = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.transaction_type == TransactionType.LOAN_DISBURSEMENT,
            *([Transaction.occurred_at >= start_dt] if start_dt else []),
            *([Transaction.occurred_at <= end_dt] if end_dt else []),
        )
    ) or Decimal(0)

    fees_total = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.transaction_type.in_(
                [TransactionType.FEE_PAYMENT, TransactionType.PENALTY_PAYMENT]
            ),
            *([Transaction.occurred_at >= start_dt] if start_dt else []),
            *([Transaction.occurred_at <= end_dt] if end_dt else []),
        )
    ) or Decimal(0)

    net_cash = (
        Decimal(deposits_total)
        + Decimal(repayments_total)
        + Decimal(fees_total)
        - Decimal(withdrawals_total)
        - Decimal(disbursements_total)
    )

    return {
        "period": {
            "start": str(start) if start else None,
            "end": str(end) if end else None,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "interest_earned": str(interest_earned),
        "deposits_received": str(deposits_total),
        "repayments_received": str(repayments_total),
        "fees_collected": str(fees_total),
        "withdrawals_paid": str(withdrawals_total),
        "disbursements_paid": str(disbursements_total),
        "net_cash_movement": str(net_cash),
        "sacco_name": "SakoBora SACCO",
    }


@router.get("/calendar")
def calendar(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    month: int | None = Query(None, ge=1, le=12),
    year: int | None = Query(None, ge=2000),
):
    """Live installment calendar for the selected month (defaults to today)."""
    today = datetime.now(timezone.utc).date()
    year = year or today.year
    month = month or today.month
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, month + 1, 1)

    rows = db.execute(
        select(
            LoanSchedule.due_date,
            LoanSchedule.amount_due,
            LoanSchedule.amount_paid,
            LoanSchedule.status,
            Loan.loan_number,
            Loan.member_id,
        )
        .join(Loan, Loan.id == LoanSchedule.loan_id)
        .where(LoanSchedule.due_date >= start, LoanSchedule.due_date < end)
        .order_by(LoanSchedule.due_date)
    ).all()

    events = [
        {
            "date": str(due),
            "title": f"{loan_number} installment",
            "amount": str(amount_due),
            "paid": str(amount_paid),
            "status": status.value if hasattr(status, "value") else str(status),
            "member_id": member_id,
        }
        for due, amount_due, amount_paid, status, loan_number, member_id in rows
    ]
    return {
        "year": year,
        "month": month,
        "today": str(today),
        "events": events,
    }


@router.get("/cashflow")
def cashflow(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    days: int = Query(30, ge=1, le=365),
):
    """Daily cash inflow/outflow for the last N days."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.execute(
        select(
            func.date(Transaction.occurred_at).label("day"),
            Transaction.transaction_type,
            func.coalesce(func.sum(Transaction.amount), 0).label("total"),
        )
        .where(Transaction.occurred_at >= since)
        .group_by(func.date(Transaction.occurred_at), Transaction.transaction_type)
    ).all()

    by_day: dict = {}
    for day, ttype, total in rows:
        d = str(day)
        if d not in by_day:
            by_day[d] = {"in": Decimal(0), "out": Decimal(0), "date": d}
        if ttype in (TransactionType.SAVINGS_DEPOSIT, TransactionType.LOAN_REPAYMENT):
            by_day[d]["in"] += Decimal(total)
        elif ttype in (TransactionType.SAVINGS_WITHDRAWAL, TransactionType.LOAN_DISBURSEMENT):
            by_day[d]["out"] += Decimal(total)

    series = sorted(by_day.values(), key=lambda x: x["date"])
    return [
        {"date": item["date"], "inflow": str(item["in"]), "outflow": str(item["out"])}
        for item in series
    ]
