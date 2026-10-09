"""Embedding helpers shared by ingestion and retrieval."""

from typing import Callable

EmbeddingClient = Callable[[list[str]], list[list[float]]]


def embed_search_texts(
    texts: list[str],
    embed_texts: EmbeddingClient | None,
) -> tuple[list[list[float] | None], str | None]:
    if not embed_texts or not texts:
        return [None for _text in texts], None
    try:
        vectors = embed_texts(texts)
    except Exception as exc:
        return [None for _text in texts], str(exc)
    return [normalize_embedding_vector(vector) for vector in vectors], None


def normalize_embedding_vector(vector: list[float]) -> list[float] | None:
    normalized = [float(value) for value in vector if isinstance(value, (int, float))]
    return normalized or None


def vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in vector) + "]"


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    size = min(len(left), len(right))
    if size == 0:
        return 0.0
    left_values = [float(value) for value in left[:size]]
    right_values = [float(value) for value in right[:size]]
    dot = sum(left_value * right_value for left_value, right_value in zip(left_values, right_values, strict=False))
    left_norm = sum(value * value for value in left_values) ** 0.5
    right_norm = sum(value * value for value in right_values) ** 0.5
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)
