"""allow interview sessions sourced from knowledge bases

Revision ID: b4d6f8a0c213
Revises: a1c3e5f7b902
Create Date: 2026-10-08 21:10:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "b4d6f8a0c213"
down_revision = "a1c3e5f7b902"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("interview_sessions", "resume_id", existing_type=sa.String(length=36), nullable=True)
    op.add_column("interview_sessions", sa.Column("knowledge_base_ids", sa.JSON(), nullable=True))
    op.add_column("interview_sessions", sa.Column("source_title", sa.String(length=255), nullable=True))


def downgrade() -> None:
    # Knowledge base interviews have no resume and cannot exist in the old schema.
    op.execute("DELETE FROM interview_sessions WHERE resume_id IS NULL")
    op.drop_column("interview_sessions", "source_title")
    op.drop_column("interview_sessions", "knowledge_base_ids")
    op.alter_column("interview_sessions", "resume_id", existing_type=sa.String(length=36), nullable=False)
