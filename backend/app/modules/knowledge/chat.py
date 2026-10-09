"""RAG question answering over selected knowledge bases, including streaming and conversation history."""

import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Callable, Iterable
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.ai.prompts import RAG_ANSWER_SYSTEM_PROMPT, RAG_ANSWER_USER_PROMPT
from app.modules.knowledge.embeddings import EmbeddingClient
from app.modules.knowledge.models import DocumentChunk, KnowledgeBase, RagConversation, RagMessage
from app.modules.knowledge.retrieval import (
    QueryRewriteClient,
    extract_search_terms,
    search_chunks,
    validate_knowledge_base_ids,
)
from app.modules.knowledge.schemas import (
    RagAnswerJson,
    RagAnswerSection,
    RagChatCreate,
    RagChatOut,
    RagMessageOut,
    RagSourceOut,
)
from app.modules.knowledge.vector_store import VectorStoreClient

STREAM_TOKEN_CHARS = 28
STREAM_TOKEN_DELAY_SECONDS = 0.02

logger = logging.getLogger(__name__)


def chat_with_knowledge_base(
    db: Session,
    payload: RagChatCreate,
    ai_chat: Callable[[str, str], str] | None = None,
    embed_texts: EmbeddingClient | None = None,
    rewrite_queries: QueryRewriteClient | None = None,
    vector_store: VectorStoreClient | None = None,
) -> RagChatOut:
    knowledge_base_ids = validate_knowledge_base_ids(db, payload.knowledge_base_ids)
    conversation = _get_or_create_rag_conversation(db, payload, knowledge_base_ids)
    matches = search_chunks(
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
            if not settings.local_ai_fallback_active:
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
    knowledge_base_ids = validate_knowledge_base_ids(db, payload.knowledge_base_ids)
    conversation = _get_or_create_rag_conversation(db, payload, knowledge_base_ids)
    matches = search_chunks(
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
        if not settings.local_ai_fallback_active:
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


def _build_source_excerpt(content: str, question: str, max_length: int = 900) -> str:
    cleaned = _clean_source_text(content)
    if len(cleaned) <= max_length:
        return cleaned

    terms = extract_search_terms(question)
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
