from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.loan import LoanSchedule, LoanStatus
from app.models.user import User
from app.schemas.loan import (
    DisburseRequest,
    LoanCreate,
    LoanRead,
    LoanScheduleRead,
    RepaymentRequest,
    RepaymentResponse,
)
from app.services import audit_service, loan_service

router = APIRouter(prefix="/loans", tags=["loans"])


@router.post("", response_model=LoanRead, status_code=status.HTTP_201_CREATED)
def create_loan(
    body: LoanCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        loan = loan_service.create_loan(db, body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit_service.record(
        db,
        user_id=user.id,
        action="create",
        entity_type="loan",
        entity_id=loan.id,
        new_value={
            "loan_number": loan.loan_number,
            "principal": str(loan.principal),
            "term_months": loan.term_months,
        },
    )
    db.commit()
    return LoanRead.from_loan(loan)


@router.get("", response_model=list[LoanRead])
def list_loans(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    skip: int = 0,
    limit: int = 100,
    status_filter: LoanStatus | None = None,
):
    loans = loan_service.list_loans(db, skip=skip, limit=limit, status=status_filter)
    return [LoanRead.from_loan(loan) for loan in loans]


@router.get("/{loan_id}", response_model=LoanRead)
def get_loan(
    loan_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    loan = loan_service.get_loan(db, loan_id)
    if loan is None:
        raise HTTPException(status_code=404, detail="Loan not found")
    return LoanRead.from_loan(loan)


@router.get("/{loan_id}/schedule", response_model=list[LoanScheduleRead])
def get_schedule(
    loan_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    rows = list(
        db.scalars(
            select(LoanSchedule)
            .where(LoanSchedule.loan_id == loan_id)
            .order_by(LoanSchedule.installment_number)
        )
    )
    return rows


@router.post("/{loan_id}/approve", response_model=LoanRead)
def approve(
    loan_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    loan = loan_service.get_loan(db, loan_id)
    if loan is None:
        raise HTTPException(status_code=404, detail="Loan not found")
    try:
        loan = loan_service.approve_loan(db, loan)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit_service.record(
        db,
        user_id=user.id,
        action="approve",
        entity_type="loan",
        entity_id=loan.id,
        new_value={"status": loan.status.value},
    )
    db.commit()
    return LoanRead.from_loan(loan_service.get_loan(db, loan.id))


@router.post("/{loan_id}/reject", response_model=LoanRead)
def reject(
    loan_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    loan = loan_service.get_loan(db, loan_id)
    if loan is None:
        raise HTTPException(status_code=404, detail="Loan not found")
    try:
        loan = loan_service.reject_loan(db, loan)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit_service.record(
        db,
        user_id=user.id,
        action="reject",
        entity_type="loan",
        entity_id=loan.id,
        new_value={"status": loan.status.value},
    )
    db.commit()
    return LoanRead.from_loan(loan_service.get_loan(db, loan.id))


@router.post("/{loan_id}/disburse", response_model=LoanRead)
def disburse(
    loan_id: int,
    body: DisburseRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    loan = loan_service.get_loan(db, loan_id)
    if loan is None:
        raise HTTPException(status_code=404, detail="Loan not found")
    try:
        txn = loan_service.disburse_loan(
            db,
            loan,
            disbursement_date=body.disbursement_date,
            recorded_by_user_id=user.id,
        )
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    audit_service.record(
        db,
        user_id=user.id,
        action="disburse",
        entity_type="loan",
        entity_id=loan.id,
        new_value={
            "status": loan.status.value,
            "total_repayable": str(loan.total_repayable),
            "reference": txn.reference,
        },
    )
    db.commit()
    loan = loan_service.get_loan(db, loan.id)
    return LoanRead.from_loan(loan)


@router.post("/{loan_id}/repay", response_model=RepaymentResponse)
def repay(
    loan_id: int,
    body: RepaymentRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        txn, excess = loan_service.apply_repayment(
            db,
            loan_id=loan_id,
            amount=body.amount,
            payment_method=body.payment_method,
            recorded_by_user_id=user.id,
            notes=body.notes,
            mpesa_receipt=body.mpesa_receipt,
        )
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))

    audit_service.record(
        db,
        user_id=user.id,
        action="repay",
        entity_type="loan",
        entity_id=loan_id,
        new_value={
            "amount": str(body.amount),
            "reference": txn.reference,
            "excess": str(excess),
        },
    )
    db.commit()
    db.refresh(txn)
    return RepaymentResponse(transaction=txn, excess_credited_to_savings=excess)
