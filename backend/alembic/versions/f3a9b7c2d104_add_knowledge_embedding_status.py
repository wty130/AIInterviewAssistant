"""add knowledge embedding status

Revision ID: f3a9b7c2d104
Revises: e7f8a9b0c1d2
Create Date: 2026-07-09 22:20:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "f3a9b7c2d104"
down_revision = "e7f8a9b0c1d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "knowledge_documents",
        sa.Column("embedding_status", sa.String(length=50), nullable=False, server_default="pending"),
    )
    op.add_column("knowledge_documents", sa.Column("embedding_error", sa.Text(), nullable=True))
    op.add_column(
        "knowledge_documents",
        sa.Column("embedding_retry_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("knowledge_documents", sa.Column("embedding_dimension", sa.Integer(), nullable=True))
    op.add_column("knowledge_documents", sa.Column("last_embedded_at", sa.DateTime(timezone=True), nullable=True))
    op.alter_column("knowledge_documents", "embedding_status", server_default=None)
    op.alter_column("knowledge_documents", "embedding_retry_count", server_default=None)


def downgrade() -> None:
    op.drop_column("knowledge_documents", "last_embedded_at")
    op.drop_column("knowledge_documents", "embedding_dimension")
    op.drop_column("knowledge_documents", "embedding_retry_count")
    op.drop_column("knowledge_documents", "embedding_error")
    op.drop_column("knowledge_documents", "embedding_status")
