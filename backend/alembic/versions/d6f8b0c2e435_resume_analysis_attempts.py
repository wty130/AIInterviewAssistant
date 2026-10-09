"""track background resume analysis attempts

Revision ID: d6f8b0c2e435
Revises: c5e7a9b1d324
Create Date: 2026-10-09 10:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "d6f8b0c2e435"
down_revision = "c5e7a9b1d324"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "resumes",
        sa.Column("analysis_attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.alter_column("resumes", "analysis_attempts", server_default=None)


def downgrade() -> None:
    # "queued" does not exist in the old flow; such resumes go back to waiting for a manual analysis.
    op.execute("UPDATE resumes SET status = 'parsed' WHERE status = 'queued'")
    op.drop_column("resumes", "analysis_attempts")
