from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.fee import FeeType
from app.models.loan import CollectionNote, Loan, LoanSchedule, LoanStatus, ScheduleStatus
from app.models.transaction import PaymentMethod
from app.services import fee_service, sms_service


DEFAULT_AFTER_OVERDUE = 3


def scan_overdue(db: Session, *, recorded_by_user_id: Optional[int] = None) -> dict:
    """Mark past-due installments, apply late penalties, default stubborn loans."""
    today = date.today()
    marked = 0
    penalties = 0
    defaulted = 0

    fee_service.ensure_default_fees(db)
    penalty_fee = fee_service.get_active(db, FeeType.PENALTY)

    rows = list(
        db.scalars(
            select(LoanSchedule)
            .options(joinedload(LoanSchedule.loan).joinedload(Loan.member))
            .where(
                LoanSchedule.status.in_([ScheduleStatus.PENDING, ScheduleStatus.PARTIAL, ScheduleStatus.OVERDUE]),
                LoanSchedule.due_date < today,
            )
        ).unique()
    )

    touched_loans: set[int] = set()
    for sched in rows:
        loan = sched.loan
        if loan is None or loan.status not in (LoanStatus.ACTIVE, LoanStatus.DEFAULTED):
            continue
        remaining = Decimal(sched.amount_due) - Decimal(sched.amount_paid)
        if remaining <= 0:
            continue
        if sched.status != ScheduleStatus.OVERDUE:
            sched.status = ScheduleStatus.OVERDUE
            marked += 1
        if penalty_fee and not sched.penalty_applied:
            fee_service.charge_fee(
                db,
                member_id=loan.member_id,
                fee=penalty_fee,
                base_amount=remaining,
                loan_id=loan.id,
                payment_method=PaymentMethod.CASH,
                recorded_by_user_id=recorded_by_user_id,
                notes=f"Late penalty {loan.loan_number} inst {sched.installment_number}",
            )
            sched.penalty_applied = True
            penalties += 1
        touched_loans.add(loan.id)

    for loan_id in touched_loans:
        count = db.scalar(
            select(func.count(LoanSchedule.id)).where(
                LoanSchedule.loan_id == loan_id,
                LoanSchedule.status == ScheduleStatus.OVERDUE,
            )
        ) or 0
        loan = db.get(Loan, loan_id)
        if (
            loan
            and loan.status == LoanStatus.ACTIVE
            and int(count) >= DEFAULT_AFTER_OVERDUE
        ):
            loan.status = LoanStatus.DEFAULTED
            defaulted += 1

    db.flush()
    return {"marked_overdue": marked, "penalties_applied": penalties, "loans_defaulted": defaulted}


def list_dues(db: Session, scope: str = "overdue") -> list[dict]:
    today = date.today()
    stmt = (
        select(LoanSchedule)
        .options(joinedload(LoanSchedule.loan).joinedload(Loan.member))
        .join(Loan, Loan.id == LoanSchedule.loan_id)
        .where(Loan.status.in_([LoanStatus.ACTIVE, LoanStatus.DEFAULTED]))
        .order_by(LoanSchedule.due_date)
    )
    if scope == "overdue":
        stmt = stmt.where(LoanSchedule.status == ScheduleStatus.OVERDUE)
    elif scope == "due_soon":
        stmt = stmt.where(
            LoanSchedule.status.in_([ScheduleStatus.PENDING, ScheduleStatus.PARTIAL]),
            LoanSchedule.due_date >= today,
            LoanSchedule.due_date <= today + timedelta(days=7),
        )
    elif scope == "defaulters":
        stmt = stmt.where(Loan.status == LoanStatus.DEFAULTED)
    else:
        stmt = stmt.where(
            LoanSchedule.status.in_(
                [ScheduleStatus.PENDING, ScheduleStatus.PARTIAL, ScheduleStatus.OVERDUE]
            )
        )

    items = []
    for sched in db.scalars(stmt).unique():
        loan = sched.loan
        member = loan.member if loan else None
        remaining = Decimal(sched.amount_due) - Decimal(sched.amount_paid)
        days = (today - sched.due_date).days if sched.due_date < today else 0
        items.append(
            {
                "loan_id": loan.id if loan else sched.loan_id,
                "loan_number": loan.loan_number if loan else "",
                "member_id": loan.member_id if loan else None,
                "member_name": member.full_name if member else None,
                "member_phone": member.phone if member else None,
                "installment_number": sched.installment_number,
                "due_date": sched.due_date,
                "amount_due": sched.amount_due,
                "amount_paid": sched.amount_paid,
                "outstanding": remaining,
                "status": sched.status.value,
                "days_overdue": days,
                "loan_status": loan.status.value if loan else "",
                "next_follow_up": loan.next_follow_up if loan else None,
            }
        )
    return items


def add_note(
    db: Session,
    loan: Loan,
    body: str,
    *,
    next_follow_up: Optional[date],
    user_id: Optional[int],
) -> CollectionNote:
    note = CollectionNote(
        loan_id=loan.id,
        body=body,
        next_follow_up=next_follow_up,
        created_by_user_id=user_id,
    )
    db.add(note)
    if next_follow_up:
        loan.next_follow_up = next_follow_up
    db.flush()
    return note


def list_notes(db: Session, loan_id: int) -> list[CollectionNote]:
    return list(
        db.scalars(
            select(CollectionNote)
            .where(CollectionNote.loan_id == loan_id)
            .order_by(CollectionNote.id.desc())
        )
    )


def mark_defaulted(db: Session, loan: Loan) -> Loan:
    if loan.status not in (LoanStatus.ACTIVE, LoanStatus.DEFAULTED):
        raise ValueError(f"Cannot default loan in status {loan.status.value}")
    loan.status = LoanStatus.DEFAULTED
    db.flush()
    return loan


def send_reminders(db: Session, scope: str = "overdue", dry_run: bool = False) -> dict:
    today = date.today()
    dues = list_dues(db, scope="overdue" if scope != "due_soon" else "due_soon")
    sent = 0
    skipped = 0
    samples = []
    for item in dues:
        phone = item.get("member_phone")
        if not phone:
            skipped += 1
            continue
        if scope == "due_soon":
            message = (
                f"SACCO reminder: installment {item['installment_number']} on loan "
                f"{item['loan_number']} is due {item['due_date']}. Amount KES {item['outstanding']}."
            )
        else:
            message = (
                f"SACCO: loan {item['loan_number']} installment {item['installment_number']} "
                f"is overdue by {item['days_overdue']} day(s). Please pay KES {item['outstanding']}."
            )
        samples.append({"phone": phone, "loan_number": item["loan_number"]})
        if not dry_run:
            sms_service.send_sms(phone, message)
        sent += 1
    return {"sent": sent, "skipped": skipped, "scope": scope, "dry_run": dry_run, "today": str(today), "samples": samples[:10]}
