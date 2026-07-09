# Knowledge Embedding Status Design

## Goal

Make the knowledge-base vectorization path observable and recoverable while keeping the project simple enough for local use and later deployment.

## Chosen Approach

Use a synchronous MVP: uploads and manual reindexing run in the existing request flow, but the document row records vectorization state. This avoids introducing Redis, Celery, or a task worker before the product needs them, while keeping the data model compatible with a future background job.

Rejected alternatives:

- Add a full task queue now. This would improve long-running reliability, but it adds deployment complexity before the local workflow is stable.
- Only add a frontend retry button without backend state. This would be faster, but failures would remain hard to diagnose.

## Data Model

Extend `knowledge_documents` with:

- `embedding_status`: `pending`, `running`, `succeeded`, or `failed`.
- `embedding_error`: latest vectorization error message, nullable.
- `embedding_retry_count`: number of manual reindex attempts.
- `embedding_dimension`: vector dimension written for this document, nullable.
- `last_embedded_at`: timestamp of the latest successful vectorization, nullable.

Existing `status` keeps tracking document parsing status. The new fields only describe embedding/vector-store work.

## Backend Behavior

Upload flow:

- Create the document with `status=parsing` and `embedding_status=pending`.
- Parse and chunk the file.
- Mark `embedding_status=running` before calling the embedding provider.
- On successful embedding/vector-store write, save chunks and mark `status=parsed`, `embedding_status=succeeded`, `embedding_dimension`, and `last_embedded_at`.
- If parsing fails, mark `status=failed`, `embedding_status=failed`, and `embedding_error`, then return the existing `400` parse failure response.
- If parsing succeeds but embedding fails, keep `status=parsed`, mark `embedding_status=failed`, and save `embedding_error`; the document can still participate in keyword fallback search.

Manual reindex flow:

- Add `POST /api/knowledge-documents/{document_id}/reindex`.
- Re-read the stored file, rebuild chunks, regenerate embeddings, update JSON embeddings, pgvector when enabled, and LanceDB when enabled.
- Increment `embedding_retry_count` for manual reindex attempts.
- Return the same `KnowledgeDocumentOut` shape as upload/list.

The upload and reindex flows should share the same parsing, chunking, embedding, and status semantics.

## Frontend Behavior

Knowledge management table:

- Show parsing status and embedding status separately in the status column.
- Show a retry/reindex icon button for documents that have a stored file.
- Disable the button while a document is being reindexed.
- Replace the row with the returned document after reindexing.
- Surface backend errors through the existing page-level alert.

## Testing

Backend tests:

- Upload records successful embedding status, dimension, and timestamp when embeddings are generated.
- Upload records failed embedding status and error when embedding generation fails.
- Reindex rebuilds chunks, rewrites vector-store rows, increments retry count, and returns the updated document.

Frontend validation:

- `pnpm.cmd run typecheck`
- `pnpm.cmd run build`

Project validation:

- `python -m unittest discover -s tests`
