"""pre-generated follow-up questions in interviews

Revision ID: c5e7a9b1d324
Revises: b4d6f8a0c213
Create Date: 2026-10-08 22:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "c5e7a9b1d324"
down_revision = "b4d6f8a0c213"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "interview_sessions",
        sa.Column("follow_up_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.alter_column("interview_sessions", "follow_up_count", server_default=None)
    op.add_column("interview_questions", sa.Column("parent_question_id", sa.String(length=36), nullable=True))
    op.create_foreign_key(
        "interview_questions_parent_question_id_fkey",
        "interview_questions",
        "interview_questions",
        ["parent_question_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint("interview_questions_parent_question_id_fkey", "interview_questions", type_="foreignkey")
    op.drop_column("interview_questions", "parent_question_id")
    op.drop_column("interview_sessions", "follow_up_count")
