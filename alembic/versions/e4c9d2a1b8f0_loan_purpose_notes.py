"""loan purpose and notes

Revision ID: e4c9d2a1b8f0
Revises: 0628d9f172d3
Create Date: 2026-11-20 19:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e4c9d2a1b8f0"
down_revision: Union[str, Sequence[str], None] = "0628d9f172d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("loans", sa.Column("purpose", sa.String(length=120), nullable=True))
    op.add_column("loans", sa.Column("notes", sa.String(length=1000), nullable=True))


def downgrade() -> None:
    op.drop_column("loans", "notes")
    op.drop_column("loans", "purpose")
