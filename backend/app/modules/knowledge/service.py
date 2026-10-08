import re
import json
import hashlib
import threading
import time
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.ai.prompts import RAG_ANSWER_SYSTEM_PROMPT, RAG_ANSWER_USER_PROMPT
from app.modules.knowledge.models import DocumentChunk, KnowledgeBase, RagConversation, RagMessage
from app.modules.knowledge.schemas import (
    DocumentChunkOut,
    KnowledgeBaseOut,
    KnowledgeBaseUpdate,
    KnowledgeBaseUploadOut,
    RagAnswerJson,
    RagAnswerSection,
    RagChatCreate,
    RagChatOut,
    RagMessageOut,
    RagSourceOut,
)
from app.modules.knowledge.rag_pipeline import DocumentProcessor
from app.modules.knowledge.vector_store import VectorStoreClient
from app.modules.resume.parser import parse_resume_file

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown"}
CHUNK_SIZE = 900
CHUNK_OVERLAP = 120
RRF_K = 60
STREAM_TOKEN_CHARS = 28
STREAM_TOKEN_DELAY_SECONDS = 0.02
STATUS_PARSING = "parsing"
EMBEDDING_STATUS_PENDING = "pending"
EMBEDDING_STATUS_RUNNING = "running"
EMBEDDING_STATUS_SUCCEEDED = "succeeded"
EMBEDDING_STATUS_FAILED = "failed"
MAX_CATEGORY_LENGTH = 100
MAX_NAME_LENGTH = 255

logger = logging.getLogger(__name__)
_processing_lock = threading.Lock()

EmbeddingClient = Callable[[list[str]], list[list[float]]]
QueryRewriteClient = Callable[[str], list[str]]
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


async def upload_knowledge_base(
    db: Session,
    file: UploadFile,
    name: str | None = None,
    category: str | None = None,
) -> KnowledgeBaseUploadOut:
    """Store the file and create the knowledge base; parsing and embedding run later in the background."""
    original_name = Path(file.filename or "").name
    extension = Path(original_name).suffix.lower()

    if not original_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing file name")
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF, DOCX, TXT and Markdown files are supported",
        )

    content = await file.read()
    if len(content) > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size must not exceed {settings.max_upload_size_mb}MB",
        )

    file_hash = hashlib.sha256(content).hexdigest()
    existing = db.query(KnowledgeBase).filter(KnowledgeBase.file_hash == file_hash).first()
    if existing:
        return KnowledgeBaseUploadOut(knowledge_base=_knowledge_base_to_out(existing), duplicate=True)

    knowledge_base_id = str(uuid4())
    safe_name = _safe_file_name(original_name)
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


def chat_with_knowledge_base(
    db: Session,
    payload: RagChatCreate,
    ai_chat: Callable[[str, str], str] | None = None,
    embed_texts: EmbeddingClient | None = None,
    rewrite_queries: QueryRewriteClient | None = None,
    vector_store: VectorStoreClient | None = None,
) -> RagChatOut:
    knowledge_base_ids = _validate_knowledge_base_ids(db, payload.knowledge_base_ids)
    conversation = _get_or_create_rag_conversation(db, payload, knowledge_base_ids)
    matches = _search_chunks(
        db,
        knowledge_base_ids,
        payload.question,
        payload.top_k,
        embed_texts=embed_texts,
        rewrite_queries=rewrite_queries,
        vector_store=vector_store,
    )

    if not matches:
        answer_json = _build_no_evidence_answer_json(payload.question)
        answer = _answer_json_to_markdown(answer_json)
        result = RagChatOut(
            conversation_id=conversation.id,
            knowledge_base_ids=knowledge_base_ids,
            question=payload.question,
            answer=answer,
            answer_json=answer_json,
            has_evidence=False,
            degraded=False,
            answer_source="retrieval",
            error_type=None,
            sources=[],
        )
        _persist_rag_exchange(db, conversation, knowledge_base_ids, payload.question, result.answer, result.sources)
        return result

    sources = _build_rag_sources(matches, payload.question)
    degraded = False
    answer_source = "local_fallback"
    error_type = None
    if ai_chat:
        try:
            answer_lines = _build_rag_answer_with_ai(payload.question, sources, ai_chat)
            answer_json = _answer_markdown_to_json(payload.question, answer_lines)
            answer_source = "llm"
        except Exception as exc:
            if not _can_use_local_ai_fallback():
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"AI RAG answer generation failed: {exc}",
                ) from exc
            logger.exception("AI RAG answer generation failed; using local fallback")
            degraded = True
            answer_source = "local_fallback"
            error_type = "llm_unavailable"
            answer_json = _build_rag_answer_json(payload.question, sources)
            answer_lines = _answer_json_to_markdown(answer_json)
    else:
        answer_json = _build_rag_answer_json(payload.question, sources)
        answer_lines = _answer_json_to_markdown(answer_json)

    result = RagChatOut(
        conversation_id=conversation.id,
        knowledge_base_ids=knowledge_base_ids,
        question=payload.question,
        answer=answer_lines,
        answer_json=answer_json,
        has_evidence=True,
        degraded=degraded,
        answer_source=answer_source,
        error_type=error_type,
        sources=sources,
    )
    _persist_rag_exchange(db, conversation, knowledge_base_ids, payload.question, result.answer, result.sources)
    return result


