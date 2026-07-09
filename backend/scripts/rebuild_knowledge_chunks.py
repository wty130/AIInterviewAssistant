import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.core.database import SessionLocal
from app.modules.ai.client import embed_texts
from app.modules.knowledge.models import DocumentChunk, KnowledgeDocument
from app.modules.knowledge.rag_pipeline import DocumentProcessor
from app.modules.knowledge.service import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    _build_chunk_metadata,
    _embed_search_texts,
    _write_pgvector_embeddings,
    _write_vector_store_embeddings,
    parse_knowledge_file,
)
from app.modules.knowledge.vector_store import get_vector_store


def main() -> None:
    vector_store = get_vector_store()
    db = SessionLocal()
    rebuilt_documents = 0
    rebuilt_chunks = 0

    try:
        documents = (
            db.query(KnowledgeDocument)
            .filter(KnowledgeDocument.status == "parsed")
            .order_by(KnowledgeDocument.created_at.asc())
            .all()
        )

        for document in documents:
            file_path = settings.project_root / document.file_path
            if not file_path.exists():
                print(f"Skipped missing file: {document.file_name}")
                continue

            extension = file_path.suffix.lower()
            text = parse_knowledge_file(file_path, extension)
            processor = DocumentProcessor(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
            chunks = processor.process(text, source=document.file_name)
            chunk_metadata = [_build_chunk_metadata(document.file_name, chunk, None) for chunk in chunks]
            chunk_embeddings = _embed_search_texts([metadata["searchText"] for metadata in chunk_metadata], embed_texts)

            db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).delete()
            if vector_store:
                vector_store.delete_document(document.id)

            chunk_records: list[DocumentChunk] = []
            for index, chunk in enumerate(chunks):
                chunk_record = DocumentChunk(
                    document_id=document.id,
                    chunk_index=index,
                    content=chunk["raw_text"],
                    embedding=chunk_embeddings[index] if index < len(chunk_embeddings) else None,
                    metadata_json=chunk_metadata[index],
                )
                chunk_records.append(chunk_record)
                db.add(chunk_record)

            db.flush()
            _write_pgvector_embeddings(db, chunk_records, chunk_embeddings)
            _write_vector_store_embeddings(vector_store, document.knowledge_base_id, document, chunk_records, chunk_embeddings)
            document.content_text = text
            document.updated_at = datetime.now(timezone.utc)
            rebuilt_documents += 1
            rebuilt_chunks += len(chunk_records)

        db.commit()
    finally:
        db.close()

    print(f"Rebuilt {rebuilt_documents} documents into {rebuilt_chunks} chunks.")


if __name__ == "__main__":
    main()
