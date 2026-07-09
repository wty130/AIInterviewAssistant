"""Add resume analysis usage

Revision ID: 4b8d2a1f6c90
Revises: 9f2a6c1d8b21
Create Date: 2026-06-29 23:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4b8d2a1f6c90"
down_revision: Union[str, Sequence[str], None] = "9f2a6c1d8b21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("resume_analysis", sa.Column("usage_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("resume_analysis", "usage_json")