def stream_chat_with_knowledge_base(
    db: Session,
    payload: RagChatCreate,
    ai_chat_stream: Callable[[str, str], Iterable[str]] | None = None,
    embed_texts: EmbeddingClient | None = None,
    rewrite_queries: QueryRewriteClient | None = None,
    vector_store: VectorStoreClient | None = None,
):
    knowledge_base_ids = _validate_knowledge_base_ids(db, payload.knowledge_base_ids)
    conversation = _get_or_create_rag_conversation(db, payload, knowledge_base_ids)
    matches = _search_chunks(
        db,
        knowledge_base_ids,
        payload.question,
        payload.top_k,
        embed_texts=embed_texts,
        rewrite_queries=rewrite_queries,
        vector_store=vector_store,
    )

    if not matches:
        answer_json = _build_no_evidence_answer_json(payload.question)
        answer = _answer_json_to_markdown(answer_json)
        result = RagChatOut(
            conversation_id=conversation.id,
            knowledge_base_ids=knowledge_base_ids,
            question=payload.question,
            answer=answer,
            answer_json=answer_json,
            has_evidence=False,
            degraded=False,
            answer_source="retrieval",
            error_type=None,
            sources=[],
        )
        _persist_rag_exchange(db, conversation, knowledge_base_ids, payload.question, result.answer, result.sources)
        yield _sse_event(
            "meta",
            {
                "conversation_id": conversation.id,
                "question": payload.question,
                "has_evidence": False,
                "degraded": False,
                "answer_source": "retrieval",
                "error_type": None,
            },
        )
        yield from _sse_token_events(result.answer)
        yield _sse_event("done", result.model_dump(mode="json"))
        return

    sources = _build_rag_sources(matches, payload.question)

    yield _sse_event(
        "meta",
        {
            "conversation_id": conversation.id,
            "question": payload.question,
            "has_evidence": True,
            "degraded": False,
            "answer_source": "llm" if ai_chat_stream else "local_fallback",
            "error_type": None,
        },
    )

    answer_parts: list[str] = []
    degraded = False
    answer_source = "llm" if ai_chat_stream else "local_fallback"
    error_type = None
    try:
        if ai_chat_stream:
            prompt = RAG_ANSWER_USER_PROMPT.format(
                question=payload.question,
                context=_build_rag_context(sources),
            )
            for chunk in ai_chat_stream(RAG_ANSWER_SYSTEM_PROMPT, prompt):
                if not chunk:
                    continue
                tokens = list(_iter_stream_text_tokens(chunk))
                for token in tokens:
                    answer_parts.append(token)
                    yield _sse_event("token", {"markdown_delta": token})
                    if len(tokens) > 1:
                        time.sleep(STREAM_TOKEN_DELAY_SECONDS)
        else:
            answer_json = _build_rag_answer_json(payload.question, sources)
            answer = _answer_json_to_markdown(answer_json)
            answer_parts.append(answer)
            yield from _sse_token_events(answer)
    except Exception as exc:
        if not _can_use_local_ai_fallback():
            yield _sse_event("error", f"AI RAG answer generation failed: {exc}")
            return
        logger.exception("AI RAG stream generation failed; using local fallback")
        degraded = True
        answer_source = "local_fallback"
        error_type = "llm_unavailable"
        fallback_answer_json = _build_rag_answer_json(payload.question, sources)
        fallback_answer = _answer_json_to_markdown(fallback_answer_json)
        answer_parts = [fallback_answer]
        yield from _sse_token_events(fallback_answer)

    answer = _clean_model_answer("".join(answer_parts))
    if not answer:
        degraded = True
        answer_source = "local_fallback"
        error_type = error_type or "empty_llm_response"
        fallback_answer_json = _build_rag_answer_json(payload.question, sources)
        answer = _answer_json_to_markdown(fallback_answer_json)
        answer_json = fallback_answer_json
    else:
        answer_json = _answer_markdown_to_json(payload.question, answer)
    result = RagChatOut(
        conversation_id=conversation.id,
        knowledge_base_ids=knowledge_base_ids,
        question=payload.question,
        answer=answer,
        answer_json=answer_json,
        has_evidence=True,
        degraded=degraded,
        answer_source=answer_source,
        error_type=error_type,
        sources=sources,
    )
    _persist_rag_exchange(db, conversation, knowledge_base_ids, payload.question, result.answer, result.sources)
    yield _sse_event("done", result.model_dump(mode="json"))


