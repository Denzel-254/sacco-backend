from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.fee import Fee, FeeType
from app.models.loan import Loan, LoanSchedule, LoanStatus, ScheduleStatus
from app.models.member import Member, MemberStatus
from app.services import collection_service


def test_scan_marks_overdue_and_applies_penalty(db: Session):
    member = Member(
        member_number="MBR-999001",
        full_name="Late Payer",
        phone="+254700000099",
        date_joined=date.today(),
        status=MemberStatus.ACTIVE,
    )
    db.add(member)
    db.flush()

    loan = Loan(
        loan_number="LON-999001",
        member_id=member.id,
        principal=Decimal("10000.00"),
        interest_rate=Decimal("12"),
        term_months=6,
        total_repayable=Decimal("10000.00"),
        outstanding_balance=Decimal("10000.00"),
        status=LoanStatus.ACTIVE,
        disbursed_at=date.today() - timedelta(days=60),
        maturity_date=date.today() + timedelta(days=120),
    )
    db.add(loan)
    db.flush()

    for i in range(1, 4):
        db.add(
            LoanSchedule(
                loan_id=loan.id,
                installment_number=i,
                due_date=date.today() - timedelta(days=40 - i),
                amount_due=Decimal("1000.00"),
                amount_paid=Decimal("0.00"),
                status=ScheduleStatus.PENDING,
                penalty_applied=False,
            )
        )

    db.add(
        Fee(
            name="Late fee",
            fee_type=FeeType.PENALTY,
            percentage=Decimal("5.00"),
            is_active=True,
        )
    )
    db.commit()

    result = collection_service.scan_overdue(db)
    db.commit()

    assert result["marked_overdue"] == 3
    assert result["penalties_applied"] == 3
    assert result["loans_defaulted"] == 1
    db.refresh(loan)
    assert loan.status == LoanStatus.DEFAULTED
    assert Decimal(loan.outstanding_balance) > Decimal("10000.00")
