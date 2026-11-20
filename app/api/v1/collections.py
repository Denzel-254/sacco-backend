from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.collection import CollectionNoteCreate, CollectionNoteRead, RemindRequest
from app.services import audit_service, collection_service, loan_service

router = APIRouter(prefix="/collections", tags=["collections"])


@router.post("/scan")
def scan(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = collection_service.scan_overdue(db, recorded_by_user_id=user.id)
    db.commit()
    return result


@router.get("/dues")
def dues(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    scope: str = Query("overdue"),
):
    collection_service.scan_overdue(db)
    db.commit()
    return collection_service.list_dues(db, scope=scope)


@router.post("/remind")
def remind(
    body: RemindRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = collection_service.send_reminders(db, scope=body.scope, dry_run=body.dry_run)
    audit_service.record(
        db,
        user_id=user.id,
        action="sms_remind",
        entity_type="collection",
        entity_id=0,
        new_value={"sent": result["sent"], "scope": body.scope},
    )
    db.commit()
    return result


@router.get("/{loan_id}/notes", response_model=list[CollectionNoteRead])
def notes(
    loan_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    return collection_service.list_notes(db, loan_id)


@router.post("/{loan_id}/notes", response_model=CollectionNoteRead, status_code=201)
def add_note(
    loan_id: int,
    body: CollectionNoteCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    loan = loan_service.get_loan(db, loan_id)
    if loan is None:
        raise HTTPException(status_code=404, detail="Loan not found")
    note = collection_service.add_note(
        db,
        loan,
        body.body,
        next_follow_up=body.next_follow_up,
        user_id=user.id,
    )
    audit_service.record(
        db,
        user_id=user.id,
        action="collect",
        entity_type="loan",
        entity_id=loan.id,
        new_value={"note": body.body[:120]},
    )
    db.commit()
    db.refresh(note)
    return note


@router.post("/{loan_id}/default")
def mark_default(
    loan_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    loan = loan_service.get_loan(db, loan_id)
    if loan is None:
        raise HTTPException(status_code=404, detail="Loan not found")
    try:
        loan = collection_service.mark_defaulted(db, loan)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit_service.record(
        db,
        user_id=user.id,
        action="default",
        entity_type="loan",
        entity_id=loan.id,
        new_value={"status": loan.status.value},
    )
    db.commit()
    return {"id": loan.id, "status": loan.status.value}