def list_rag_conversation_messages(db: Session, conversation_id: str) -> list[RagMessageOut]:
    conversation = db.query(RagConversation).filter(RagConversation.id == conversation_id).first()
    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RAG conversation not found")

    messages = (
        db.query(RagMessage)
        .filter(RagMessage.conversation_id == conversation_id)
        .order_by(RagMessage.created_at.asc())
        .all()
    )
    return [_message_to_out(message) for message in messages]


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
        chunk_embeddings, embedding_error = _embed_search_texts(search_texts, embed_texts)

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


def split_document_text(
    text: str,
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
    prefer_markdown_sections: bool = False,
) -> list[str]:
    if prefer_markdown_sections:
        markdown_chunks = _split_markdown_sections(text, chunk_size)
        if markdown_chunks:
            return markdown_chunks

    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return []
    if len(normalized) <= chunk_size:
        return [normalized]

    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        chunks.append(normalized[start:end].strip())
        if end >= len(normalized):
            break
        start = max(end - overlap, start + 1)
    return [chunk for chunk in chunks if chunk]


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


def _split_markdown_sections(text: str, chunk_size: int) -> list[str]:
    blocks = [block.strip() for block in re.split(r"\n\s*\n+", text) if block.strip()]
    if not blocks:
        return []

    chunks: list[str] = []
    current = ""
    for block in blocks:
        if current and _is_markdown_question_heading(block):
            chunks.extend(_split_oversized_markdown_section(current, chunk_size))
            current = block
            continue

        candidate = f"{current}\n\n{block}".strip() if current else block
        if len(candidate) <= chunk_size:
            current = candidate
            continue
        if current:
            chunks.extend(_split_oversized_markdown_section(current, chunk_size))
        if len(block) <= chunk_size:
            current = block
        else:
            chunks.extend(_split_oversized_markdown_section(block, chunk_size))
            current = ""
    if current:
        chunks.extend(_split_oversized_markdown_section(current, chunk_size))
    return chunks


def _is_markdown_question_heading(block: str) -> bool:
    first_line = block.splitlines()[0].strip()
    if len(first_line) > 120:
        return False
    has_question_prefix = re.match(r"^(?:\d+[.)、]|第[一二三四五六七八九十百千万0-9]+[题、.])\s*.+", first_line)
    has_question_mark = bool(re.search(r"[？?]", first_line))
    has_question_term = bool(
        re.search(r"是什么|为什么|如何|怎么|怎么办|哪些|有什么|有哪些|区别|对比|原理|机制|作用|优缺点", first_line)
    )
    looks_like_sentence = first_line.endswith(("。", "；", ";"))
    return bool((has_question_prefix or has_question_mark or has_question_term) and not looks_like_sentence)


def _split_oversized_markdown_section(section: str, chunk_size: int) -> list[str]:
    if len(section) <= chunk_size:
        return [section]
    return split_document_text(section, chunk_size=chunk_size, overlap=CHUNK_OVERLAP)


def _validate_knowledge_base_ids(db: Session, knowledge_base_ids: list[str]) -> list[str]:
    requested_ids = list(dict.fromkeys(knowledge_base_id for knowledge_base_id in knowledge_base_ids if knowledge_base_id))
    if not requested_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请至少选择一个知识库")

    valid_ids = {
        row[0]
        for row in db.query(KnowledgeBase.id).filter(KnowledgeBase.id.in_(requested_ids)).all()
    }
    missing_ids = [knowledge_base_id for knowledge_base_id in requested_ids if knowledge_base_id not in valid_ids]
    if missing_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识库不存在: {', '.join(missing_ids)}",
        )
    return requested_ids


def _build_rag_sources(
    matches: list[tuple[DocumentChunk, KnowledgeBase, float]],
    question: str,
) -> list[RagSourceOut]:
    sources: list[RagSourceOut] = []
    for chunk, knowledge_base, score in matches:
        metadata = chunk.metadata_json if isinstance(chunk.metadata_json, dict) else {}
        sources.append(
            RagSourceOut(
                knowledge_base_id=knowledge_base.id,
                knowledge_base_name=knowledge_base.name,
                document_id=knowledge_base.id,
                document_name=knowledge_base.file_name,
                chunk_id=chunk.id,
                chunk_index=chunk.chunk_index,
                chunk_type=metadata.get("chunkType"),
                score=round(float(score), 6),
                question=metadata.get("question"),
                snippet=_build_source_excerpt(chunk.content, question),
            )
        )
    return sources


def _search_chunks(
    db: Session,
    knowledge_base_ids: list[str],
    question: str,
    top_k: int,
    embed_texts: EmbeddingClient | None = None,
    rewrite_queries: QueryRewriteClient | None = None,
    vector_store: VectorStoreClient | None = None,
) -> list[tuple[DocumentChunk, KnowledgeBase, float]]:
    return _hybrid_search_chunks(
        db,
        knowledge_base_ids,
        question,
        top_k,
        embed_texts=embed_texts,
        rewrite_queries=rewrite_queries,
        vector_store=vector_store,
    )


