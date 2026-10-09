"""Hybrid retrieval: keyword, embedding and vector-store rankings fused with reciprocal rank fusion."""

import re
from typing import Callable

from fastapi import HTTPException, status
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.knowledge.embeddings import (
    EmbeddingClient,
    cosine_similarity,
    normalize_embedding_vector,
    vector_literal,
)
from app.modules.knowledge.models import DocumentChunk, KnowledgeBase
from app.modules.knowledge.vector_store import VectorStoreClient

RRF_K = 60
QueryRewriteClient = Callable[[str], list[str]]


def validate_knowledge_base_ids(db: Session, knowledge_base_ids: list[str]) -> list[str]:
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


def search_chunks(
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
    terms = extract_search_terms(query_text)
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
        score = max((cosine_similarity(query_vector, chunk_vector) for query_vector in query_vectors), default=0.0)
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
        normalized_vector = normalize_embedding_vector(query_vector)
        if not normalized_vector:
            continue
        query_literal = vector_literal(normalized_vector)
        sql = """
            SELECT dc.id AS chunk_id, 1 - (dc.embedding_vector <=> CAST(:query_vector AS vector)) AS score
            FROM document_chunks dc
            JOIN knowledge_bases kb ON kb.id = dc.document_id
            WHERE kb.id = ANY(:knowledge_base_ids)
              AND kb.status = 'parsed'
              AND dc.embedding_vector IS NOT NULL
        """
        params: dict[str, object] = {
            "query_vector": query_literal,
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


def extract_search_terms(text: str) -> list[str]:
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


def _chunk_search_text(chunk: DocumentChunk) -> str:
    metadata = chunk.metadata_json if isinstance(chunk.metadata_json, dict) else {}
    search_text = metadata.get("searchText")
    if isinstance(search_text, str) and search_text.strip():
        return search_text
    expanded_queries = metadata.get("expandedQueries")
    if isinstance(expanded_queries, list):
        return "\n".join([chunk.content, *[str(query) for query in expanded_queries]])
    return chunk.content
