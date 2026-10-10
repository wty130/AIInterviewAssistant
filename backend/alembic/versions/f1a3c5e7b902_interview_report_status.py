"""background interview reports: status and error

Revision ID: f1a3c5e7b902
Revises: e8b1c3d5f746
Create Date: 2026-10-10 23:30:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "f1a3c5e7b902"
down_revision = "e8b1c3d5f746"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Reports created before this revision were built synchronously and are complete.
    op.add_column(
        "interview_reports",
        sa.Column("status", sa.String(length=20), nullable=False, server_default="ready"),
    )
    op.alter_column("interview_reports", "status", server_default=None)
    op.add_column("interview_reports", sa.Column("error_message", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("interview_reports", "error_message")
    op.drop_column("interview_reports", "status")
