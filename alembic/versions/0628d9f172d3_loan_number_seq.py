"""loan_number_seq

Revision ID: 0628d9f172d3
Revises: c5f0b66adebb
Create Date: 2026-11-19 19:19:28.767013

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0628d9f172d3'
down_revision: Union[str, Sequence[str], None] = 'c5f0b66adebb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS loan_number_seq START 1")


def downgrade() -> None:
    op.execute("DROP SEQUENCE IF EXISTS loan_number_seq")