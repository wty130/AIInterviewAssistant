"""重建所有文档的 chunks，使用新的 DocumentProcessor（递归切分+上下文前置）"""
import sys
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import settings
from app.core.database import SessionLocal
from app.modules.knowledge.models import DocumentChunk, KnowledgeDocument
from app.modules.knowledge.rag_pipeline import DocumentProcessor
from app.modules.knowledge.service import (
    CHUNK_SIZE, CHUNK_OVERLAP,
    _build_chunk_metadata, _embed_search_texts,
    _write_pgvector_embeddings, _write_vector_store_embeddings,
    parse_knowledge_file,
)

try:
    from app.modules.ai.client import embed_texts
    print("Embedding client OK")
except Exception as e:
    embed_texts = None
    print(f"No embedding: {e}")

try:
    from app.modules.knowledge.vector_store import get_vector_store
    vector_store = get_vector_store()
except Exception:
    vector_store = None

def reindex(db, doc):
    file_path = settings.project_root / doc.file_path
    if not file_path.exists():
        print(f"  SKIP (file missing): {doc.file_path}")
        return 0

    ext = Path(doc.file_name).suffix.lower()
    text = parse_knowledge_file(file_path, ext)

    processor = DocumentProcessor(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    recs = processor.process(text, source=doc.file_name)
    if not recs:
        print("  EMPTY")
        return 0

    ctx_hits = sum(1 for r in recs if r["metadata"].get("parent_context"))
    print(f"  {len(recs)} chunks, {ctx_hits} with context")

    db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()

    meta_list = [_build_chunk_metadata(doc.file_name, r, None) for r in recs]
    embeddings = _embed_search_texts([m["searchText"] for m in meta_list], embed_texts)

    new_chunks = []
    for i, r in enumerate(recs):
        c = DocumentChunk(
            id=str(uuid4()),
            document_id=doc.id,
            chunk_index=i,
            content=r["raw_text"],
            embedding=embeddings[i] if i < len(embeddings) else None,
            metadata_json=meta_list[i],
        )
        new_chunks.append(c)
        db.add(c)

    db.flush()
    _write_pgvector_embeddings(db, new_chunks, embeddings)
    _write_vector_store_embeddings(vector_store, doc.knowledge_base_id, doc, new_chunks, embeddings)
    doc.updated_at = datetime.now(timezone.utc)
    db.commit()
    return len(recs)

db = SessionLocal()
docs = db.query(KnowledgeDocument).filter(KnowledgeDocument.status == "parsed").all()
print(f"\n共 {len(docs)} 个文档\n{'='*50}")
for doc in docs:
    old = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).count()
    print(f"\n[{doc.file_name}] kb={doc.knowledge_base_id[:8]} old={old}")
    n = reindex(db, doc)
    print(f"  done: {n} new chunks")

db.close()
print("\n全部完成")
