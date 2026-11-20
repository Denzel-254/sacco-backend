from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.fee import FeeCreate, FeeRead, FeeUpdate
from app.services import audit_service, fee_service

router = APIRouter(prefix="/fees", tags=["fees"])


@router.get("", response_model=list[FeeRead])
def list_fees(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    seed: bool = True,
):
    fees = fee_service.list_fees(db)
    if seed and not fees:
        fees = fee_service.ensure_default_fees(db)
        db.commit()
    return fees


@router.post("", response_model=FeeRead, status_code=201)
def create_fee(
    body: FeeCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    fee = fee_service.create_fee(db, body)
    audit_service.record(
        db,
        user_id=user.id,
        action="create",
        entity_type="fee",
        entity_id=fee.id,
        new_value={"name": fee.name, "fee_type": fee.fee_type.value},
    )
    db.commit()
    db.refresh(fee)
    return fee


@router.patch("/{fee_id}", response_model=FeeRead)
def update_fee(
    fee_id: int,
    body: FeeUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from app.models.fee import Fee

    fee = db.get(Fee, fee_id)
    if fee is None:
        raise HTTPException(status_code=404, detail="Fee not found")
    fee = fee_service.update_fee(db, fee, body)
    audit_service.record(
        db,
        user_id=user.id,
        action="update",
        entity_type="fee",
        entity_id=fee.id,
        new_value={"name": fee.name, "is_active": fee.is_active},
    )
    db.commit()
    db.refresh(fee)
    return fee
