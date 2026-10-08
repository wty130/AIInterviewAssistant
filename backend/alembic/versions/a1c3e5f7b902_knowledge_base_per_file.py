"""make each uploaded file its own knowledge base

Previously a knowledge base was a container of documents. Now every uploaded file is a
knowledge base (the old knowledge_documents rows), grouped by an optional category. The old
container name becomes the category, and RAG conversations store the list of knowledge bases
they search instead of a single container id.

Revision ID: a1c3e5f7b902
Revises: f3a9b7c2d104
Create Date: 2026-10-08 20:00:00.000000
"""

import hashlib
import uuid
from pathlib import Path

from alembic import op
import sqlalchemy as sa


revision = "a1c3e5f7b902"
down_revision = "f3a9b7c2d104"
branch_labels = None
depends_on = None

# Stored file paths are relative to the backend directory (settings.project_root).
BACKEND_ROOT = Path(__file__).resolve().parents[2]


def upgrade() -> None:
    bind = op.get_bind()

    op.add_column("knowledge_documents", sa.Column("name", sa.String(length=255), nullable=True))
    op.add_column("knowledge_documents", sa.Column("category", sa.String(length=100), nullable=True))
    op.add_column("knowledge_documents", sa.Column("file_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "knowledge_documents",
        sa.Column("question_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.execute(
        """
        UPDATE knowledge_documents d
        SET category = b.name
        FROM knowledge_bases b
        WHERE b.id = d.knowledge_base_id
        """
    )
    # Default name is the file name without its extension, same as new uploads.
    op.execute(r"UPDATE knowledge_documents SET name = regexp_replace(file_name, '\.[^.]*$', '')")
    op.execute("UPDATE knowledge_documents SET name = file_name WHERE name = ''")
    _backfill_file_hashes(bind)
    op.alter_column("knowledge_documents", "name", nullable=False)
    op.alter_column("knowledge_documents", "question_count", server_default=None)

    op.add_column("rag_conversations", sa.Column("knowledge_base_ids", sa.JSON(), nullable=True))
    op.execute(
        """
        UPDATE rag_conversations c
        SET knowledge_base_ids = COALESCE(
            (
                SELECT json_agg(d.id ORDER BY d.created_at)
                FROM knowledge_documents d
                WHERE d.knowledge_base_id = c.knowledge_base_id
            ),
            '[]'::json
        )
        """
    )
    op.alter_column("rag_conversations", "knowledge_base_ids", nullable=False)
    op.drop_index("ix_rag_conversations_knowledge_base_id", table_name="rag_conversations")
    op.drop_column("rag_conversations", "knowledge_base_id")

    op.drop_index("ix_knowledge_documents_knowledge_base_id", table_name="knowledge_documents")
    op.drop_column("knowledge_documents", "knowledge_base_id")
    op.drop_table("knowledge_bases")

    op.rename_table("knowledge_documents", "knowledge_bases")
    op.execute("ALTER TABLE knowledge_bases RENAME CONSTRAINT knowledge_documents_pkey TO knowledge_bases_pkey")
    op.create_unique_constraint("uq_knowledge_bases_file_hash", "knowledge_bases", ["file_hash"])
    op.create_index("ix_knowledge_bases_category", "knowledge_bases", ["category"])


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_index("ix_knowledge_bases_category", table_name="knowledge_bases")
    op.drop_constraint("uq_knowledge_bases_file_hash", "knowledge_bases", type_="unique")
    op.execute("ALTER TABLE knowledge_bases RENAME CONSTRAINT knowledge_bases_pkey TO knowledge_documents_pkey")
    op.rename_table("knowledge_bases", "knowledge_documents")

    op.create_table(
        "knowledge_bases",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("knowledge_documents", sa.Column("knowledge_base_id", sa.String(length=36), nullable=True))

    # Recreate one container per category; uncategorized files share a default container.
    categories = [
        row[0]
        for row in bind.execute(sa.text("SELECT DISTINCT COALESCE(category, '默认知识库') FROM knowledge_documents"))
    ]
    for category in categories:
        base_id = str(uuid.uuid4())
        bind.execute(
            sa.text("INSERT INTO knowledge_bases (id, name, created_at, updated_at) VALUES (:id, :name, now(), now())"),
            {"id": base_id, "name": category[:120]},
        )
        bind.execute(
            sa.text("UPDATE knowledge_documents SET knowledge_base_id = :id WHERE COALESCE(category, '默认知识库') = :name"),
            {"id": base_id, "name": category},
        )
    op.alter_column("knowledge_documents", "knowledge_base_id", nullable=False)
    op.create_foreign_key(
        "knowledge_documents_knowledge_base_id_fkey",
        "knowledge_documents",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_knowledge_documents_knowledge_base_id", "knowledge_documents", ["knowledge_base_id"])

    op.add_column("rag_conversations", sa.Column("knowledge_base_id", sa.String(length=36), nullable=True))
    op.execute(
        """
        UPDATE rag_conversations c
        SET knowledge_base_id = d.knowledge_base_id
        FROM knowledge_documents d
        WHERE d.id = c.knowledge_base_ids ->> 0
        """
    )
    # Conversations whose knowledge bases were all deleted cannot be attached to a container.
    op.execute("DELETE FROM rag_conversations WHERE knowledge_base_id IS NULL")
    op.alter_column("rag_conversations", "knowledge_base_id", nullable=False)
    op.create_foreign_key(
        "rag_conversations_knowledge_base_id_fkey",
        "rag_conversations",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_rag_conversations_knowledge_base_id", "rag_conversations", ["knowledge_base_id"])
    op.drop_column("rag_conversations", "knowledge_base_ids")

    op.drop_column("knowledge_documents", "question_count")
    op.drop_column("knowledge_documents", "file_hash")
    op.drop_column("knowledge_documents", "category")
    op.drop_column("knowledge_documents", "name")


def _backfill_file_hashes(bind) -> None:
    seen_hashes: set[str] = set()
    rows = bind.execute(sa.text("SELECT id, file_path FROM knowledge_documents ORDER BY created_at")).all()
    for document_id, file_path in rows:
        path = BACKEND_ROOT / file_path
        if not path.is_file():
            continue
        file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        # Keep the oldest copy as the canonical one if the same file was uploaded twice.
        if file_hash in seen_hashes:
            continue
        seen_hashes.add(file_hash)
        bind.execute(
            sa.text("UPDATE knowledge_documents SET file_hash = :hash WHERE id = :id"),
            {"hash": file_hash, "id": document_id},
        )
