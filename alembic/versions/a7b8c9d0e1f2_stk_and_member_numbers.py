"""stk requests and hyphenless member numbers

Revision ID: a7b8c9d0e1f2
Revises: f1a2b3c4d5e6
Create Date: 2026-11-20 22:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE members SET member_number = replace(member_number, '-', '')")
    op.create_table(
        "stk_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("checkout_request_id", sa.String(64), nullable=False),
        sa.Column("merchant_request_id", sa.String(64), nullable=True),
        sa.Column("account_reference", sa.String(64), nullable=False),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id", ondelete="SET NULL"), nullable=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_stk_requests_checkout_request_id", "stk_requests", ["checkout_request_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_stk_requests_checkout_request_id", table_name="stk_requests")
    op.drop_table("stk_requests")