def _hybrid_search_chunks(
    db: Session,
    knowledge_base_ids: list[str],
    question: str,
    top_k: int,
    embed_texts: EmbeddingClient | None = None,
    rewrite_queries: QueryRewriteClient | None = None,
    vector_store: VectorStoreClient | None = None,
) -> list[tuple[DocumentChunk, KnowledgeBase, float]]:
    queries = _build_search_queries(question, rewrite_queries)
    query = (
        db.query(DocumentChunk, KnowledgeBase)
        .join(KnowledgeBase, DocumentChunk.document_id == KnowledgeBase.id)
        .filter(
            KnowledgeBase.id.in_(knowledge_base_ids),
            KnowledgeBase.status == "parsed",
        )
    )

    rows = query.all()
    if not rows:
        return []

    lexical_ranked = _rank_chunks_by_keywords(rows, queries)
    local_vector_ranked = _rank_chunks_by_vector_store(rows, knowledge_base_ids, queries, embed_texts, vector_store)
    pgvector_ranked = (
        _rank_chunks_by_pgvector(
            db,
            rows,
            knowledge_base_ids,
            queries,
            embed_texts,
        )
        if settings.use_pgvector
        else []
    )
    vector_ranked = _rank_chunks_by_vector(rows, queries, embed_texts)
    if not lexical_ranked:
        local_vector_ranked = _filter_min_score(local_vector_ranked, settings.rag_min_vector_only_score)
        pgvector_ranked = _filter_min_score(pgvector_ranked, settings.rag_min_vector_only_score)
        vector_ranked = _filter_min_score(vector_ranked, settings.rag_min_vector_only_score)
    fused = _fuse_rankings([lexical_ranked, local_vector_ranked, pgvector_ranked, vector_ranked])
    return fused[:top_k]


def _rank_chunks_by_keywords(
    rows: list[tuple[DocumentChunk, KnowledgeBase]],
    queries: list[str],
) -> list[tuple[DocumentChunk, KnowledgeBase, float]]:
    scored: list[tuple[DocumentChunk, KnowledgeBase, float]] = []
    for chunk, document in rows:
        search_text = _chunk_search_text(chunk).lower()
        best_score = max(
            (_score_chunk_for_query(search_text, query_text) for query_text in queries),
            default=0.0,
        )
        if best_score <= 0:
            continue
        scored.append((chunk, document, best_score))

    scored.sort(key=lambda item: (-item[2], item[0].chunk_index))
    return scored


