from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, joinedload

from app.models.loan import Loan, LoanStatus
from app.models.member import Member, MemberStatus
from app.models.savings import SavingsAccount, SavingsType
from app.models.transaction import Transaction
from app.schemas.loan import LoanRead
from app.schemas.member import MemberCreate, MemberProfile, MemberRead, MemberUpdate
from app.schemas.savings import SavingsAccountRead
from app.schemas.transaction import TransactionRead


def _next_member_number(db: Session) -> str:
    seq_val = db.scalar(text("SELECT nextval('member_number_seq')"))
    return f"MBR{int(seq_val):06d}"


def normalize_account_ref(value: str | None) -> str:
    return "".join(ch for ch in (value or "").upper() if ch.isalnum())


def find_member_by_account_ref(db: Session, value: str | None) -> Optional[Member]:
    needle = normalize_account_ref(value)
    if not needle:
        return None
    return db.scalar(
        select(Member).where(
            func.replace(func.upper(Member.member_number), "-", "") == needle
        )
    )


def normalize_phone_digits(value: str | None) -> str:
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    if digits.startswith("0") and len(digits) == 10:
        digits = "254" + digits[1:]
    return digits


def find_member_by_phone_digits(db: Session, value: str | None) -> Optional[Member]:
    needle = normalize_phone_digits(value)
    if len(needle) < 9:
        return None
    tail = needle[-9:]
    for member in db.scalars(select(Member)):
        if normalize_phone_digits(member.phone).endswith(tail):
            return member
    return None


def create_member(db: Session, data: MemberCreate) -> Member:
    member = Member(
        member_number=_next_member_number(db),
        full_name=data.full_name,
        phone=data.phone,
        email=data.email,
        national_id=data.national_id,
        date_joined=data.date_joined or date.today(),
        status=MemberStatus.ACTIVE,
        notes=data.notes,
    )
    db.add(member)
    db.flush()

    from app.models.fee import FeeType
    from app.models.transaction import PaymentMethod
    from app.services import fee_service

    membership = fee_service.get_active(db, FeeType.MEMBERSHIP)
    if membership:
        fee_service.charge_fee(
            db,
            member_id=member.id,
            fee=membership,
            base_amount=Decimal("0.00"),
            payment_method=PaymentMethod.CASH,
            notes=f"Membership fee {member.member_number}",
        )

    db.commit()
    db.refresh(member)
    return member


def get_member(db: Session, member_id: int) -> Optional[Member]:
    return db.get(Member, member_id)


def require_active_member(db: Session, member_id: int) -> Member:
    member = get_member(db, member_id)
    if member is None:
        raise ValueError("Member not found")
    if member.status == MemberStatus.SUSPENDED:
        raise ValueError("Member is suspended and cannot transact")
    if member.status == MemberStatus.INACTIVE:
        raise ValueError("Member is inactive and cannot transact")
    return member


def _append_note(member: Member, line: str) -> None:
    stamp = date.today().isoformat()
    extra = f"[{stamp}] {line}".strip()
    if not extra:
        return
    existing = (member.notes or "").strip()
    combined = f"{existing}\n{extra}" if existing else extra
    member.notes = combined[:1000]


def suspend_member(db: Session, member: Member, reason: Optional[str] = None) -> Member:
    if member.status == MemberStatus.SUSPENDED:
        raise ValueError("Member is already suspended")
    member.status = MemberStatus.SUSPENDED
    note = "Suspended"
    if reason:
        note = f"Suspended: {reason}"
    _append_note(member, note)
    db.flush()
    return member


def activate_member(db: Session, member: Member, reason: Optional[str] = None) -> Member:
    if member.status == MemberStatus.ACTIVE:
        raise ValueError("Member is already active")
    member.status = MemberStatus.ACTIVE
    note = "Reactivated"
    if reason:
        note = f"Reactivated: {reason}"
    _append_note(member, note)
    db.flush()
    return member


def get_by_member_number(db: Session, member_number: str) -> Optional[Member]:
    return db.scalar(select(Member).where(Member.member_number == member_number))


def list_members(
    db: Session, skip: int = 0, limit: int = 100, status: Optional[MemberStatus] = None
) -> list[Member]:
    stmt = select(Member).order_by(Member.id)
    if status is not None:
        stmt = stmt.where(Member.status == status)
    return list(db.scalars(stmt.offset(skip).limit(limit)))


def _balances_for(db: Session, member_ids: list[int]) -> dict[int, dict]:
    out = {
        mid: {
            "savings_balance": Decimal("0.00"),
            "shares_balance": Decimal("0.00"),
            "active_loans": 0,
            "outstanding_loans": Decimal("0.00"),
        }
        for mid in member_ids
    }
    if not member_ids:
        return out

    for member_id, account_type, balance in db.execute(
        select(SavingsAccount.member_id, SavingsAccount.account_type, SavingsAccount.balance).where(
            SavingsAccount.member_id.in_(member_ids)
        )
    ):
        if account_type == SavingsType.SHARES:
            out[member_id]["shares_balance"] = Decimal(balance)
        else:
            out[member_id]["savings_balance"] += Decimal(balance)

    for member_id, count, outstanding in db.execute(
        select(
            Loan.member_id,
            func.count(Loan.id),
            func.coalesce(func.sum(Loan.outstanding_balance), 0),
        )
        .where(Loan.member_id.in_(member_ids), Loan.status == LoanStatus.ACTIVE)
        .group_by(Loan.member_id)
    ):
        out[member_id]["active_loans"] = int(count)
        out[member_id]["outstanding_loans"] = Decimal(outstanding)

    return out


def to_member_read(member: Member, extras: dict | None = None) -> MemberRead:
    extras = extras or {}
    base = MemberRead.model_validate(member)
    return base.model_copy(update=extras)


def list_members_read(
    db: Session, skip: int = 0, limit: int = 100, status: Optional[MemberStatus] = None
) -> list[MemberRead]:
    members = list_members(db, skip=skip, limit=limit, status=status)
    extras = _balances_for(db, [m.id for m in members])
    return [to_member_read(m, extras.get(m.id)) for m in members]


def member_profile(db: Session, member_id: int) -> Optional[MemberProfile]:
    member = get_member(db, member_id)
    if member is None:
        return None
    extras = _balances_for(db, [member.id]).get(member.id, {})
    savings = list(
        db.scalars(select(SavingsAccount).where(SavingsAccount.member_id == member_id))
    )
    loans = list(
        db.scalars(
            select(Loan)
            .options(joinedload(Loan.member))
            .where(Loan.member_id == member_id)
            .order_by(Loan.id.desc())
        ).unique()
    )
    txns = list(
        db.scalars(
            select(Transaction)
            .where(Transaction.member_id == member_id)
            .order_by(Transaction.occurred_at.desc())
            .limit(20)
        )
    )
    return MemberProfile(
        member=to_member_read(member, extras),
        savings=[SavingsAccountRead.model_validate(s) for s in savings],
        loans=[LoanRead.from_loan(loan) for loan in loans],
        recent_transactions=[TransactionRead.model_validate(t) for t in txns],
    )


def update_member(db: Session, member: Member, data: MemberUpdate) -> Member:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(member, field, value)
    db.commit()
    db.refresh(member)
    return member
