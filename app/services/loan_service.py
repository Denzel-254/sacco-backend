from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session, joinedload

from app.models.loan import Loan, LoanSchedule, LoanStatus, ScheduleStatus
from app.models.savings import SavingsType
from app.models.transaction import PaymentMethod, Transaction, TransactionStatus, TransactionType
from app.schemas.loan import LoanCreate
from app.services import savings_service

TWO_PLACES = Decimal("0.01")


def _money(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _next_loan_number(db: Session) -> str:
    seq_val = db.scalar(text("SELECT nextval('loan_number_seq')"))
    return f"LON-{int(seq_val):06d}"


def _monthly_installment(principal: Decimal, annual_rate: Decimal, term_months: int) -> Decimal:
    if annual_rate == 0:
        return _money(principal / Decimal(term_months))
    r = (annual_rate / Decimal(100)) / Decimal(12)
    n = Decimal(term_months)
    factor = (Decimal(1) + r) ** n
    return _money(principal * r * factor / (factor - Decimal(1)))


def _add_months(d: date, months: int) -> date:
    """Advance a date by N calendar months, preserving the day-of-month
    when possible and clamping only when the target month is shorter
    (e.g. Jan 31 + 1 month = Feb 28/29)."""
    import calendar
    y, m = d.year, d.month
    m += months
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    last_day = calendar.monthrange(y, m)[1]
    day = min(d.day, last_day)
    return date(y, m, day)


def build_schedule(
    principal: Decimal, annual_rate: Decimal, term_months: int, start_date: date
) -> tuple[list[dict], Decimal]:
    installment = _monthly_installment(principal, annual_rate, term_months)
    r = (annual_rate / Decimal(100)) / Decimal(12) if annual_rate > 0 else Decimal(0)

    balance = principal
    rows: list[dict] = []
    total = Decimal(0)
    for i in range(1, term_months + 1):
        due_date = _add_months(start_date, i)
        if i == term_months:
            amount_due = _money(balance)
        else:
            amount_due = _money(installment)

        interest_part = _money(balance * r) if r > 0 else Decimal(0)
        principal_part = _money(amount_due - interest_part)

        rows.append(
            {
                "installment_number": i,
                "due_date": due_date,
                "amount_due": amount_due,
            }
        )
        balance = _money(balance - principal_part)
        total += amount_due

    return rows, _money(total)


def create_loan(db: Session, data: LoanCreate) -> Loan:
    from app.services import member_service

    member_service.require_active_member(db, data.member_id)
    loan = Loan(
        loan_number=_next_loan_number(db),
        member_id=data.member_id,
        principal=data.principal,
        interest_rate=data.interest_rate,
        term_months=data.term_months,
        total_repayable=Decimal(0),
        outstanding_balance=Decimal(0),
        status=LoanStatus.PENDING,
        purpose=data.purpose,
        notes=data.notes,
    )
    db.add(loan)
    db.commit()
    db.refresh(loan)
    return get_loan(db, loan.id)


def approve_loan(db: Session, loan: Loan) -> Loan:
    from app.services import member_service

    if loan.status != LoanStatus.PENDING:
        raise ValueError(f"Cannot approve loan in status {loan.status.value}")
    member_service.require_active_member(db, loan.member_id)
    loan.status = LoanStatus.APPROVED
    db.commit()
    db.refresh(loan)
    return loan


def reject_loan(db: Session, loan: Loan) -> Loan:
    if loan.status != LoanStatus.PENDING:
        raise ValueError(f"Cannot reject loan in status {loan.status.value}")
    loan.status = LoanStatus.REJECTED
    db.commit()
    db.refresh(loan)
    return loan


def disburse_loan(
    db: Session,
    loan: Loan,
    *,
    disbursement_date: Optional[date],
    recorded_by_user_id: Optional[int],
) -> Transaction:
    from app.services import member_service

    if loan.status != LoanStatus.APPROVED:
        raise ValueError(f"Cannot disburse loan in status {loan.status.value}")
    member_service.require_active_member(db, loan.member_id)

    start = disbursement_date or date.today()
    rows, total_repayable = build_schedule(
        principal=loan.principal,
        annual_rate=loan.interest_rate,
        term_months=loan.term_months,
        start_date=start,
    )

    for row in rows:
        db.add(
            LoanSchedule(
                loan_id=loan.id,
                installment_number=row["installment_number"],
                due_date=row["due_date"],
                amount_due=row["amount_due"],
                amount_paid=Decimal(0),
                status=ScheduleStatus.PENDING,
            )
        )

    loan.total_repayable = total_repayable
    loan.outstanding_balance = total_repayable
    loan.status = LoanStatus.ACTIVE
    loan.disbursed_at = start
    loan.maturity_date = rows[-1]["due_date"]

    savings_service.deposit(
        db,
        member_id=loan.member_id,
        account_type=SavingsType.DEPOSITS,
        amount=loan.principal,
        payment_method=PaymentMethod.CASH,
        recorded_by_user_id=recorded_by_user_id,
        notes=f"Loan disbursement {loan.loan_number}",
    )

    txn = Transaction(
        reference=f"DIS-{uuid4().hex[:12].upper()}",
        member_id=loan.member_id,
        loan_id=loan.id,
        transaction_type=TransactionType.LOAN_DISBURSEMENT,
        payment_method=PaymentMethod.CASH,
        status=TransactionStatus.COMPLETED,
        amount=loan.principal,
        recorded_by_user_id=recorded_by_user_id,
        occurred_at=datetime.now(timezone.utc),
        notes=f"Loan {loan.loan_number} disbursement",
    )
    db.add(txn)

    from app.models.fee import FeeType
    from app.services import fee_service

    processing = fee_service.get_active(db, FeeType.PROCESSING)
    if processing:
        fee_service.charge_fee(
            db,
            member_id=loan.member_id,
            fee=processing,
            base_amount=loan.principal,
            loan_id=loan.id,
            payment_method=PaymentMethod.CASH,
            recorded_by_user_id=recorded_by_user_id,
            notes=f"Processing fee {loan.loan_number}",
        )

    return txn


def list_loans(
    db: Session, skip: int = 0, limit: int = 100, status: Optional[LoanStatus] = None
) -> list[Loan]:
    stmt = (
        select(Loan)
        .options(joinedload(Loan.member))
        .order_by(Loan.id.desc())
    )
    if status is not None:
        stmt = stmt.where(Loan.status == status)
    return list(db.scalars(stmt.offset(skip).limit(limit)).unique())


def get_loan(db: Session, loan_id: int) -> Optional[Loan]:
    return db.scalar(
        select(Loan).options(joinedload(Loan.member)).where(Loan.id == loan_id)
    )


# ---------------------------------------------------------------------------
# Repayments
# ---------------------------------------------------------------------------

def _lock_loan(db: Session, loan_id: int) -> Optional[Loan]:
    """SELECT ... FOR UPDATE on the loan row — serializes concurrent repayments."""
    return db.scalar(
        select(Loan).where(Loan.id == loan_id).with_for_update()
    )


def apply_repayment(
    db: Session,
    loan_id: int,
    *,
    amount: Decimal,
    payment_method: PaymentMethod,
    recorded_by_user_id: Optional[int],
    notes: Optional[str] = None,
    mpesa_receipt: Optional[str] = None,
) -> tuple[Transaction, Decimal]:
    """Apply a repayment against a loan.

    Returns (transaction, excess_credited_to_savings).

    Behaviour:
    - Walks schedule oldest-first, filling installments until the payment is
      exhausted.
    - If the payment exceeds the total outstanding balance, the loan closes
      and the excess is credited to the member's deposits savings account.
    - Partial payments leave installments in PARTIAL status.
    """
    amount = _money(amount)
    if amount <= 0:
        raise ValueError("Amount must be positive")

    loan = _lock_loan(db, loan_id)
    if loan is None:
        raise ValueError("Loan not found")
    if loan.status != LoanStatus.ACTIVE:
        raise ValueError(f"Cannot repay loan in status {loan.status.value}")

    remaining = amount
    excess = Decimal("0.00")

    # Fetch schedule under the same transaction. We do NOT FOR UPDATE the
    # schedule rows because we already hold a lock on the loan row, which
    # serializes all writers to this loan's schedule (every schedule write
    # goes through this function).
    schedules = list(
        db.scalars(
            select(LoanSchedule)
            .where(LoanSchedule.loan_id == loan.id)
            .order_by(LoanSchedule.installment_number)
        )
    )

    for sched in schedules:
        if remaining <= 0:
            break
        due = _money(Decimal(sched.amount_due) - Decimal(sched.amount_paid))
        if due <= 0:
            continue

        applied = _money(min(remaining, due))
        sched.amount_paid = _money(Decimal(sched.amount_paid) + applied)
        remaining = _money(remaining - applied)

        if Decimal(sched.amount_paid) >= Decimal(sched.amount_due):
            sched.status = ScheduleStatus.PAID
        else:
            sched.status = ScheduleStatus.PARTIAL

    # If we've filled all installments and there's still remaining amount,
    # it's an overpayment / early payoff.
    if remaining > 0:
        # Any overpayment becomes the excess — but first, use it to fully
        # clear the loan if outstanding_balance would go negative.
        loan.outstanding_balance = _money(
            Decimal(loan.outstanding_balance) - (amount - remaining)
        )
        excess = remaining
        remaining = Decimal("0.00")
        # Credit excess to member's savings
        savings_service.deposit(
            db,
            member_id=loan.member_id,
            account_type=SavingsType.DEPOSITS,
            amount=excess,
            payment_method=payment_method,
            recorded_by_user_id=recorded_by_user_id,
            notes=f"Overpayment on loan {loan.loan_number}",
        )
    else:
        loan.outstanding_balance = _money(
            Decimal(loan.outstanding_balance) - amount
        )

    # Close the loan when fully repaid
    if Decimal(loan.outstanding_balance) <= 0:
        loan.outstanding_balance = Decimal("0.00")
        loan.status = LoanStatus.CLOSED

    txn = Transaction(
        reference=f"REP-{uuid4().hex[:12].upper()}",
        member_id=loan.member_id,
        loan_id=loan.id,
        transaction_type=TransactionType.LOAN_REPAYMENT,
        payment_method=payment_method,
        status=TransactionStatus.COMPLETED,
        amount=amount,
        mpesa_receipt=mpesa_receipt,
        recorded_by_user_id=recorded_by_user_id,
        occurred_at=datetime.now(timezone.utc),
        notes=notes or f"Repayment on loan {loan.loan_number}",
    )
    db.add(txn)
    return txn, excess
