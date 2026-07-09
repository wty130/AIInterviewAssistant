# Knowledge Embedding Status Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add observable embedding status and a single-document reindex action for knowledge documents.

**Architecture:** Extend the existing knowledge document model with embedding metadata, then keep upload and reindex on the same parsing, chunking, embedding, and status semantics. Keep execution synchronous for now so the local workflow stays simple and future task queues can reuse the same status fields.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, unittest, React, Vite, TypeScript, MUI, SCSS.

## Global Constraints

- Do not introduce Redis, Celery, or background workers in this phase.
- Keep `KnowledgeDocument.status` focused on parsing status.
- Use `embedding_status` only for vectorization state: `pending`, `running`, `succeeded`, `failed`.
- Keep frontend changes within the existing MUI + SCSS style.
- Do not commit `.env`, storage, logs, build output, or dependency folders.

---

### Task 1: Backend Embedding Status And Reindex

**Files:**
- Modify: `backend/app/modules/knowledge/models.py`
- Modify: `backend/app/modules/knowledge/schemas.py`
- Modify: `backend/app/modules/knowledge/service.py`
- Modify: `backend/app/modules/knowledge/router.py`
- Create: `backend/alembic/versions/f3a9b7c2d104_add_knowledge_embedding_status.py`
- Test: `backend/tests/test_knowledge_service.py`

**Interfaces:**
- Produces: `reindex_knowledge_document(db, document_id, embed_texts=None, expand_chunk_queries=None, vector_store=None) -> KnowledgeDocumentOut`
- Produces: `KnowledgeDocumentOut.embedding_status: str`
- Produces: `KnowledgeDocumentOut.embedding_error: str | None`
- Produces: `KnowledgeDocumentOut.embedding_retry_count: int`
- Produces: `KnowledgeDocumentOut.embedding_dimension: int | None`
- Produces: `KnowledgeDocumentOut.last_embedded_at: datetime | None`

- [x] **Step 1: Write failing backend tests**

Add tests for successful embedding metadata, failed embedding metadata, and manual reindex.

- [x] **Step 2: Run backend tests to verify failure**

Run: `cd backend; python -m unittest tests.test_knowledge_service.KnowledgeServiceTest.test_upload_records_embedding_metadata tests.test_knowledge_service.KnowledgeServiceTest.test_upload_records_embedding_failure tests.test_knowledge_service.KnowledgeServiceTest.test_reindex_knowledge_document_rebuilds_chunks_and_vectors`

Expected: fail because `KnowledgeDocumentOut` has no embedding fields and `reindex_knowledge_document` is missing.

- [x] **Step 3: Add model, schema, migration, and reindex implementation**

Add the columns and keep upload/reindex aligned through common status helpers. The implementation should set `embedding_status=running`, rebuild chunks, write embeddings, update success metadata, and set failure metadata when embedding cannot produce vectors.

- [x] **Step 4: Run targeted backend tests**

Run: `cd backend; python -m unittest tests.test_knowledge_service.KnowledgeServiceTest.test_upload_records_embedding_metadata tests.test_knowledge_service.KnowledgeServiceTest.test_upload_records_embedding_failure tests.test_knowledge_service.KnowledgeServiceTest.test_reindex_knowledge_document_rebuilds_chunks_and_vectors`

Expected: all three pass.

- [x] **Step 5: Run backend suite**

Run: `cd backend; python -m unittest discover -s tests`

Expected: all tests pass.

### Task 2: Frontend Reindex UI

**Files:**
- Modify: `frontend/src/types/knowledge.ts`
- Modify: `frontend/src/api/knowledge.ts`
- Modify: `frontend/src/pages/KnowledgePage.tsx`
- Modify: `frontend/src/styles/knowledge.scss`

**Interfaces:**
- Consumes: `POST /api/knowledge-documents/{document_id}/reindex`
- Consumes: `KnowledgeDocument.embedding_status`
- Produces: `reindexKnowledgeDocument(documentId: string): Promise<KnowledgeDocument>`

- [x] **Step 1: Add frontend API and types**

Extend `KnowledgeDocument` with embedding fields and add `reindexKnowledgeDocument`.

- [x] **Step 2: Add reindex action to the table**

Show parsing and embedding state in the status column, add a sync/retry icon button, disable it for the active reindex row, and replace the row with the response.

- [x] **Step 3: Update SCSS for stable table layout**

Widen the status and action columns enough to avoid button/text overlap and add compact status chips.

- [x] **Step 4: Run frontend validation**

Run: `cd frontend; pnpm.cmd run typecheck`

Expected: pass.

Run: `cd frontend; pnpm.cmd run build`

Expected: pass, allowing the existing Vite large chunk warning if it appears.

### Task 3: Final Validation And Commit

**Files:**
- Review: all changed files

**Interfaces:**
- Consumes: results from Task 1 and Task 2

- [x] **Step 1: Run final Git status**

Run: `git status -sb`

Expected: changed backend, frontend, migration, and plan files only.

- [ ] **Step 2: Commit implementation**

Run: `git add backend frontend docs/superpowers/plans/2026-07-09-knowledge-embedding-status.md`

Run: `git commit -m "feat: add knowledge embedding reindex status"`

Expected: one implementation commit.