def _score_chunk_for_query(search_text: str, query_text: str) -> float:
    terms = _extract_search_terms(query_text)
    required_ascii_terms = _extract_ascii_search_terms(query_text)
    if not terms:
        return 0.0

    ascii_hits = [term for term in required_ascii_terms if term in search_text]
    strong_ascii_match = len(required_ascii_terms) >= 2 and len(ascii_hits) >= 2

    # ASCII 必须词过滤
    if len(required_ascii_terms) >= 2 and not strong_ascii_match:
        return 0.0

    long_terms = [t for t in terms if len(t) >= 4]
    short_terms = [t for t in terms if len(t) < 4]
    long_hits = [t for t in long_terms if t in search_text]

    # 长词数 > 1 时要求命中过半，避免顺带一提就蹭分。
    # 但明确的双 ASCII 查询（如 "KV Cache"）已经足够强，不再被中文补充问法过滤掉。
    if long_terms and not strong_ascii_match:
        min_long_hits = max(1, len(long_terms) // 2) if len(long_terms) > 1 else 1
        if len(long_hits) < min_long_hits:
            return 0.0

    score = 0.0

    # 长词：按词长指数加成
    for term in long_hits:
        if len(term) >= 6:
            score += 12.0
        elif len(term) >= 5:
            score += 8.0
        else:
            score += 5.0

    # 短词：最多贡献与长词等量的分
    short_score = sum(1.0 for t in short_terms if t in search_text)
    if long_terms and score > 0:
        short_score = min(short_score, score)
    score += short_score

    # 明确命中多个 ASCII 术语时给一点基础分，避免被无关中文问法掩盖。
    if strong_ascii_match:
        score += float(len(ascii_hits))

    # 命中率奖励：80%+ 命中率奖励 50%，60%+ 奖励 20%
    hit_ratio = len(long_hits) / len(long_terms) if long_terms else 0
    if hit_ratio >= 0.8:
        score *= 1.5
    elif hit_ratio >= 0.6:
        score *= 1.2

    return score


def _rank_chunks_by_vector(
    rows: list[tuple[DocumentChunk, KnowledgeBase]],
    queries: list[str],
    embed_texts: EmbeddingClient | None,
) -> list[tuple[DocumentChunk, KnowledgeBase, float]]:
    if not embed_texts:
        return []

    embedded_rows = [(chunk, document) for chunk, document in rows if isinstance(chunk.embedding, list)]
    if not embedded_rows:
        return []

    try:
        query_vectors = embed_texts(queries)
    except Exception:
        return []

    scored: list[tuple[DocumentChunk, KnowledgeBase, float]] = []
    for chunk, document in embedded_rows:
        chunk_vector = [float(value) for value in chunk.embedding or [] if isinstance(value, (int, float))]
        if not chunk_vector:
            continue
        score = max((_cosine_similarity(query_vector, chunk_vector) for query_vector in query_vectors), default=0.0)
        if score >= settings.rag_min_vector_score:
            scored.append((chunk, document, score))

    scored.sort(key=lambda item: (-item[2], item[0].chunk_index))
    return scored


def _rank_chunks_by_vector_store(
    rows: list[tuple[DocumentChunk, KnowledgeBase]],
    knowledge_base_ids: list[str],
    queries: list[str],
    embed_texts: EmbeddingClient | None,
    vector_store: VectorStoreClient | None,
) -> list[tuple[DocumentChunk, KnowledgeBase, float]]:
    if not vector_store or not embed_texts:
        return []

    try:
        query_vectors = embed_texts(queries)
        matches = vector_store.search(
            query_vectors=query_vectors,
            top_k=20,
            document_ids=knowledge_base_ids,
        )
    except Exception:
        return []

    row_by_chunk_id = {chunk.id: (chunk, document) for chunk, document in rows}
    ranked: list[tuple[DocumentChunk, KnowledgeBase, float]] = []
    for chunk_id, score in matches:
        row = row_by_chunk_id.get(chunk_id)
        if row is None:
            continue
        chunk, document = row
        normalized_score = float(score)
        if normalized_score >= settings.rag_min_vector_score:
            ranked.append((chunk, document, normalized_score))

    ranked.sort(key=lambda item: (-item[2], item[0].chunk_index))
    return ranked


def _rank_chunks_by_pgvector(
    db: Session,
    rows: list[tuple[DocumentChunk, KnowledgeBase]],
    knowledge_base_ids: list[str],
    queries: list[str],
    embed_texts: EmbeddingClient | None,
) -> list[tuple[DocumentChunk, KnowledgeBase, float]]:
    if db.bind is None or db.bind.dialect.name != "postgresql" or not embed_texts:
        return []

    try:
        query_vectors = embed_texts(queries)
    except Exception:
        return []
    if not query_vectors:
        return []

    row_by_chunk_id = {chunk.id: (chunk, document) for chunk, document in rows}
    combined: dict[str, tuple[DocumentChunk, KnowledgeBase, float]] = {}
    for query_vector in query_vectors:
        normalized_vector = _normalize_embedding_vector(query_vector)
        if not normalized_vector:
            continue
        vector_literal = _vector_literal(normalized_vector)
        sql = """
            SELECT dc.id AS chunk_id, 1 - (dc.embedding_vector <=> CAST(:query_vector AS vector)) AS score
            FROM document_chunks dc
            JOIN knowledge_bases kb ON kb.id = dc.document_id
            WHERE kb.id = ANY(:knowledge_base_ids)
              AND kb.status = 'parsed'
              AND dc.embedding_vector IS NOT NULL
        """
        params: dict[str, object] = {
            "query_vector": vector_literal,
            "knowledge_base_ids": knowledge_base_ids,
        }
        sql += " ORDER BY dc.embedding_vector <=> CAST(:query_vector AS vector) LIMIT 20"

        try:
            matches = db.execute(sql_text(sql), params).mappings().all()
        except Exception:
            return []

        for match in matches:
            chunk_id = str(match["chunk_id"])
            if chunk_id not in row_by_chunk_id:
                continue
            chunk, document = row_by_chunk_id[chunk_id]
            score = float(match["score"] or 0)
            if score < settings.rag_min_vector_score:
                continue
            _, _, current = combined.get(chunk_id, (chunk, document, 0.0))
            combined[chunk_id] = (chunk, document, max(current, score))

    ranked = list(combined.values())
    ranked.sort(key=lambda item: (-item[2], item[0].chunk_index))
    return ranked


def _fuse_rankings(
    rankings: list[list[tuple[DocumentChunk, KnowledgeBase, float]]],
) -> list[tuple[DocumentChunk, KnowledgeBase, float]]:
    by_chunk_id: dict[str, tuple[DocumentChunk, KnowledgeBase, float]] = {}
    for ranking in rankings:
        for rank, (chunk, document, raw_score) in enumerate(ranking, start=1):
            _, _, current_score = by_chunk_id.get(chunk.id, (chunk, document, 0.0))
            fused_score = current_score + (1 / (RRF_K + rank)) + (raw_score * 0.0001)
            by_chunk_id[chunk.id] = (chunk, document, fused_score)

    fused = list(by_chunk_id.values())
    fused.sort(key=lambda item: (-item[2], item[0].chunk_index))
    return fused


def _filter_min_score(
    ranking: list[tuple[DocumentChunk, KnowledgeBase, float]],
    min_score: float,
) -> list[tuple[DocumentChunk, KnowledgeBase, float]]:
    return [item for item in ranking if item[2] >= min_score]


def _build_search_queries(question: str, rewrite_queries: QueryRewriteClient | None) -> list[str]:
    queries = [question.strip()]
    if rewrite_queries:
        try:
            queries.extend(rewrite_queries(question))
        except Exception:
            pass
    return [query for query in dict.fromkeys(query.strip() for query in queries) if query]


def _extract_search_terms(text: str) -> list[str]:
    lowered = text.lower()
    ascii_terms = _extract_ascii_search_terms(lowered)
    chinese_terms: list[str] = []
    for raw_term in re.findall(r"[\u4e00-\u9fff]{2,}", lowered):
        chinese_terms.extend(_expand_chinese_search_terms(raw_term))
    terms = [term for term in [*ascii_terms, *chinese_terms] if len(term) >= 2]
    stop_words = {"为什么", "如何", "怎么", "可以", "需要", "哪些", "什么", "是什么", "怎么办"}
    return [term for term in dict.fromkeys(terms) if term not in stop_words]


def _extract_ascii_search_terms(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"[a-z0-9][a-z0-9+#._-]*", text.lower())))


