from functools import lru_cache
from typing import Protocol

from app.core.config import settings


class VectorStoreClient(Protocol):
    def upsert_chunks(self, records: list[dict]) -> None:
        ...

    def delete_document(self, document_id: str) -> None:
        ...

    def search(
        self,
        knowledge_base_id: str,
        query_vectors: list[list[float]],
        top_k: int,
        document_ids: list[str] | None = None,
    ) -> list[tuple[str, float]]:
        ...


class LanceDBVectorStore:
    def __init__(self, uri: str, table_name: str):
        self.uri = uri
        self.table_name = table_name

    def upsert_chunks(self, records: list[dict]) -> None:
        clean_records = [_clean_record(record) for record in records if record.get("vector")]
        if not clean_records:
            return

        table = self._table_for_write(clean_records)
        chunk_ids = [_sql_quote(record["chunk_id"]) for record in clean_records]
        table.delete(f"chunk_id IN ({','.join(chunk_ids)})")
        table.add(clean_records)

    def delete_document(self, document_id: str) -> None:
        table = self._open_existing_table()
        if table is None:
            return
        table.delete(f"document_id = {_sql_quote(document_id)}")

    def search(
        self,
        knowledge_base_id: str,
        query_vectors: list[list[float]],
        top_k: int,
        document_ids: list[str] | None = None,
    ) -> list[tuple[str, float]]:
        table = self._open_existing_table()
        if table is None or not query_vectors:
            return []

        where = f"knowledge_base_id = {_sql_quote(knowledge_base_id)}"
        if document_ids:
            quoted_ids = ",".join(_sql_quote(document_id) for document_id in document_ids)
            where += f" AND document_id IN ({quoted_ids})"

        combined: dict[str, float] = {}
        for query_vector in query_vectors:
            if not query_vector:
                continue
            matches = table.search(query_vector).where(where).limit(top_k).to_list()
            for match in matches:
                chunk_id = str(match.get("chunk_id", ""))
                if not chunk_id:
                    continue
                distance = float(match.get("_distance", 0.0) or 0.0)
                score = 1 / (1 + max(distance, 0.0))
                combined[chunk_id] = max(combined.get(chunk_id, 0.0), score)

        return sorted(combined.items(), key=lambda item: item[1], reverse=True)[:top_k]

    def _connect(self):
        try:
            import lancedb
        except ImportError as exc:
            raise RuntimeError("LanceDB is not installed. Run: pip install lancedb") from exc
        settings.lancedb_dir.mkdir(parents=True, exist_ok=True)
        return lancedb.connect(self.uri)

    def _open_existing_table(self):
        db = self._connect()
        if self.table_name not in db.table_names():
            return None
        return db.open_table(self.table_name)

    def _table_for_write(self, records: list[dict]):
        db = self._connect()
        if self.table_name in db.table_names():
            return db.open_table(self.table_name)
        return db.create_table(self.table_name, data=records)


@lru_cache
def get_vector_store() -> VectorStoreClient | None:
    backend = settings.vector_store_backend.strip().lower()
    if backend in {"", "none", "disabled"}:
        return None
    if backend != "lancedb":
        raise RuntimeError(f"Unsupported vector store backend: {settings.vector_store_backend}")
    return LanceDBVectorStore(str(settings.lancedb_dir), settings.lancedb_table_name)


def _clean_record(record: dict) -> dict:
    return {
        "chunk_id": str(record["chunk_id"]),
        "document_id": str(record["document_id"]),
        "knowledge_base_id": str(record["knowledge_base_id"]),
        "chunk_index": int(record["chunk_index"]),
        "text": str(record.get("text") or ""),
        "vector": [float(value) for value in record["vector"]],
    }


def _sql_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"
