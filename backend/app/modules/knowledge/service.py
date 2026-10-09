"""Knowledge base management and ingestion: upload, parsing, chunking, embedding and background processing."""

import hashlib
import logging
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.common.utils import safe_file_name
from app.core.config import settings
from app.modules.knowledge.embeddings import (
    EmbeddingClient,
    embed_search_texts,
    vector_literal,
)
from app.modules.knowledge.models import DocumentChunk, KnowledgeBase
from app.modules.knowledge.rag_pipeline import DocumentProcessor
from app.modules.knowledge.schemas import (
    DocumentChunkOut,
    KnowledgeBaseOut,
    KnowledgeBaseUpdate,
    KnowledgeBaseUploadOut,
)
from app.modules.knowledge.vector_store import VectorStoreClient
from app.modules.resume.parser import parse_resume_file, validate_document_content

ALLOWED_EXTENSIONS = {".pdf", ".doc", ".docx", ".txt", ".md", ".markdown"}
CHUNK_SIZE = 900
CHUNK_OVERLAP = 120
STATUS_PARSING = "parsing"
EMBEDDING_STATUS_PENDING = "pending"
EMBEDDING_STATUS_RUNNING = "running"
EMBEDDING_STATUS_SUCCEEDED = "succeeded"
EMBEDDING_STATUS_FAILED = "failed"
MAX_CATEGORY_LENGTH = 100
MAX_NAME_LENGTH = 255
logger = logging.getLogger(__name__)
_processing_lock = threading.Lock()
ChunkExpansionClient = Callable[[str], list[str]]


@dataclass(frozen=True)
class KnowledgeBaseDownload:
    file_name: str
    file_path: Path


def list_knowledge_bases(db: Session) -> list[KnowledgeBaseOut]:
    knowledge_bases = db.query(KnowledgeBase).order_by(KnowledgeBase.created_at.desc()).all()
    return [_knowledge_base_to_out(knowledge_base) for knowledge_base in knowledge_bases]


def list_knowledge_base_categories(db: Session) -> list[str]:
    rows = (
        db.query(KnowledgeBase.category)
        .filter(KnowledgeBase.category.isnot(None))
        .distinct()
        .order_by(KnowledgeBase.category.asc())
        .all()
    )
    return [row[0] for row in rows]


def upload_knowledge_base(
    db: Session,
    file_name: str,
    content: bytes,
    name: str | None = None,
    category: str | None = None,
) -> KnowledgeBaseUploadOut:
    """Store the file and create the knowledge base; parsing and embedding run later in the background."""
    original_name = Path(file_name or "").name
    extension = Path(original_name).suffix.lower()

    if not original_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing file name")
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF, DOC, DOCX, TXT and Markdown files are supported",
        )

    if len(content) > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size must not exceed {settings.max_upload_size_mb}MB",
        )
    try:
        validate_document_content(content, extension)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    file_hash = hashlib.sha256(content).hexdigest()
    existing = db.query(KnowledgeBase).filter(KnowledgeBase.file_hash == file_hash).first()
    if existing:
        return KnowledgeBaseUploadOut(knowledge_base=_knowledge_base_to_out(existing), duplicate=True)

    knowledge_base_id = str(uuid4())
    safe_name = safe_file_name(original_name, "knowledge-document")
    storage_dir = settings.knowledge_storage_dir
    storage_dir.mkdir(parents=True, exist_ok=True)
    file_path = storage_dir / f"{knowledge_base_id}-{safe_name}"
    file_path.write_bytes(content)

    relative_path = str(file_path.relative_to(settings.project_root))
    now = datetime.now(timezone.utc)
    knowledge_base = KnowledgeBase(
        id=knowledge_base_id,
        name=_normalize_name(name) or _default_name(original_name),
        category=_normalize_category(category),
        file_name=original_name,
        file_path=relative_path,
        file_size=len(content),
        file_hash=file_hash,
        status=STATUS_PARSING,
        embedding_status=EMBEDDING_STATUS_PENDING,
        embedding_retry_count=0,
        question_count=0,
        created_at=now,
        updated_at=now,
    )
    db.add(knowledge_base)
    db.commit()
    db.refresh(knowledge_base)
    return KnowledgeBaseUploadOut(knowledge_base=_knowledge_base_to_out(knowledge_base), duplicate=False)


def update_knowledge_base(db: Session, knowledge_base_id: str, payload: KnowledgeBaseUpdate) -> KnowledgeBaseOut:
    knowledge_base = _get_knowledge_base_or_404(db, knowledge_base_id)
    if "name" in payload.model_fields_set and payload.name is not None:
        name = _normalize_name(payload.name)
        if not name:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Knowledge base name must not be empty")
        knowledge_base.name = name
    if "category" in payload.model_fields_set:
        knowledge_base.category = _normalize_category(payload.category)
    knowledge_base.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(knowledge_base)
    return _knowledge_base_to_out(knowledge_base)