def _expand_chinese_search_terms(term: str) -> list[str]:
    """
    对中文词组生成检索候选词列表。

    策略：
    - 去掉尾部疑问词（是什么/如何/怎么...）
    - 保留完整词组（最重要）
    - 对长词（>4字）额外生成 4字滑窗切片（保留语义）
    - 不再生成 2字滑窗——2字词过于通用，会导致无关 chunk 大量蹭分
    """
    cleaned = re.sub(r"(是什么|怎么办|为什么|如何|怎么|哪些|什么|有哪些|区别|对比)", "", term).strip()
    if not cleaned:
        cleaned = term
    candidates = [cleaned]
    # 只对超长词（>6字）做 4字滑窗，保留核心语义片段
    if len(cleaned) > 6:
        candidates.extend(cleaned[i: i + 4] for i in range(0, len(cleaned) - 3))
    # 对 4-6 字词，额外保留前半和后半（避免中间关键字丢失）
    elif len(cleaned) >= 4:
        mid = len(cleaned) // 2
        candidates.append(cleaned[:mid + 1])
        candidates.append(cleaned[mid:])
    return [c for c in dict.fromkeys(candidates) if len(c) >= 2]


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


def _embed_search_texts(
    texts: list[str],
    embed_texts: EmbeddingClient | None,
) -> tuple[list[list[float] | None], str | None]:
    if not embed_texts or not texts:
        return [None for _text in texts], None
    try:
        vectors = embed_texts(texts)
    except Exception as exc:
        return [None for _text in texts], str(exc)
    return [_normalize_embedding_vector(vector) for vector in vectors], None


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


def _normalize_embedding_vector(vector: list[float]) -> list[float] | None:
    normalized = [float(value) for value in vector if isinstance(value, (int, float))]
    return normalized or None


def _write_pgvector_embeddings(
    db: Session,
    chunks: list[DocumentChunk],
    embeddings: list[list[float] | None],
) -> None:
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return

    for chunk, embedding in zip(chunks, embeddings):
        if not embedding:
            continue
        try:
            db.execute(
                sql_text("UPDATE document_chunks SET embedding_vector = CAST(:embedding AS vector) WHERE id = :chunk_id"),
                {"embedding": _vector_literal(embedding), "chunk_id": chunk.id},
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
    for chunk, embedding in zip(chunks, embeddings):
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


def _vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in vector) + "]"


def _chunk_search_text(chunk: DocumentChunk) -> str:
    metadata = chunk.metadata_json if isinstance(chunk.metadata_json, dict) else {}
    search_text = metadata.get("searchText")
    if isinstance(search_text, str) and search_text.strip():
        return search_text
    expanded_queries = metadata.get("expandedQueries")
    if isinstance(expanded_queries, list):
        return "\n".join([chunk.content, *[str(query) for query in expanded_queries]])
    return chunk.content


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    size = min(len(left), len(right))
    if size == 0:
        return 0.0
    left_values = [float(value) for value in left[:size]]
    right_values = [float(value) for value in right[:size]]
    dot = sum(left_value * right_value for left_value, right_value in zip(left_values, right_values))
    left_norm = sum(value * value for value in left_values) ** 0.5
    right_norm = sum(value * value for value in right_values) ** 0.5
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def _build_source_excerpt(content: str, question: str, max_length: int = 900) -> str:
    cleaned = _clean_source_text(content)
    if len(cleaned) <= max_length:
        return cleaned

    terms = _extract_search_terms(question)
    lowered = cleaned.lower()
    first_hit = min(
        [lowered.find(term) for term in terms if lowered.find(term) >= 0],
        default=0,
    )
    sentences = re.split(r"(?<=[。！？.!?])\s+", cleaned)
    selected: list[str] = []
    total_length = 0

    for sentence in sentences:
        sentence_lower = sentence.lower()
        if not selected and not any(term in sentence_lower for term in terms):
            continue
        if total_length + len(sentence) > max_length and selected:
            break
        selected.append(sentence)
        total_length += len(sentence)

    if not selected:
        selected = [cleaned[:max_length].strip()]
    return " ".join(selected).strip()


