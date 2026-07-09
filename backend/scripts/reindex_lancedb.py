import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal
from app.modules.ai.client import embed_texts
from app.modules.knowledge.models import DocumentChunk, KnowledgeDocument
from app.modules.knowledge.service import _chunk_search_text
from app.modules.knowledge.vector_store import get_vector_store

BATCH_SIZE = 32


def main() -> None:
    vector_store = get_vector_store()
    if vector_store is None:
        raise RuntimeError("Vector store is disabled. Set VECTOR_STORE_BACKEND=lancedb first.")

    db = SessionLocal()
    try:
        rows = (
            db.query(DocumentChunk, KnowledgeDocument)
            .join(KnowledgeDocument, DocumentChunk.document_id == KnowledgeDocument.id)
            .filter(KnowledgeDocument.status == "parsed")
            .order_by(KnowledgeDocument.created_at.asc(), DocumentChunk.chunk_index.asc())
            .all()
        )

        indexed = 0
        for start in range(0, len(rows), BATCH_SIZE):
            batch = rows[start : start + BATCH_SIZE]
            texts = [_chunk_search_text(chunk) for chunk, _document in batch]
            vectors = embed_texts(texts)
            records = []
            for (chunk, document), vector in zip(batch, vectors):
                records.append(
                    {
                        "chunk_id": chunk.id,
                        "document_id": document.id,
                        "knowledge_base_id": document.knowledge_base_id,
                        "chunk_index": chunk.chunk_index,
                        "text": chunk.content,
                        "vector": vector,
                    }
                )
            vector_store.upsert_chunks(records)
            indexed += len(records)

        print(f"Reindexed {indexed} chunks into LanceDB.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
