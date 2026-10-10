"""interview skills, duration-based stage plans and question stages

Revision ID: e8b1c3d5f746
Revises: d6f8b0c2e435
Create Date: 2026-10-10 22:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "e8b1c3d5f746"
down_revision = "d6f8b0c2e435"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("interview_sessions", sa.Column("skill_id", sa.String(length=64), nullable=True))
    op.create_index("ix_interview_sessions_skill_id", "interview_sessions", ["skill_id"])
    op.add_column("interview_sessions", sa.Column("duration_minutes", sa.Integer(), nullable=True))
    op.add_column("interview_sessions", sa.Column("stage_plan_json", sa.JSON(), nullable=True))
    op.add_column("interview_questions", sa.Column("stage", sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column("interview_questions", "stage")
    op.drop_column("interview_sessions", "stage_plan_json")
    op.drop_column("interview_sessions", "duration_minutes")
    op.drop_index("ix_interview_sessions_skill_id", table_name="interview_sessions")
    op.drop_column("interview_sessions", "skill_id")