def get_knowledge_base_download(db: Session, knowledge_base_id: str) -> KnowledgeBaseDownload:
    knowledge_base = _get_knowledge_base_or_404(db, knowledge_base_id)
    return KnowledgeBaseDownload(
        file_name=knowledge_base.file_name,
        file_path=_resolve_knowledge_base_file_path(knowledge_base, require_exists=True),
    )


def delete_knowledge_base(db: Session, knowledge_base_id: str, vector_store: VectorStoreClient | None = None) -> None:
    knowledge_base = _get_knowledge_base_or_404(db, knowledge_base_id)
    stored_path = _resolve_knowledge_base_file_path(knowledge_base, require_exists=False)
    if stored_path.exists() and stored_path.is_file():
        stored_path.unlink()
    if vector_store:
        vector_store.delete_document(knowledge_base.id)

    db.delete(knowledge_base)
    db.commit()


def reindex_knowledge_base(db: Session, knowledge_base_id: str) -> KnowledgeBaseOut:
    """Mark the knowledge base for reprocessing; the caller schedules the background job."""
    knowledge_base = _get_knowledge_base_or_404(db, knowledge_base_id)
    if _is_processing(knowledge_base):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="知识库正在处理中，请稍后再试")
    knowledge_base.embedding_retry_count = (knowledge_base.embedding_retry_count or 0) + 1
    knowledge_base.status = STATUS_PARSING
    knowledge_base.embedding_status = EMBEDDING_STATUS_PENDING
    knowledge_base.embedding_error = None
    knowledge_base.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(knowledge_base)
    return _knowledge_base_to_out(knowledge_base)


def process_knowledge_base(
    db: Session,
    knowledge_base_id: str,
    embed_texts: EmbeddingClient | None = None,
    expand_chunk_queries: ChunkExpansionClient | None = None,
    vector_store: VectorStoreClient | None = None,
) -> KnowledgeBaseOut | None:
    """Parse, chunk and embed the stored file. Failures are recorded on the knowledge base, not raised."""
    knowledge_base = db.query(KnowledgeBase).filter(KnowledgeBase.id == knowledge_base_id).first()
    if knowledge_base is None:
        # Deleted before the background job got to it.
        return None
    try:
        _rebuild_knowledge_base_from_file(
            db,
            knowledge_base,
            embed_texts=embed_texts,
            expand_chunk_queries=expand_chunk_queries,
            vector_store=vector_store,
        )
    except HTTPException as exc:
        logger.warning("Knowledge base %s processing failed: %s", knowledge_base_id, exc.detail)
    db.refresh(knowledge_base)
    return _knowledge_base_to_out(knowledge_base)


def run_knowledge_base_processing(
    knowledge_base_id: str,
    embed_texts: EmbeddingClient | None = None,
    expand_chunk_queries: ChunkExpansionClient | None = None,
    vector_store: VectorStoreClient | None = None,
) -> None:
    """Background entry point: uses its own session and processes one knowledge base at a time."""
    from app.core.database import SessionLocal

    # One job at a time keeps embedding memory bounded and avoids two jobs rebuilding the same chunks.
    with _processing_lock:
        db = SessionLocal()
        try:
            process_knowledge_base(
                db,
                knowledge_base_id,
                embed_texts=embed_texts,
                expand_chunk_queries=expand_chunk_queries,
                vector_store=vector_store,
            )
        except Exception:
            logger.exception("Unexpected error while processing knowledge base %s", knowledge_base_id)
        finally:
            db.close()


def list_unfinished_knowledge_base_ids(db: Session) -> list[str]:
    """Knowledge bases whose processing was interrupted (e.g. by a server restart)."""
    rows = (
        db.query(KnowledgeBase.id)
        .filter(
            (KnowledgeBase.status == STATUS_PARSING)
            | (KnowledgeBase.embedding_status == EMBEDDING_STATUS_RUNNING)
        )
        .order_by(KnowledgeBase.created_at.asc())
        .all()
    )
    return [row[0] for row in rows]


def list_knowledge_base_chunks(db: Session, knowledge_base_id: str) -> list[DocumentChunkOut]:
    _get_knowledge_base_or_404(db, knowledge_base_id)
    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == knowledge_base_id)
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )
    return [
        DocumentChunkOut(
            id=chunk.id,
            document_id=chunk.document_id,
            chunk_index=chunk.chunk_index,
            content=chunk.content,
            metadata_json=chunk.metadata_json,
            created_at=chunk.created_at,
        )
        for chunk in chunks
    ]


