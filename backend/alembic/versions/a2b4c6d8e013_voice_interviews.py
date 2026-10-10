"""voice interviews: session mode and current call state

Revision ID: a2b4c6d8e013
Revises: f1a3c5e7b902
Create Date: 2026-10-11 10:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "a2b4c6d8e013"
down_revision = "f1a3c5e7b902"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("interview_sessions", sa.Column("mode", sa.String(length=10), nullable=False, server_default="text"))
    op.alter_column("interview_sessions", "mode", server_default=None)
    op.add_column("interview_sessions", sa.Column("voice_state_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("interview_sessions", "voice_state_json")
    op.drop_column("interview_sessions", "mode")
