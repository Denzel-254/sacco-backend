from datetime import date
from typing import Optional

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.member import Member, MemberStatus
from app.schemas.member import MemberCreate, MemberUpdate


def _next_member_number(db: Session) -> str:
    seq_val = db.scalar(text("SELECT nextval('member_number_seq')"))
    return f"MBR-{int(seq_val):06d}"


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
    db.commit()
    db.refresh(member)
    return member


def get_member(db: Session, member_id: int) -> Optional[Member]:
    return db.get(Member, member_id)


def get_by_member_number(db: Session, member_number: str) -> Optional[Member]:
    return db.scalar(select(Member).where(Member.member_number == member_number))


def list_members(
    db: Session, skip: int = 0, limit: int = 100, status: Optional[MemberStatus] = None
) -> list[Member]:
    stmt = select(Member).order_by(Member.id)
    if status is not None:
        stmt = stmt.where(Member.status == status)
    return list(db.scalars(stmt.offset(skip).limit(limit)))


def update_member(db: Session, member: Member, data: MemberUpdate) -> Member:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(member, field, value)
    db.commit()
    db.refresh(member)
    return member