def _rebuild_knowledge_base_from_file(
    db: Session,
    knowledge_base: KnowledgeBase,
    embed_texts: EmbeddingClient | None,
    expand_chunk_queries: ChunkExpansionClient | None,
    vector_store: VectorStoreClient | None,
) -> None:
    extension = Path(knowledge_base.file_name).suffix.lower()

    try:
        file_path = _resolve_knowledge_base_file_path(knowledge_base, require_exists=True)
        text = parse_knowledge_file(file_path, extension)
        processor = DocumentProcessor(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
        chunk_records_raw = processor.process(text, source=knowledge_base.file_name)

        knowledge_base.content_text = text
        knowledge_base.status = "parsed"
        knowledge_base.embedding_status = EMBEDDING_STATUS_RUNNING
        knowledge_base.embedding_error = None
        knowledge_base.updated_at = datetime.now(timezone.utc)
        db.query(DocumentChunk).filter(DocumentChunk.document_id == knowledge_base.id).delete()
        if vector_store:
            vector_store.delete_document(knowledge_base.id)
        # Commit the parsed state so the UI can show "embedding" while vectors are computed.
        db.commit()

        chunk_metadata = [
            _build_chunk_metadata(knowledge_base.file_name, rec, expand_chunk_queries)
            for rec in chunk_records_raw
        ]
        search_texts = [metadata["searchText"] for metadata in chunk_metadata]
        chunk_embeddings, embedding_error = embed_search_texts(search_texts, embed_texts)

        chunk_records: list[DocumentChunk] = []
        for index, rec in enumerate(chunk_records_raw):
            chunk_record = DocumentChunk(
                id=str(uuid4()),
                document_id=knowledge_base.id,
                chunk_index=index,
                content=rec["raw_text"],
                embedding=chunk_embeddings[index] if index < len(chunk_embeddings) else None,
                metadata_json=chunk_metadata[index],
            )
            chunk_records.append(chunk_record)
            db.add(chunk_record)

        db.flush()
        _write_pgvector_embeddings(db, chunk_records, chunk_embeddings)
        _write_vector_store_embeddings(vector_store, knowledge_base, chunk_records, chunk_embeddings)
        _apply_embedding_result(knowledge_base, chunk_embeddings, embedding_error, embed_texts is not None)
        db.commit()
    except Exception as exc:
        knowledge_base.status = "failed"
        knowledge_base.embedding_status = EMBEDDING_STATUS_FAILED
        knowledge_base.embedding_error = str(exc.detail) if isinstance(exc, HTTPException) else str(exc)
        knowledge_base.updated_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to process document: {exc}",
        ) from exc


def parse_knowledge_file(file_path: Path, extension: str) -> str:
    if extension in {".md", ".markdown"}:
        return _parse_markdown(file_path)
    return parse_resume_file(str(file_path), extension)


def _parse_markdown(file_path: Path) -> str:
    raw_text = file_path.read_text(encoding="utf-8", errors="ignore")
    text = re.sub(r"```.*?```", " ", raw_text, flags=re.DOTALL)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"(\*\*|__)(.*?)\1", r"\2", text)
    text = re.sub(r"(\*|_)(.*?)\1", r"\2", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"^\s*[-*+]\s+", "- ", text, flags=re.MULTILINE)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _build_chunk_metadata(
    file_name: str,
    chunk_rec: "str | dict",
    expand_chunk_queries: ChunkExpansionClient | None,
) -> dict:
    """
    构建单个 Chunk 的 metadata。

    chunk_rec 支持两种格式：
      - str：旧式调用，直接传原始切片文本（向后兼容）
      - dict：新式调用，来自 DocumentProcessor.process() 的输出
              包含 raw_text / embedding_text / metadata 字段
    """
    if isinstance(chunk_rec, dict):
        # 新式：从 rag_pipeline 产出的结构化记录
        raw_text: str = chunk_rec.get("raw_text", "")
        embedding_text: str = chunk_rec.get("embedding_text", raw_text)
        record_metadata = chunk_rec.get("metadata", {})
        if not isinstance(record_metadata, dict):
            record_metadata = {}
        parent_context: str = record_metadata.get("parent_context", "")
    else:
        # 旧式：直接传入字符串（向后兼容）
        raw_text = chunk_rec
        embedding_text = chunk_rec
        parent_context = ""
        record_metadata = {}

    expanded_queries: list[str] = []
    if expand_chunk_queries:
        try:
            expanded_queries = [query.strip() for query in expand_chunk_queries(raw_text) if query.strip()]
        except Exception:
            expanded_queries = []

    # searchText 优先使用带上下文前缀的 embedding_text，提升向量检索召回率
    search_text = "\n".join([embedding_text, *expanded_queries]).strip()
    metadata = {
        "fileName": file_name,
        "parentContext": parent_context,   # 父级标题链（新增字段）
        "embeddingText": embedding_text,   # 用于 Embedding 的完整文本（新增字段）
        "expandedQueries": expanded_queries,
        "searchText": search_text,
    }
    metadata.update(record_metadata)
    metadata["embeddingText"] = embedding_text
    metadata["searchText"] = search_text
    return metadata