def _build_rag_answer(question: str, sources: list[RagSourceOut]) -> str:
    return _answer_json_to_markdown(_build_rag_answer_json(question, sources))


def _build_rag_answer_json(question: str, sources: list[RagSourceOut]) -> RagAnswerJson:
    evidence = [_clean_source_text(source.snippet) for source in sources if source.snippet.strip()]
    key_points: list[str] = []
    seen: set[str] = set()

    for source_text in evidence:
        for sentence in re.split(r"(?<=[。！？.!?])\s+", source_text):
            cleaned_sentence = _remove_question_echo(_clean_answer_sentence(sentence), question)
            if len(cleaned_sentence) < 8 or cleaned_sentence in seen:
                continue
            if _normalize_for_compare(cleaned_sentence) == _normalize_for_compare(question):
                continue
            key_points.append(cleaned_sentence)
            seen.add(cleaned_sentence)
            if len(key_points) >= 8:
                break
        if len(key_points) >= 8:
            break

    if not key_points:
        key_points = evidence[:3]

    return RagAnswerJson(
        title="核心答案",
        summary="可以从知识库中提炼出这些要点：",
        sections=[
            RagAnswerSection(
                heading="核心要点",
                bullets=key_points,
            )
        ],
    )


def _build_no_evidence_answer(question: str) -> str:
    return _answer_json_to_markdown(_build_no_evidence_answer_json(question))


def _build_no_evidence_answer_json(question: str) -> RagAnswerJson:
    return RagAnswerJson(
        title="知识库中没有找到相关依据",
        summary="当前知识库没有检索到足够相关的资料。回答不会自动联网搜索，也不会编造知识库里没有的结论。",
        next_steps=[
            "上传相关资料，尤其是包含该问题答案的文档，再重新提问。",
            "换一个更具体的问题，使用资料里的关键词。",
            "如果确实需要联网搜索，可以后续单独开启“联网补充”模式，并在界面上明确标记来源。",
        ],
    )


def _answer_json_to_markdown(answer_json: RagAnswerJson) -> str:
    lines = [f"## {answer_json.title}"]
    if answer_json.summary:
        lines.extend(["", answer_json.summary.strip()])

    for section in answer_json.sections:
        lines.extend(["", f"### {section.heading}"])
        for bullet in section.bullets:
            lines.append(f"- {bullet}")

    if answer_json.next_steps:
        lines.extend(["", "### 你可以这样处理"])
        for index, step in enumerate(answer_json.next_steps, start=1):
            lines.append(f"{index}. {step}")

    return "\n".join(lines).strip()


def _answer_markdown_to_json(question: str, answer: str) -> RagAnswerJson:
    cleaned = _clean_model_answer(answer)
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    bullets = [
        re.sub(r"^[-•]\s*", "", line)
        for line in lines
        if re.match(r"^[-•]\s+", line)
    ]
    title = "核心答案"
    summary_lines = [line for line in lines if not re.match(r"^(#{1,6}\s+|[-•]\s+|\d+[.)、]\s+)", line)]
    summary = _remove_question_echo("\n".join(summary_lines).strip(), question) or "可以从知识库中提炼出这些要点："
    sections = [RagAnswerSection(heading="核心要点", bullets=bullets)] if bullets else []
    return RagAnswerJson(title=title, summary=summary, sections=sections)


def _build_rag_answer_with_ai(
    question: str,
    sources: list[RagSourceOut],
    ai_chat: Callable[[str, str], str],
) -> str:
    context = _build_rag_context(sources)
    prompt = RAG_ANSWER_USER_PROMPT.format(question=question, context=context)
    answer = _clean_model_answer(ai_chat(RAG_ANSWER_SYSTEM_PROMPT, prompt))
    if not answer:
        raise ValueError("AI RAG answer is empty")
    return answer


def _build_rag_context(sources: list[RagSourceOut], max_length: int = 3600) -> str:
    parts: list[str] = []
    current_length = 0
    for index, source in enumerate(sources, start=1):
        snippet = _clean_source_text(source.snippet)
        if not snippet:
            continue
        block = f"资料 {index}（{source.document_name}）：\n{snippet}"
        if current_length + len(block) > max_length and parts:
            break
        parts.append(block)
        current_length += len(block)
    return "\n\n".join(parts)


