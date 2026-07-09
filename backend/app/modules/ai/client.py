import json
import logging
import re
from functools import lru_cache
from typing import Callable, Any
from openai import OpenAI
from app.core.config import settings

logger = logging.getLogger(__name__)

def get_ai_client() -> OpenAI:
    """Initialize and return the OpenAI client configured for DashScope."""
    return OpenAI(
        api_key=settings.dashscope_api_key,
        base_url=settings.dashscope_base_url,
    )

def extract_json(text: str) -> str:
    text = text.strip()
    match = re.search(r'```(?:json)?\s*(.*?)\s*```', text, re.DOTALL)
    if match:
        return match.group(1)
    start = text.find('{')
    end = text.rfind('}')
    if start != -1 and end != -1 and end > start:
        return text[start:end+1]
    return text


def normalize_usage(usage: Any) -> dict | None:
    if not usage:
        return None
    if hasattr(usage, "model_dump"):
        usage = usage.model_dump()
    elif not isinstance(usage, dict):
        usage = {
            key: getattr(usage, key)
            for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            if hasattr(usage, key)
        }
    return {
        key: value
        for key, value in usage.items()
        if key in {"prompt_tokens", "completion_tokens", "total_tokens", "reasoning_tokens", "input_tokens", "output_tokens"}
    }


def _chat_model_candidates() -> list[str]:
    models = [
        settings.dashscope_model,
        *[model.strip() for model in settings.dashscope_fallback_models.split(",")],
    ]
    return [model for model in dict.fromkeys(models) if model]


def _chat_completion_with_model_fallback(**kwargs):
    client = get_ai_client()
    last_error: Exception | None = None
    for model in _chat_model_candidates():
        try:
            return client.chat.completions.create(model=model, **kwargs)
        except Exception as exc:
            last_error = exc
            logger.exception("AI chat completion failed for model %s", model)
    if last_error:
        raise last_error
    raise ValueError("No AI chat model configured")


def chat_json(system_prompt: str, user_prompt: str, temperature: float = 0.3) -> dict:
    response = _chat_completion_with_model_fallback(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
        temperature=temperature,
        timeout=settings.ai_request_timeout_seconds,
        extra_body={"enable_thinking": settings.dashscope_enable_thinking},
    )
    content = response.choices[0].message.content
    if not content:
        raise ValueError("Empty response from AI model")
    return json.loads(extract_json(content))


def chat_text(system_prompt: str, user_prompt: str, temperature: float = 0.2) -> str:
    response = _chat_completion_with_model_fallback(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
        timeout=settings.ai_request_timeout_seconds,
        extra_body={"enable_thinking": settings.dashscope_enable_thinking},
    )
    content = response.choices[0].message.content
    if not content:
        raise ValueError("Empty response from AI model")
    return content.strip()


def chat_text_stream(system_prompt: str, user_prompt: str, temperature: float = 0.2):
    client = get_ai_client()
    last_error: Exception | None = None
    for model in _chat_model_candidates():
        emitted = False
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                stream=True,
                timeout=settings.ai_request_timeout_seconds,
                extra_body={"enable_thinking": settings.dashscope_enable_thinking},
            )
            for chunk in response:
                if len(chunk.choices) > 0 and chunk.choices[0].delta.content:
                    emitted = True
                    yield chunk.choices[0].delta.content
            return
        except Exception as exc:
            if emitted:
                raise
            last_error = exc
            logger.exception("AI chat stream failed for model %s", model)
    if last_error:
        raise last_error
    raise ValueError("No AI chat model configured")


def embed_texts(texts: list[str]) -> list[list[float]]:
    provider = settings.embedding_provider.strip().lower()
    if provider == "dashscope":
        return _embed_texts_with_dashscope(texts)
    if provider == "local":
        return _embed_texts_with_local_model(texts)
    raise ValueError(f"Unsupported embedding provider: {settings.embedding_provider}")


