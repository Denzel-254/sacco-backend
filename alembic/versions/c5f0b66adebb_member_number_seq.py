"""member_number_seq

Revision ID: c5f0b66adebb
Revises: c6612b56d5b0
Create Date: 2026-11-19 16:21:29.912849

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c5f0b66adebb'
down_revision: Union[str, Sequence[str], None] = 'c6612b56d5b0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS member_number_seq START 1")


def downgrade() -> None:
    op.execute("DROP SEQUENCE IF EXISTS member_number_seq")