def _apply_embedding_result(
    document: KnowledgeBase,
    embeddings: list[list[float] | None],
    embedding_error: str | None,
    attempted_embedding: bool,
) -> None:
    first_embedding = next((embedding for embedding in embeddings if embedding), None)
    if first_embedding:
        document.embedding_status = EMBEDDING_STATUS_SUCCEEDED
        document.embedding_error = None
        document.embedding_dimension = len(first_embedding)
        document.last_embedded_at = datetime.now(timezone.utc)
        return

    document.embedding_dimension = None
    if attempted_embedding:
        document.embedding_status = EMBEDDING_STATUS_FAILED
        document.embedding_error = embedding_error or "Embedding provider returned no vectors"
        return

    document.embedding_status = EMBEDDING_STATUS_PENDING
    document.embedding_error = None


def _write_pgvector_embeddings(
    db: Session,
    chunks: list[DocumentChunk],
    embeddings: list[list[float] | None],
) -> None:
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return

    for chunk, embedding in zip(chunks, embeddings, strict=False):
        if not embedding:
            continue
        try:
            db.execute(
                sql_text("UPDATE document_chunks SET embedding_vector = CAST(:embedding AS vector) WHERE id = :chunk_id"),
                {"embedding": vector_literal(embedding), "chunk_id": chunk.id},
            )
        except Exception:
            continue


def _write_vector_store_embeddings(
    vector_store: VectorStoreClient | None,
    knowledge_base: KnowledgeBase,
    chunks: list[DocumentChunk],
    embeddings: list[list[float] | None],
) -> None:
    if not vector_store:
        return

    records: list[dict] = []
    for chunk, embedding in zip(chunks, embeddings, strict=False):
        if not embedding:
            continue
        records.append(
            {
                "chunk_id": chunk.id,
                "document_id": knowledge_base.id,
                "chunk_index": chunk.chunk_index,
                "text": chunk.content,
                "vector": embedding,
            }
        )
    if not records:
        return

    try:
        vector_store.upsert_chunks(records)
    except Exception:
        return


def _knowledge_base_to_out(knowledge_base: KnowledgeBase) -> KnowledgeBaseOut:
    return KnowledgeBaseOut(
        id=knowledge_base.id,
        name=knowledge_base.name,
        category=knowledge_base.category,
        file_name=knowledge_base.file_name,
        file_path=knowledge_base.file_path,
        file_size=knowledge_base.file_size,
        status=knowledge_base.status,
        embedding_status=knowledge_base.embedding_status,
        embedding_error=knowledge_base.embedding_error,
        embedding_retry_count=knowledge_base.embedding_retry_count or 0,
        embedding_dimension=knowledge_base.embedding_dimension,
        last_embedded_at=knowledge_base.last_embedded_at,
        chunk_count=len(knowledge_base.chunks or []),
        question_count=knowledge_base.question_count or 0,
        created_at=knowledge_base.created_at,
        updated_at=knowledge_base.updated_at,
    )


def _is_processing(knowledge_base: KnowledgeBase) -> bool:
    return knowledge_base.status == STATUS_PARSING or knowledge_base.embedding_status == EMBEDDING_STATUS_RUNNING


def _get_knowledge_base_or_404(db: Session, knowledge_base_id: str) -> KnowledgeBase:
    knowledge_base = db.query(KnowledgeBase).filter(KnowledgeBase.id == knowledge_base_id).first()
    if not knowledge_base:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base not found")
    return knowledge_base


def _resolve_knowledge_base_file_path(knowledge_base: KnowledgeBase, require_exists: bool) -> Path:
    stored_path = (settings.project_root / knowledge_base.file_path).resolve()
    storage_root = settings.knowledge_storage_dir.resolve()
    try:
        stored_path.relative_to(storage_root)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Knowledge base file path is outside storage directory",
        ) from exc

    if require_exists and not stored_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base file not found")
    return stored_path


def _normalize_name(name: str | None) -> str | None:
    normalized = (name or "").strip()
    if len(normalized) > MAX_NAME_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Knowledge base name must not exceed {MAX_NAME_LENGTH} characters",
        )
    return normalized or None


def _normalize_category(category: str | None) -> str | None:
    normalized = (category or "").strip()
    if len(normalized) > MAX_CATEGORY_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Category must not exceed {MAX_CATEGORY_LENGTH} characters",
        )
    return normalized or None


def _default_name(file_name: str) -> str:
    return Path(file_name).stem.strip() or file_name
