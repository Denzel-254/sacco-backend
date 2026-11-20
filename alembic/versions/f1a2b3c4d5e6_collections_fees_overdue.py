"""collections, penalty flag, follow-ups

Revision ID: f1a2b3c4d5e6
Revises: e4c9d2a1b8f0
Create Date: 2026-11-20 19:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "e4c9d2a1b8f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "loan_schedules",
        sa.Column("penalty_applied", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("loans", sa.Column("next_follow_up", sa.Date(), nullable=True))
    op.create_table(
        "collection_notes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("loan_id", sa.Integer(), nullable=False),
        sa.Column("body", sa.String(length=1000), nullable=False),
        sa.Column("next_follow_up", sa.Date(), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["loan_id"], ["loans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_collection_notes_loan_id"), "collection_notes", ["loan_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_collection_notes_loan_id"), table_name="collection_notes")
    op.drop_table("collection_notes")
    op.drop_column("loans", "next_follow_up")
    op.drop_column("loan_schedules", "penalty_applied")
