"""Add interview answer rubric scores

Revision ID: 7d3a4f8b2c19
Revises: 4b8d2a1f6c90
Create Date: 2026-07-02 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7d3a4f8b2c19"
down_revision: Union[str, Sequence[str], None] = "4b8d2a1f6c90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("interview_answers", sa.Column("rubric_scores_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("interview_answers", "rubric_scores_json")