def _clean_model_answer(answer: str) -> str:
    text = answer.strip()
    text = re.sub(r"```(?:\w+)?\s*", "", text)
    text = text.replace("```", "")
    text = re.sub(r"(\*\*|__)(.*?)\1", r"\2", text)
    text = re.sub(r"(\*|_)(.*?)\1", r"\2", text)
    text = text.replace("\\(", "(").replace("\\)", ")").replace("\\[", "[").replace("\\]", "]")
    text = re.sub(r"\n\s*(参考来源|来源片段|Sources?)\s*[:：].*$", "", text, flags=re.IGNORECASE | re.DOTALL)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _sse_event(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _sse_token_events(text: str):
    first = True
    for token in _iter_stream_text_tokens(text):
        if not first:
            time.sleep(STREAM_TOKEN_DELAY_SECONDS)
        yield _sse_event("token", {"markdown_delta": token})
        first = False


def _iter_stream_text_tokens(text: str):
    buffer = ""
    for char in text:
        buffer += char
        if len(buffer) >= STREAM_TOKEN_CHARS or char in "\n。！？!?；;":
            yield buffer
            buffer = ""
    if buffer:
        yield buffer


def _clean_source_text(content: str) -> str:
    text = re.sub(r"\s+", " ", content).strip()
    text = re.sub(r"(\*\*|__)(.*?)\1", r"\2", text)
    text = re.sub(r"(\*|_)(.*?)\1", r"\2", text)
    text = text.replace("\\(", "(").replace("\\)", ")").replace("\\[", "[").replace("\\]", "]")
    text = re.sub(r"(^|\s)-\s+", r"\1", text)
    return text


def _clean_answer_sentence(sentence: str) -> str:
    cleaned = _clean_source_text(sentence)
    cleaned = cleaned.strip(" -:：")
    cleaned = re.sub(r"^(结论|原因|补充|核心|要点)\s*[:：]\s*", "", cleaned)
    return cleaned


def _remove_question_echo(text: str, question: str) -> str:
    cleaned = text.strip()
    question_text = question.strip()
    variants = {
        question_text,
        question_text.rstrip("？?"),
        f"“{question_text}”",
        f"\"{question_text}\"",
    }
    for variant in sorted(variants, key=len, reverse=True):
        if variant:
            cleaned = cleaned.replace(variant, "")
    cleaned = re.sub(r"^\s*(针对|关于)\s*[，,:：]*\s*", "", cleaned)
    cleaned = re.sub(r"^\s*(可以这样回答|回答如下)\s*[，,:：]*\s*", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip(" ，,。:：-—")


def _normalize_for_compare(text: str) -> str:
    return re.sub(r"\W+", "", text.lower())


def _can_use_local_ai_fallback() -> bool:
    return settings.ai_local_fallback_enabled and settings.app_env.lower() in {"development", "local", "test"}


def _get_or_create_rag_conversation(
    db: Session,
    payload: RagChatCreate,
    knowledge_base_ids: list[str],
) -> RagConversation:
    if payload.conversation_id:
        conversation = db.query(RagConversation).filter(RagConversation.id == payload.conversation_id).first()
        if not conversation:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RAG conversation not found")
        # The selection may change between follow-up questions; remember the latest one.
        conversation.knowledge_base_ids = knowledge_base_ids
        return conversation

    now = datetime.now(timezone.utc)
    conversation = RagConversation(
        id=str(uuid4()),
        knowledge_base_ids=knowledge_base_ids,
        title=payload.question.strip()[:200],
        created_at=now,
        updated_at=now,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def _persist_rag_exchange(
    db: Session,
    conversation: RagConversation,
    knowledge_base_ids: list[str],
    question: str,
    answer: str,
    sources: list[RagSourceOut],
) -> None:
    now = datetime.now(timezone.utc)
    db.add(
        RagMessage(
            id=str(uuid4()),
            conversation_id=conversation.id,
            role="user",
            content=question,
            sources_json=[],
            created_at=now,
        )
    )
    db.add(
        RagMessage(
            id=str(uuid4()),
            conversation_id=conversation.id,
            role="assistant",
            content=answer,
            sources_json=[source.model_dump(mode="json") for source in sources],
            created_at=now,
        )
    )
    db.query(KnowledgeBase).filter(KnowledgeBase.id.in_(knowledge_base_ids)).update(
        {KnowledgeBase.question_count: KnowledgeBase.question_count + 1},
        synchronize_session=False,
    )
    conversation.updated_at = now
    db.commit()


def _message_to_out(message: RagMessage) -> RagMessageOut:
    sources = [RagSourceOut(**source) for source in (message.sources_json or [])]
    return RagMessageOut(
        id=message.id,
        conversation_id=message.conversation_id,
        role=message.role,
        content=message.content,
        sources=sources,
        created_at=message.created_at,
    )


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


def _safe_file_name(file_name: str) -> str:
    safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", file_name).strip()
    return safe_name or "knowledge-document"
