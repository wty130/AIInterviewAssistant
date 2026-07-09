"""
重新索引脚本：对数据库中所有已解析的文档，
用新的 DocumentProcessor（递归切分 + 上下文前置）重新生成 chunks。

用法：
    python scripts/reindex_documents.py
    python scripts/reindex_documents.py --dry-run   # 只预览，不写库
"""

import argparse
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
    CHUNK_SIZE,
    CHUNK_OVERLAP,
    _build_chunk_metadata,
    _embed_search_texts,
    _write_pgvector_embeddings,
    _write_vector_store_embeddings,
    parse_knowledge_file,
)

# ── 可选：接入 Embedding 和向量存储 ──────────────────────────────
# 若不需要重建向量索引，设为 None 即可（仅重建 chunk 文本和 metadata）
try:
    from app.modules.ai.client import get_embed_fn
    embed_texts = get_embed_fn()
    print("✅ Embedding 客户端加载成功，将同步重建向量索引")
except Exception as e:
    embed_texts = None
    print(f"⚠️  Embedding 不可用({e})，跳过向量索引重建（仅重建文本 chunks）")

try:
    from app.modules.knowledge.vector_store import get_vector_store
    vector_store = get_vector_store()
    if vector_store:
        print("✅ 向量存储（LanceDB）加载成功")
    else:
        print("⚠️  向量存储未配置，跳过 LanceDB 重建")
except Exception as e:
    vector_store = None
    print(f"⚠️  向量存储不可用({e})")


def reindex_document(db, doc: KnowledgeDocument, dry_run: bool = False) -> int:
    """
    对单个文档重新切分并更新数据库。
    返回新生成的 chunk 数量。
    """
    file_path = settings.project_root / doc.file_path
    if not file_path.exists():
        print(f"  ⚠️  文件不存在，跳过：{doc.file_path}")
        return 0

    extension = Path(doc.file_name).suffix.lower()

    # 1. 重新解析文本
    try:
        text = parse_knowledge_file(file_path, extension)
    except Exception as e:
        print(f"  ❌ 解析失败：{e}")
        return 0

    # 2. 用新的 DocumentProcessor 切分
    processor = DocumentProcessor(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunk_records_raw = processor.process(text, source=doc.file_name)

    if not chunk_records_raw:
        print(f"  ⚠️  切分结果为空")
        return 0

    # 统计上下文命中率
    ctx_hits = sum(1 for r in chunk_records_raw if r["metadata"].get("parent_context"))
    print(f"  ✂️  新切分：{len(chunk_records_raw)} 个 chunks，{ctx_hits} 个含标题上下文")

    # 展示前 2 个 chunk 预览
    for i, rec in enumerate(chunk_records_raw[:2]):
        ctx = rec["metadata"].get("parent_context", "")
        print(f"    chunk[{i}] context={repr(ctx)} | {repr(rec['raw_text'][:60])}")

    if dry_run:
        print("  [dry-run] 跳过写库")
        return len(chunk_records_raw)

    # 3. 写库
    # 删除旧 chunks
    db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()

    # 生成 metadata 和 embedding
    chunk_metadata = [
        _build_chunk_metadata(doc.file_name, rec, None)
        for rec in chunk_records_raw
    ]
    search_texts = [m["searchText"] for m in chunk_metadata]
    chunk_embeddings = _embed_search_texts(search_texts, embed_texts)

    # 写入新 chunks
    new_records: list[DocumentChunk] = []
    for index, rec in enumerate(chunk_records_raw):
        chunk_record = DocumentChunk(
            id=str(uuid4()),
            document_id=doc.id,
            chunk_index=index,
            content=rec["raw_text"],   # 存原始文本，不含前缀
            embedding=chunk_embeddings[index] if index < len(chunk_embeddings) else None,
            metadata_json=chunk_metadata[index],
        )
        new_records.append(chunk_record)
        db.add(chunk_record)

    db.flush()
    _write_pgvector_embeddings(db, new_records, chunk_embeddings)
    _write_vector_store_embeddings(vector_store, doc.knowledge_base_id, doc, new_records, chunk_embeddings)

    # 更新文档时间戳
    doc.updated_at = datetime.now(timezone.utc)
    db.commit()

    return len(chunk_records_raw)


def main():
    parser = argparse.ArgumentParser(description="重新索引所有知识库文档")
    parser.add_argument("--dry-run", action="store_true", help="只预览，不写库")
    parser.add_argument("--doc-id", type=str, default=None, help="只重建指定文档ID")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        query = db.query(KnowledgeDocument).filter(KnowledgeDocument.status == "parsed")
        if args.doc_id:
            query = query.filter(KnowledgeDocument.id == args.doc_id)
        docs = query.all()

        print(f"\n{'='*60}")
        print(f"📚 共找到 {len(docs)} 个已解析文档需要重建")
        if args.dry_run:
            print("🔍 [dry-run 模式] 不会写入数据库")
        print(f"{'='*60}\n")

        total_old = 0
        total_new = 0
        for doc in docs:
            old_count = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).count()
            total_old += old_count
            print(f"📄 [{docs.index(doc)+1}/{len(docs)}] {doc.file_name} (旧 chunks: {old_count})")
            new_count = reindex_document(db, doc, dry_run=args.dry_run)
            total_new += new_count
            print()

        print(f"{'='*60}")
        print(f"✅ 重建完成！旧 chunks: {total_old}  新 chunks: {total_new}")
        print(f"{'='*60}\n")

    finally:
        db.close()


if __name__ == "__main__":
    main()
