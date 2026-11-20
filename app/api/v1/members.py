from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.member import MemberStatus
from app.models.user import User
from app.schemas.member import MemberCreate, MemberProfile, MemberRead, MemberUpdate
from app.services import audit_service, member_service

router = APIRouter(prefix="/members", tags=["members"])


@router.post("", response_model=MemberRead, status_code=status.HTTP_201_CREATED)
def create_member(
    body: MemberCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    member = member_service.create_member(db, body)
    audit_service.record(
        db,
        user_id=user.id,
        action="create",
        entity_type="member",
        entity_id=member.id,
        new_value={"member_number": member.member_number, "full_name": member.full_name},
    )
    db.commit()
    db.refresh(member)
    extras = member_service._balances_for(db, [member.id]).get(member.id)
    return member_service.to_member_read(member, extras)


@router.get("", response_model=list[MemberRead])
def list_members(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    skip: int = 0,
    limit: int = 100,
    status_filter: Optional[MemberStatus] = None,
):
    return member_service.list_members_read(db, skip=skip, limit=limit, status=status_filter)


@router.get("/{member_id}", response_model=MemberRead)
def get_member(
    member_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    member = member_service.get_member(db, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found")
    extras = member_service._balances_for(db, [member.id]).get(member.id)
    return member_service.to_member_read(member, extras)


@router.get("/{member_id}/profile", response_model=MemberProfile)
def get_member_profile(
    member_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    profile = member_service.member_profile(db, member_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Member not found")
    return profile


@router.patch("/{member_id}", response_model=MemberRead)
def update_member(
    member_id: int,
    body: MemberUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    member = member_service.get_member(db, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found")
    old_snapshot = {"full_name": member.full_name, "status": member.status.value}
    member = member_service.update_member(db, member, body)
    audit_service.record(
        db,
        user_id=user.id,
        action="update",
        entity_type="member",
        entity_id=member.id,
        old_value=old_snapshot,
        new_value={"full_name": member.full_name, "status": member.status.value},
    )
    db.commit()
    extras = member_service._balances_for(db, [member.id]).get(member.id)
    return member_service.to_member_read(member, extras)
