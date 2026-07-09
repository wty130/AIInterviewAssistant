# RAG Vector Stack

This project now uses a lightweight local vector stack for personal learning and interview demos:

- Vector database: LanceDB
- Embedding provider: local open-source model through FastEmbed
- Default embedding model: `BAAI/bge-small-zh-v1.5`
- LanceDB data directory: `backend/storage/lancedb`
- Model cache directory: `backend/storage/models`

The embedding model is free to run locally. The first run downloads model files and caches them under `backend/storage/models`; later runs reuse the cached files.

## Configuration

Relevant backend environment variables:

```env
EMBEDDING_PROVIDER=local
LOCAL_EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
VECTOR_STORE_BACKEND=lancedb
LANCEDB_TABLE_NAME=document_chunks
USE_PGVECTOR=false
RAG_MIN_VECTOR_SCORE=0.5
RAG_MIN_VECTOR_ONLY_SCORE=0.55
```

`DASHSCOPE_EMBEDDING_MODEL` is still present for the old DashScope embedding path, but it is only used when `EMBEDDING_PROVIDER=dashscope`.

`RAG_MIN_VECTOR_SCORE` prevents unrelated nearest-neighbor results from being treated as evidence. Vector databases can always return the nearest chunks even when the knowledge base does not actually contain the answer, so low-confidence vector-only matches are rejected.

`RAG_MIN_VECTOR_ONLY_SCORE` is stricter and applies when there is no keyword overlap. This reduces cross-topic answers caused by vector search returning the nearest available chunk from the wrong topic.

## Missing Answers

The knowledge-base assistant does not automatically search the internet. If no reliable evidence is found in the selected documents, it returns a no-evidence response and asks the user to upload relevant material, ask a more specific question, or explicitly enable a future web-search mode.

This keeps normal RAG answers grounded in uploaded documents instead of mixing unknown web content into knowledge-base answers.

## Answer Format

The backend returns both:

- `answer_json`: a structured answer object with title, summary, sections, and next steps.
- `answer`: Markdown generated from `answer_json`, kept for streaming display, copy, and backward compatibility.

The streaming API sends token events as JSON objects:

```json
{"markdown_delta": "partial markdown text"}
```

The frontend appends these deltas and renders the live answer with `react-markdown` and `remark-gfm`.

## Chunking Strategy

Knowledge documents are split before embedding:

- Markdown files first try structure-aware splitting.
- Numbered interview-style question headings such as `21. GIL 是什么？` start a new chunk.
- Normal numbered list items, such as steps under a question, stay inside the current chunk.
- Oversized sections fall back to fixed-size splitting.
- Fixed-size fallback uses `CHUNK_SIZE=900` and `CHUNK_OVERLAP=120`.

When chunking rules change, rebuild existing chunks and LanceDB vectors:

```powershell
cd backend
python scripts\rebuild_knowledge_chunks.py
```

## Deployment Notes

For a single-server or single-container deployment, mount persistent storage for:

- `backend/storage/lancedb`
- `backend/storage/models`
- uploaded files under `backend/storage/knowledge` and `backend/storage/resumes`

If these directories are not persisted, uploaded documents, vector indexes, and downloaded model files can be lost during redeploys.

## Reindex Existing Documents

If the embedding model changes, LanceDB is deleted, or old documents were uploaded before LanceDB was enabled, rebuild the local vector index from existing parsed chunks:

```powershell
cd backend
python scripts\reindex_lancedb.py
```

## pgvector

pgvector is a PostgreSQL extension, not a Python package in this project. The old migration creates it inside the configured PostgreSQL database:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

The application no longer uses pgvector by default because `USE_PGVECTOR=false`. Do not delete the extension or old migration immediately; keeping it is harmless and makes rollback easier. After LanceDB has been used successfully for a while, a later cleanup can remove pgvector-specific code and migrations if needed.