def _embed_texts_with_dashscope(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    client = get_ai_client()
    embeddings: list[list[float]] = []
    batch_size = 10
    for start in range(0, len(texts), batch_size):
        response = client.embeddings.create(
            model=settings.dashscope_embedding_model,
            input=texts[start : start + batch_size],
            timeout=settings.ai_request_timeout_seconds,
        )
        embeddings.extend(list(item.embedding) for item in response.data)
    return embeddings


def _embed_texts_with_local_model(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    model = _get_local_embedding_model()
    vectors = []
    for vector in model.embed(texts):
        if hasattr(vector, "tolist"):
            vector = vector.tolist()
        vectors.append([float(value) for value in vector])
    return vectors


@lru_cache
def _get_local_embedding_model():
    try:
        from fastembed import TextEmbedding
    except ImportError as exc:
        raise RuntimeError("fastembed is not installed. Run: pip install fastembed") from exc

    settings.local_embedding_cache_dir.mkdir(parents=True, exist_ok=True)
    return TextEmbedding(
        model_name=settings.local_embedding_model,
        cache_dir=str(settings.local_embedding_cache_dir),
    )


def rewrite_rag_queries(question: str) -> list[str]:
    from app.modules.ai.prompts import RAG_QUERY_REWRITE_SYSTEM_PROMPT, RAG_QUERY_REWRITE_USER_PROMPT

    result = chat_json(
        RAG_QUERY_REWRITE_SYSTEM_PROMPT,
        RAG_QUERY_REWRITE_USER_PROMPT.format(question=question),
        temperature=0.2,
    )
    return _clean_query_list(result.get("queries"), limit=3)


def expand_rag_chunk_queries(chunk: str) -> list[str]:
    from app.modules.ai.prompts import RAG_CHUNK_EXPANSION_SYSTEM_PROMPT, RAG_CHUNK_EXPANSION_USER_PROMPT

    result = chat_json(
        RAG_CHUNK_EXPANSION_SYSTEM_PROMPT,
        RAG_CHUNK_EXPANSION_USER_PROMPT.format(chunk=chunk[:2500]),
        temperature=0.2,
    )
    return _clean_query_list(result.get("queries"), limit=6)


def _clean_query_list(value: Any, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    queries: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        query = item.strip()
        if query and query not in queries:
            queries.append(query)
        if len(queries) >= limit:
            break
    return queries


def analyze_resume_text(text: str) -> dict:
    """
    Call the DashScope/OpenAI API to analyze the resume text.
    Returns a dictionary parsed from the JSON response.
    """
    from app.modules.ai.prompts import RESUME_ANALYSIS_SYSTEM_PROMPT, RESUME_ANALYSIS_USER_PROMPT
    from datetime import datetime
    
    client = get_ai_client()
    current_date = datetime.now().strftime("%Y-%m-%d")
    
    try:
        response = client.chat.completions.create(
            model=settings.dashscope_model,
            messages=[
                {"role": "system", "content": RESUME_ANALYSIS_SYSTEM_PROMPT},
                {"role": "user", "content": RESUME_ANALYSIS_USER_PROMPT.format(current_date=current_date, resume_text=text)},
            ],
            response_format={"type": "json_object"},
            temperature=0.3,
            timeout=settings.ai_request_timeout_seconds,
            extra_body={"enable_thinking": settings.dashscope_enable_thinking},
        )
        
        content = response.choices[0].message.content
        if not content:
            raise ValueError("Empty response from AI model")
            
        json_str = extract_json(content)
        return json.loads(json_str)
        
    except Exception as e:
        raise RuntimeError(f"AI analysis failed: {str(e)}\nRaw Output: {content if 'content' in locals() else 'None'}")

def analyze_resume_stream(text: str, on_usage: Callable[[dict], None] | None = None):
    """
    Call the DashScope/OpenAI API to analyze the resume text and stream the response.
    Yields chunks of text.
    """
    from app.modules.ai.prompts import RESUME_ANALYSIS_SYSTEM_PROMPT, RESUME_ANALYSIS_USER_PROMPT
    from datetime import datetime
    
    client = get_ai_client()
    current_date = datetime.now().strftime("%Y-%m-%d")
    
    try:
        response = client.chat.completions.create(
            model=settings.dashscope_model,
            messages=[
                {"role": "system", "content": RESUME_ANALYSIS_SYSTEM_PROMPT},
                {"role": "user", "content": RESUME_ANALYSIS_USER_PROMPT.format(current_date=current_date, resume_text=text)},
            ],
            response_format={"type": "json_object"},
            temperature=0.3,
            stream=True,
            stream_options={"include_usage": True},
            timeout=settings.ai_request_timeout_seconds,
            extra_body={"enable_thinking": settings.dashscope_enable_thinking},
        )
        
        for chunk in response:
            usage = normalize_usage(getattr(chunk, "usage", None))
            if usage and on_usage:
                on_usage(usage)
            if len(chunk.choices) > 0 and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
                
    except Exception as e:
        yield f"\n\n[ERROR: {str(e)}]"
