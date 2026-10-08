import asyncio
import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base
from app.modules.knowledge.models import DocumentChunk, RagConversation
from app.modules.knowledge.schemas import KnowledgeBaseOut, KnowledgeBaseUpdate, RagChatCreate
from app.modules.knowledge.service import (
    chat_with_knowledge_base,
    delete_knowledge_base,
    get_knowledge_base_download,
    list_knowledge_base_categories,
    list_knowledge_base_chunks,
    list_knowledge_bases,
    list_rag_conversation_messages,
    list_unfinished_knowledge_base_ids,
    process_knowledge_base,
    reindex_knowledge_base,
    split_document_text,
    stream_chat_with_knowledge_base,
    update_knowledge_base,
    upload_knowledge_base,
)


class FakeUploadFile:
    def __init__(self, filename: str, content: bytes):
        self.filename = filename
        self._content = content

    async def read(self) -> bytes:
        return self._content


def upload_document(
    db,
    file: FakeUploadFile,
    name: str | None = None,
    category: str | None = None,
    **processing_kwargs,
) -> KnowledgeBaseOut:
    """Upload, then run the background processing step inline."""
    uploaded = asyncio.run(upload_knowledge_base(db, file, name=name, category=category)).knowledge_base
    return process_knowledge_base(db, uploaded.id, **processing_kwargs)


class FakeVectorStore:
    def __init__(self):
        self.records: dict[str, dict] = {}
        self.search_calls: list[dict] = []

    def upsert_chunks(self, records: list[dict]) -> None:
        for record in records:
            self.records[record["chunk_id"]] = record

    def delete_document(self, document_id: str) -> None:
        self.records = {
            chunk_id: record
            for chunk_id, record in self.records.items()
            if record["document_id"] != document_id
        }

    def search(
        self,
        query_vectors: list[list[float]],
        top_k: int,
        document_ids: list[str],
    ) -> list[tuple[str, float]]:
        self.search_calls.append(
            {
                "query_vectors": query_vectors,
                "top_k": top_k,
                "document_ids": document_ids,
            }
        )
        allowed_documents = set(document_ids)
        scored: list[tuple[str, float]] = []
        for chunk_id, record in self.records.items():
            if record["document_id"] not in allowed_documents:
                continue
            vector = record["vector"]
            score = max(
                sum(left * right for left, right in zip(query_vector, vector))
                for query_vector in query_vectors
            )
            scored.append((chunk_id, score))
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]


class KnowledgeServiceTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        Base.metadata.create_all(bind=engine)
        self.db = TestingSessionLocal()
        self.saved_paths: list[str] = []

    def tearDown(self):
        for relative_path in self.saved_paths:
            path = settings.project_root / relative_path
            if path.exists() and path.is_file():
                path.unlink()
        self.db.close()

    def test_upload_creates_knowledge_base_with_name_and_category(self):
        knowledge_base = upload_document(
            self.db,
            FakeUploadFile("python-notes.txt", "GIL 是 CPython 的全局解释器锁。".encode("utf-8")),
            name="  Python 面试资料  ",
            category=" 后端 ",
        )
        self.saved_paths.append(knowledge_base.file_path)

        bases = list_knowledge_bases(self.db)

        self.assertEqual(len(bases), 1)
        self.assertEqual(bases[0].id, knowledge_base.id)
        self.assertEqual(bases[0].name, "Python 面试资料")
        self.assertEqual(bases[0].category, "后端")
        self.assertEqual(bases[0].file_name, "python-notes.txt")
        self.assertEqual(bases[0].question_count, 0)
        self.assertGreaterEqual(bases[0].chunk_count, 1)

    def test_upload_returns_before_processing_and_processing_builds_chunks(self):
        result = asyncio.run(
            upload_knowledge_base(self.db, FakeUploadFile("queued.txt", "Redis 是内存数据库。".encode("utf-8")))
        )
        knowledge_base = result.knowledge_base
        self.saved_paths.append(knowledge_base.file_path)

        self.assertEqual(knowledge_base.status, "parsing")
        self.assertEqual(knowledge_base.embedding_status, "pending")
        self.assertEqual(knowledge_base.chunk_count, 0)
        self.assertEqual(list_unfinished_knowledge_base_ids(self.db), [knowledge_base.id])

        processed = process_knowledge_base(self.db, knowledge_base.id)

        self.assertEqual(processed.status, "parsed")
        self.assertGreaterEqual(processed.chunk_count, 1)
        self.assertEqual(list_unfinished_knowledge_base_ids(self.db), [])

    def test_processing_records_parse_failure_instead_of_raising(self):
        knowledge_base = upload_document(self.db, FakeUploadFile("broken.docx", b"not a real docx file"))
        self.saved_paths.append(knowledge_base.file_path)

        self.assertEqual(knowledge_base.status, "failed")
        self.assertEqual(knowledge_base.embedding_status, "failed")
        self.assertTrue(knowledge_base.embedding_error)
        self.assertEqual(knowledge_base.chunk_count, 0)
        self.assertEqual(list_unfinished_knowledge_base_ids(self.db), [])

    def test_processing_skips_knowledge_base_deleted_before_job_runs(self):
        result = asyncio.run(upload_knowledge_base(self.db, FakeUploadFile("gone.txt", "很快被删除。".encode("utf-8"))))
        delete_knowledge_base(self.db, result.knowledge_base.id)

        self.assertIsNone(process_knowledge_base(self.db, result.knowledge_base.id))

    def test_reindex_rejects_knowledge_base_that_is_still_processing(self):
        result = asyncio.run(upload_knowledge_base(self.db, FakeUploadFile("busy.txt", "处理中。".encode("utf-8"))))
        self.saved_paths.append(result.knowledge_base.file_path)

        with self.assertRaises(HTTPException) as context:
            reindex_knowledge_base(self.db, result.knowledge_base.id)

        self.assertEqual(context.exception.status_code, 409)

    def test_upload_defaults_name_to_file_stem_and_leaves_category_empty(self):
        knowledge_base = upload_document(
            self.db,
            FakeUploadFile("redis-guide.md", "# Redis\n\nRedis 是内存数据库。".encode("utf-8")),
            name="   ",
            category="",
        )
        self.saved_paths.append(knowledge_base.file_path)

        self.assertEqual(knowledge_base.name, "redis-guide")
        self.assertIsNone(knowledge_base.category)

    def test_upload_same_content_returns_existing_knowledge_base_as_duplicate(self):
        content = "相同内容只入库一次。".encode("utf-8")
        first = asyncio.run(upload_knowledge_base(self.db, FakeUploadFile("first.txt", content)))
        self.saved_paths.append(first.knowledge_base.file_path)

        second = asyncio.run(
            upload_knowledge_base(self.db, FakeUploadFile("renamed.txt", content), category="其他分类")
        )

        self.assertFalse(first.duplicate)
        self.assertTrue(second.duplicate)
        self.assertEqual(second.knowledge_base.id, first.knowledge_base.id)
        self.assertEqual(second.knowledge_base.file_name, "first.txt")
        self.assertEqual(len(list_knowledge_bases(self.db)), 1)

    def test_update_knowledge_base_renames_and_changes_category(self):
        knowledge_base = upload_document(
            self.db,
            FakeUploadFile("mq.txt", "消息队列用于削峰填谷。".encode("utf-8")),
            category="中间件",
        )
        self.saved_paths.append(knowledge_base.file_path)

        renamed = update_knowledge_base(self.db, knowledge_base.id, KnowledgeBaseUpdate(name=" 消息队列笔记 "))
        self.assertEqual(renamed.name, "消息队列笔记")
        self.assertEqual(renamed.category, "中间件")

        moved = update_knowledge_base(self.db, knowledge_base.id, KnowledgeBaseUpdate(category="架构"))
        self.assertEqual(moved.name, "消息队列笔记")
        self.assertEqual(moved.category, "架构")

        cleared = update_knowledge_base(self.db, knowledge_base.id, KnowledgeBaseUpdate(category=""))
        self.assertIsNone(cleared.category)

        with self.assertRaises(HTTPException) as context:
            update_knowledge_base(self.db, knowledge_base.id, KnowledgeBaseUpdate(name="   "))
        self.assertEqual(context.exception.status_code, 400)

        with self.assertRaises(HTTPException) as context:
            update_knowledge_base(self.db, "missing", KnowledgeBaseUpdate(name="x"))
        self.assertEqual(context.exception.status_code, 404)

    def test_list_categories_returns_distinct_sorted_non_empty_values(self):
        for file_name, content, category in [
            ("a.txt", "Redis 缓存。", "数据库"),
            ("b.txt", "MySQL 索引。", "数据库"),
            ("c.txt", "Kafka 分区。", "中间件"),
            ("d.txt", "没有分类。", None),
        ]:
            knowledge_base = upload_document(
                self.db,
                FakeUploadFile(file_name, content.encode("utf-8")),
                category=category,
            )
            self.saved_paths.append(knowledge_base.file_path)

        self.assertEqual(list_knowledge_base_categories(self.db), sorted(["数据库", "中间件"]))

    def test_upload_txt_document_parses_and_chunks_content(self):
        content = (
            "KV Cache 可以减少重复前缀计算，降低大模型推理延迟。\n\n"
            "RAG 检索需要保留来源片段，回答时必须引用命中的文档内容。"
        ).encode("utf-8")

        document = upload_document(
            self.db,
            FakeUploadFile("rag-note.txt", content),
        )
        self.saved_paths.append(document.file_path)

        documents = list_knowledge_bases(self.db)
        chunks = list_knowledge_base_chunks(self.db, document.id)

        self.assertEqual(document.status, "parsed")
        self.assertEqual(len(documents), 1)
        self.assertGreaterEqual(document.chunk_count, 1)
        self.assertGreaterEqual(len(chunks), 1)
        self.assertIn("KV Cache", chunks[0].content)

    def test_upload_records_embedding_metadata(self):

        def fake_embed_texts(texts: list[str]) -> list[list[float]]:
            return [[0.1, 0.2, 0.3] for _ in texts]

        document = upload_document(
            self.db,
            FakeUploadFile("embedding-note.txt", "向量化成功状态测试。".encode("utf-8")),
            embed_texts=fake_embed_texts,
        )
        self.saved_paths.append(document.file_path)

        self.assertEqual(getattr(document, "embedding_status", None), "succeeded")
        self.assertIsNone(getattr(document, "embedding_error", "unexpected"))
        self.assertEqual(getattr(document, "embedding_retry_count", None), 0)
        self.assertEqual(getattr(document, "embedding_dimension", None), 3)
        self.assertIsNotNone(getattr(document, "last_embedded_at", None))

    def test_upload_records_embedding_failure(self):

        def failing_embed_texts(_texts: list[str]) -> list[list[float]]:
            raise RuntimeError("embedding provider unavailable")

        document = upload_document(
            self.db,
            FakeUploadFile("embedding-fail.txt", "向量化失败状态测试。".encode("utf-8")),
            embed_texts=failing_embed_texts,
        )
        self.saved_paths.append(document.file_path)

        documents = list_knowledge_bases(self.db)
        self.assertEqual(len(documents), 1)
        self.assertEqual(getattr(documents[0], "status", None), "parsed")
        self.assertEqual(getattr(documents[0], "embedding_status", None), "failed")
        self.assertIn("embedding provider unavailable", getattr(documents[0], "embedding_error", "") or "")

    def test_reindex_knowledge_base_rebuilds_chunks_and_vectors(self):
        vector_store = FakeVectorStore()

        def first_embed_texts(texts: list[str]) -> list[list[float]]:
            return [[1.0, 0.0] for _ in texts]

        document = upload_document(
            self.db,
            FakeUploadFile("reindex-note.txt", "旧内容。".encode("utf-8")),
            embed_texts=first_embed_texts,
            vector_store=vector_store,
        )
        self.saved_paths.append(document.file_path)
        stored_path = settings.project_root / document.file_path
        stored_path.write_text("新内容用于重新向量化。", encoding="utf-8")

        def second_embed_texts(texts: list[str]) -> list[list[float]]:
            return [[0.0, 1.0, 0.5] for _ in texts]

        queued = reindex_knowledge_base(self.db, document.id)
        self.assertEqual(queued.status, "parsing")
        self.assertEqual(queued.embedding_status, "pending")
        self.assertEqual(list_unfinished_knowledge_base_ids(self.db), [document.id])

        updated = process_knowledge_base(
            self.db,
            document.id,
            embed_texts=second_embed_texts,
            vector_store=vector_store,
        )
        chunks = list_knowledge_base_chunks(self.db, document.id)

        self.assertEqual(list_unfinished_knowledge_base_ids(self.db), [])
        self.assertEqual(updated.status, "parsed")
        self.assertEqual(getattr(updated, "embedding_status", None), "succeeded")
        self.assertEqual(getattr(updated, "embedding_retry_count", None), 1)
        self.assertEqual(getattr(updated, "embedding_dimension", None), 3)
        self.assertIn("新内容", chunks[0].content)
        self.assertTrue(all(record["vector"] == [0.0, 1.0, 0.5] for record in vector_store.records.values()))

    def test_upload_markdown_document_parses_headings_and_content(self):
        content = (
            "# MySQL 索引底层数据结构\n\n"
            "## B+Tree 是 MySQL 索引的核心数据结构\n\n"
            "- B+Tree 的叶子节点通过链表连接，适合范围查询。\n"
            "- InnoDB 聚簇索引的叶子节点保存完整行数据。\n"
        ).encode("utf-8")

        document = upload_document(
            self.db,
            FakeUploadFile("mysql-index.md", content),
        )
        self.saved_paths.append(document.file_path)

        chunks = list_knowledge_base_chunks(self.db, document.id)

        self.assertEqual(document.status, "parsed")
        self.assertGreaterEqual(len(chunks), 1)
        self.assertIn("MySQL 索引底层数据结构", chunks[0].content)
        self.assertIn("B+Tree", chunks[0].content)

    def test_markdown_question_sections_are_split_by_question_heading(self):
        text = (
            "21. GIL 是什么？为什么 Python 多线程慢？\n\n"
            "GIL 是 CPython 的全局解释器锁。\n\n"
            "GIL 的释放时机：I/O 操作、C 扩展、定期切换。\n\n"
            "1. 执行 I/O 操作时会释放。\n\n"
            "2. C 扩展可以主动释放。\n\n"
            "突破 GIL 的方式：multiprocessing、C 扩展、Python 3.13 free-threaded。\n\n"
            "22. 闭包是什么？\n\n"
            "闭包是内部函数引用外部作用域变量。\n\n"
            "应用场景：装饰器、回调函数、状态封装。"
        )

        chunks = split_document_text(text, prefer_markdown_sections=True)

        self.assertEqual(len(chunks), 2)
        self.assertIn("GIL 的释放时机", chunks[0])
        self.assertIn("执行 I/O 操作", chunks[0])
        self.assertIn("突破 GIL 的方式", chunks[0])
        self.assertNotIn("闭包是什么", chunks[0])
        self.assertIn("闭包是什么", chunks[1])

    def test_upload_markdown_splits_unnumbered_question_headings(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "qa.md",
                (
                    "## N-gram 的缺陷是什么？\n\n"
                    "N-gram 无法很好处理长距离依赖。\n\n"
                    "## 什么是词向量？\n\n"
                    "词向量会把词映射到连续向量空间。\n\n"
                    "## 神经网络的基本结构是什么？每一层的作用？\n\n"
                    "输入层接收特征，隐藏层提取模式，输出层给出预测。"
                ).encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)

        chunks = list_knowledge_base_chunks(self.db, document.id)
        neural_chunks = [chunk.content for chunk in chunks if "神经网络的基本结构" in chunk.content]

        self.assertEqual(len(chunks), 3)
        self.assertEqual(len(neural_chunks), 1)
        self.assertIn("输入层接收特征", neural_chunks[0])
        self.assertNotIn("N-gram", neural_chunks[0])
        self.assertNotIn("词向量", neural_chunks[0])

    def test_upload_markdown_builds_qa_chunks_for_common_question_formats(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "qa-patterns.md",
                (
                    "# AI 应用开发\n\n"
                    "## Q：什么是词向量？\n"
                    "A：词向量是将词表示为连续向量的方式。\n\n"
                    "### 问：神经网络的基本结构是什么？每一层的作用？\n"
                    "答：输入层接收特征，隐藏层提取模式，输出层给出预测。\n\n"
                    "问题：什么是位置编码？\n"
                    "答案：位置编码用于给 Transformer 提供序列位置信息。\n\n"
                    "1. 什么是 FFN？\n"
                    "FFN 是逐位置前馈网络。\n\n"
                    "第 12 题：RAG 的作用是什么？\n"
                    "RAG 用检索到的资料约束回答。"
                ).encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)

        chunks = list_knowledge_base_chunks(self.db, document.id)
        qa_chunks = [
            chunk
            for chunk in chunks
            if isinstance(chunk.metadata_json, dict) and chunk.metadata_json.get("chunkType") == "qa"
        ]
        neural_chunk = next(chunk for chunk in qa_chunks if "神经网络的基本结构" in chunk.content)
        neural_metadata = neural_chunk.metadata_json

        self.assertEqual(len(qa_chunks), 5)
        self.assertIn("输入层接收特征", neural_chunk.content)
        self.assertNotIn("词向量", neural_chunk.content)
        self.assertNotIn("位置编码", neural_chunk.content)
        self.assertEqual(neural_metadata["question"], "神经网络的基本结构是什么？每一层的作用？")
        self.assertEqual(neural_metadata["chunkSchemaVersion"], "qa_v1")
        self.assertEqual(neural_metadata["splitter"], "qa_chunker_v1")
        self.assertEqual(neural_metadata["titlePath"], ["AI 应用开发"])
        self.assertIn("【问题】神经网络的基本结构是什么？每一层的作用？", neural_metadata["llmContext"])
        self.assertIn("问题：神经网络的基本结构是什么？每一层的作用？", neural_metadata["embeddingText"])

    def test_get_knowledge_base_download_returns_file_path_and_original_name(self):
        document = upload_document(
            self.db,
            FakeUploadFile("download-note.md", "# 下载测试\n\nRedis 可以作为缓存。".encode("utf-8")),
        )
        self.saved_paths.append(document.file_path)

        download = get_knowledge_base_download(self.db, document.id)

        self.assertEqual(download.file_name, "download-note.md")
        self.assertTrue(download.file_path.exists())
        self.assertIn("Redis", download.file_path.read_text(encoding="utf-8"))

    def test_delete_knowledge_base_removes_database_rows_and_stored_file(self):
        document = upload_document(
            self.db,
            FakeUploadFile("delete-note.txt", "Redis 删除测试。".encode("utf-8")),
        )
        stored_path = settings.project_root / document.file_path
        self.assertTrue(stored_path.exists())
        self.assertGreaterEqual(len(list_knowledge_base_chunks(self.db, document.id)), 1)

        delete_knowledge_base(self.db, document.id)

        self.assertFalse(stored_path.exists())
        self.assertEqual(list_knowledge_bases(self.db), [])
        with self.assertRaises(HTTPException) as context:
            list_knowledge_base_chunks(self.db, document.id)
        self.assertEqual(context.exception.status_code, 404)

    def test_rag_chat_returns_answer_with_source_chunks(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "llm.txt",
                "KV Cache 会缓存历史 token 的 key/value，避免每轮重复计算。".encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="KV Cache 为什么能降低推理延迟？"),
        )

        self.assertTrue(result.has_evidence)
        self.assertIsNotNone(result.answer_json)
        self.assertGreaterEqual(len(result.answer_json.sections), 1)
        self.assertNotIn("KV Cache 为什么能降低推理延迟", result.answer_json.summary or "")
        self.assertIn("KV Cache", result.answer)
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0].document_id, document.id)
        self.assertIn("避免每轮重复计算", result.sources[0].snippet)
        self.assertNotIn("参考来源", result.answer)

    def test_rag_chat_builds_readable_answer_from_markdown_sections(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "mysql-index.md",
                (
                    "# MySQL 索引底层数据结构\n\n"
                    "B+Tree 是 MySQL 索引的核心数据结构。"
                    "文件中间节点只保存键值和子指针，叶子节点保存数据并通过链表相连，适合范围查询。\n\n"
                    "InnoDB 聚簇索引的叶子节点保存完整行数据，二级索引叶子节点保存主键值。"
                ).encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="MySQL 索引底层数据结构是什么？"),
        )

        self.assertTrue(result.has_evidence)
        self.assertIn("B+Tree", result.answer)
        self.assertIn("InnoDB", result.answer)
        self.assertNotIn("参考来源", result.answer)
        self.assertNotIn("...", result.sources[0].snippet)

    def test_rag_chat_answer_strips_markdown_noise_and_uses_simple_sources(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "python-vs-java.md",
                (
                    "### Python 的性能相比 JavaScript 如何？\n\n"
                    "- **结论**：Node.js 通常比 Python 更快，但 AI 和科学计算领域 Python 生态更强。\n"
                    "- **原因**：Node.js 有 V8 和 JIT，Python CPython 解释执行，性能更弱。\n"
                    "- **补充**：性能敏感逻辑可以用 C 扩展、NumPy 或异步 IO 优化。\n"
                ).encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="Python 的性能相比 JavaScript 如何？"),
        )

        self.assertTrue(result.has_evidence)
        self.assertIn("Node.js", result.answer)
        self.assertIn("Python 生态更强", result.answer)
        self.assertNotIn("参考来源", result.answer)
        self.assertNotIn("**", result.answer)
        self.assertNotIn("\\(", result.answer)
        self.assertNotIn("- -", result.answer)
        self.assertNotIn("片段", result.answer)

    def test_rag_chat_keeps_non_question_markdown_sections_when_document_has_question_headings(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "redis-cache.md",
                (
                    "# 第一章 Redis 是什么\n\n"
                    "Redis 是一个运行在内存中的键值数据库。\n\n"
                    "# 第七章 常见应用场景实战\n\n"
                    "## 7.1 缓存穿透\n\n"
                    "### 问题描述\n\n"
                    "缓存穿透指：业务要查的数据在数据库里也不存在，缓存里自然也没有。"
                    "于是每次请求都会穿透缓存，直接打到数据库。\n\n"
                    "### 解决方案\n\n"
                    "可以缓存空值、使用布隆过滤器、做参数校验。\n\n"
                    "## 7.3 缓存雪崩\n\n"
                    "### 解决方案\n\n"
                    "| 方案 | 作用 |\n"
                    "| --- | --- |\n"
                    "| 随机过期时间 | 避免同一批 key 同时过期 |\n"
                ).encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)

        chunks = list_knowledge_base_chunks(self.db, document.id)
        self.assertTrue(any("缓存穿透" in chunk.content for chunk in chunks))

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="缓存穿透是什么？"),
        )

        self.assertTrue(result.has_evidence)
        self.assertIn("业务要查的数据", result.answer)
        self.assertIn("缓存穿透", result.sources[0].snippet)

    def test_rag_chat_uses_ai_callable_to_synthesize_clean_answer(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "python-vs-js.md",
                (
                    "Python 的性能相比 JavaScript 如何？\n\n"
                    "结论：Node.js 在原生执行速度上通常比 CPython 更快。"
                    "Node.js 使用 V8 JIT 优化热点代码。"
                    "Python 在 AI 和科学计算生态上更强，NumPy、PyTorch 会把重计算交给底层实现。"
                ).encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)
        calls: list[tuple[str, str]] = []

        def fake_ai_chat(system_prompt: str, user_prompt: str) -> str:
            calls.append((system_prompt, user_prompt))
            return (
                "结论：Node.js 在原生执行速度上通常更快，Python 在 AI 和科学计算生态上更适合。\n\n"
                "维度一：Node.js 依靠 V8 JIT 优化热点代码，执行效率更接近原生代码。\n"
                "维度二：Python 借助 NumPy、PyTorch 等生态，把重计算交给底层实现。"
            )

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="Python 的性能相比 JavaScript 如何？"),
            ai_chat=fake_ai_chat,
        )

        self.assertTrue(result.has_evidence)
        self.assertEqual(len(calls), 1)
        self.assertIn("只基于知识库片段回答", calls[0][0])
        self.assertIn("Node.js 使用 V8 JIT", calls[0][1])
        self.assertIn("维度一：Node.js", result.answer)
        self.assertNotIn("参考来源", result.answer)
        self.assertNotIn("片段 1", result.answer)
        self.assertNotIn("**", result.answer)
        self.assertFalse(result.degraded)
        self.assertEqual(result.answer_source, "llm")
        self.assertIsNone(result.error_type)

    def test_rag_chat_marks_local_fallback_as_degraded_when_ai_fails(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "redis-cache.md",
                "缓存穿透通常可以通过缓存空值、布隆过滤器和参数校验来降低数据库压力。".encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)

        def failing_ai_chat(_system_prompt: str, _user_prompt: str) -> str:
            raise RuntimeError("DashScope unavailable")

        with self.assertLogs("app.modules.knowledge.service", level="ERROR") as logs:
            result = chat_with_knowledge_base(
                self.db,
                RagChatCreate(knowledge_base_ids=[document.id], question="缓存穿透如何缓解？"),
                ai_chat=failing_ai_chat,
            )

        self.assertTrue(result.has_evidence)
        self.assertTrue(result.degraded)
        self.assertEqual(result.answer_source, "local_fallback")
        self.assertEqual(result.error_type, "llm_unavailable")
        self.assertIn("缓存穿透", result.answer)
        self.assertIn("AI RAG answer generation failed", "\n".join(logs.output))

    def test_rag_chat_stream_yields_meta_tokens_and_done_result(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "python-vs-js.md",
                (
                    "Python 的性能相比 JavaScript 如何？\n\n"
                    "结论：Node.js 通常更快，但 Python 在 AI 生态更强。"
                ).encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)

        def fake_ai_stream(_system_prompt: str, _user_prompt: str):
            yield "结论：Node.js 通常更快。"
            yield "Python 在 AI 生态更强。"

        chunks = list(
            stream_chat_with_knowledge_base(
                self.db,
                RagChatCreate(knowledge_base_ids=[document.id], question="Python 的性能相比 JavaScript 如何？"),
                ai_chat_stream=fake_ai_stream,
            )
        )
        payload = "".join(chunks)

        self.assertIn("event: meta", payload)
        self.assertIn("event: token", payload)
        self.assertIn('"markdown_delta"', payload)
        self.assertIn("event: done", payload)
        self.assertIn("Node.js 通常更快", payload)
        self.assertIn('"has_evidence": true', payload)
        self.assertNotIn("参考来源", payload)

    def test_rag_chat_stream_splits_local_fallback_answer_into_multiple_tokens(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "redis-cache.md",
                (
                    "Redis 缓存场景中有三类经典问题：缓存穿透、缓存击穿和缓存雪崩。"
                    "缓存穿透通常可以通过缓存空值、布隆过滤器和参数校验来降低数据库压力。"
                    "热点 Key 失效时可以通过互斥锁、逻辑过期和过期时间随机抖动来缓解。"
                ).encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)

        def failing_ai_stream(_system_prompt: str, _user_prompt: str):
            raise RuntimeError("stream unavailable")
            yield ""

        with self.assertLogs("app.modules.knowledge.service", level="ERROR") as logs:
            chunks = list(
                stream_chat_with_knowledge_base(
                    self.db,
                    RagChatCreate(knowledge_base_ids=[document.id], question="缓存穿透是什么？"),
                    ai_chat_stream=failing_ai_stream,
                )
            )
        token_chunks = [chunk for chunk in chunks if chunk.startswith("event: token")]

        self.assertGreater(len(token_chunks), 1)
        self.assertIn("event: done", "".join(chunks))
        self.assertIn('"degraded": true', "".join(chunks))
        self.assertIn('"answer_source": "local_fallback"', "".join(chunks))
        self.assertIn('"error_type": "llm_unavailable"', "".join(chunks))
        self.assertIn("缓存穿透", "".join(token_chunks))
        self.assertIn("AI RAG stream generation failed", "\n".join(logs.output))

    def test_rag_chat_reports_no_evidence_when_search_misses(self):
        document = upload_document(
            self.db,
            FakeUploadFile("mysql.txt", "MySQL 索引可以减少扫描行数。".encode("utf-8")),
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="React 组件如何拆分？"),
        )

        self.assertFalse(result.has_evidence)
        self.assertIsNotNone(result.answer_json)
        self.assertEqual(result.answer_json.title, "知识库中没有找到相关依据")
        self.assertNotIn("React 组件如何拆分", result.answer_json.summary or "")
        self.assertGreaterEqual(len(result.answer_json.next_steps), 1)
        self.assertIn("知识库中没有找到相关依据", result.answer)
        self.assertIn("不会自动联网搜索", result.answer)
        self.assertIn("你可以这样处理", result.answer)
        self.assertIn("上传相关资料", result.answer)
        self.assertEqual(result.sources, [])

    def test_rag_chat_does_not_answer_short_ascii_query_from_one_broad_term(self):
        document = upload_document(
            self.db,
            FakeUploadFile(
                "redis-client.md",
                "Python 项目常用 redis-py 连接 Redis，但这里没有解释解释器锁。".encode("utf-8"),
            ),
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="python gil"),
        )

        self.assertFalse(result.has_evidence)
        self.assertEqual(result.sources, [])

    def test_rag_chat_only_searches_selected_knowledge_bases(self):
        mysql_document = upload_document(
            self.db,
            FakeUploadFile("mysql.txt", "MySQL 索引可以减少扫描行数。".encode("utf-8")),
        )
        react_document = upload_document(
            self.db,
            FakeUploadFile("react.txt", "React 组件拆分要围绕职责边界。".encode("utf-8")),
        )
        self.saved_paths.extend([mysql_document.file_path, react_document.file_path])

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[mysql_document.id], question="React 组件如何拆分？"),
        )

        self.assertFalse(result.has_evidence)
        self.assertEqual(result.sources, [])

    def test_rag_chat_searches_across_multiple_knowledge_bases(self):
        redis_document = upload_document(
            self.db,
            FakeUploadFile("redis.txt", "Redis 缓存穿透可以用布隆过滤器缓解。".encode("utf-8")),
            category="数据库",
        )
        ai_document = upload_document(
            self.db,
            FakeUploadFile("ai.txt", "神经网络的基本结构包括输入层、隐藏层和输出层。".encode("utf-8")),
            category="AI",
        )
        self.saved_paths.extend([redis_document.file_path, ai_document.file_path])

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(
                knowledge_base_ids=[redis_document.id, ai_document.id],
                question="神经网络的基本结构是什么？",
            ),
        )

        self.assertTrue(result.has_evidence)
        self.assertEqual(result.knowledge_base_ids, [redis_document.id, ai_document.id])
        self.assertEqual(result.sources[0].knowledge_base_id, ai_document.id)
        self.assertEqual(result.sources[0].knowledge_base_name, "ai")
        self.assertEqual(result.sources[0].document_name, "ai.txt")

    def test_rag_chat_rejects_unknown_knowledge_base_ids(self):
        document = upload_document(
            self.db,
            FakeUploadFile("redis.txt", "Redis 是内存数据库。".encode("utf-8")),
        )
        self.saved_paths.append(document.file_path)

        with self.assertRaises(HTTPException) as context:
            chat_with_knowledge_base(
                self.db,
                RagChatCreate(knowledge_base_ids=[document.id, "missing"], question="Redis 是什么？"),
            )

        self.assertEqual(context.exception.status_code, 404)
        self.assertIn("missing", str(context.exception.detail))

    def test_rag_chat_counts_questions_and_remembers_selection_per_conversation(self):
        redis_document = upload_document(
            self.db,
            FakeUploadFile("redis.txt", "Redis 缓存穿透可以用布隆过滤器缓解。".encode("utf-8")),
        )
        mysql_document = upload_document(
            self.db,
            FakeUploadFile("mysql.txt", "MySQL 索引可以减少扫描行数。".encode("utf-8")),
        )
        self.saved_paths.extend([redis_document.file_path, mysql_document.file_path])

        first = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[redis_document.id], question="缓存穿透怎么办？"),
        )
        chat_with_knowledge_base(
            self.db,
            RagChatCreate(
                conversation_id=first.conversation_id,
                knowledge_base_ids=[redis_document.id, mysql_document.id],
                question="MySQL 索引有什么用？",
            ),
        )

        counts = {base.id: base.question_count for base in list_knowledge_bases(self.db)}
        conversation = self.db.query(RagConversation).filter(RagConversation.id == first.conversation_id).one()

        self.assertEqual(counts[redis_document.id], 2)
        self.assertEqual(counts[mysql_document.id], 1)
        self.assertEqual(conversation.knowledge_base_ids, [redis_document.id, mysql_document.id])
        self.assertEqual(len(list_rag_conversation_messages(self.db, first.conversation_id)), 4)

    def test_rag_chat_uses_vector_search_when_keywords_do_not_overlap(self):

        def fake_embed_texts(texts: list[str]) -> list[list[float]]:
            vectors: list[list[float]] = []
            for text in texts:
                lowered = text.lower()
                if "cache penetration" in lowered or "unknown keys overload storage layer" in lowered:
                    vectors.append([1.0, 0.0])
                else:
                    vectors.append([0.0, 1.0])
            return vectors

        document = upload_document(
            self.db,
            FakeUploadFile(
                "redis-cache.md",
                "Cache penetration mitigation uses Bloom filters and null-value caching.".encode("utf-8"),
            ),
            embed_texts=fake_embed_texts,
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="unknown keys overload storage layer"),
            embed_texts=fake_embed_texts,
        )

        self.assertTrue(result.has_evidence)
        self.assertEqual(result.sources[0].document_id, document.id)
        self.assertIn("Bloom filters", result.sources[0].snippet)

    def test_rag_chat_uses_local_vector_store_when_keyword_and_json_vector_search_miss(self):
        vector_store = FakeVectorStore()

        def fake_embed_texts(texts: list[str]) -> list[list[float]]:
            vectors: list[list[float]] = []
            for text in texts:
                lowered = text.lower()
                if "cache penetration" in lowered or "unknown keys overload storage layer" in lowered:
                    vectors.append([1.0, 0.0])
                else:
                    vectors.append([0.0, 1.0])
            return vectors

        document = upload_document(
            self.db,
            FakeUploadFile(
                "redis-cache.md",
                "Cache penetration mitigation uses Bloom filters and null-value caching.".encode("utf-8"),
            ),
            embed_texts=fake_embed_texts,
            vector_store=vector_store,
        )
        self.saved_paths.append(document.file_path)
        self.assertGreaterEqual(len(vector_store.records), 1)

        self.db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).update({"embedding": None})
        self.db.commit()

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="unknown keys overload storage layer"),
            embed_texts=fake_embed_texts,
            vector_store=vector_store,
        )

        self.assertTrue(result.has_evidence)
        self.assertGreaterEqual(len(vector_store.search_calls), 1)
        self.assertEqual(result.sources[0].document_id, document.id)
        self.assertIn("Bloom filters", result.sources[0].snippet)

    def test_rag_chat_rejects_low_confidence_vector_only_matches(self):
        vector_store = FakeVectorStore()

        def fake_embed_texts(texts: list[str]) -> list[list[float]]:
            vectors: list[list[float]] = []
            for text in texts:
                lowered = text.lower()
                if "cache penetration" in lowered:
                    vectors.append([1.0, 0.0])
                elif "mars oxygen" in lowered:
                    vectors.append([0.2, 0.0])
                else:
                    vectors.append([0.0, 1.0])
            return vectors

        document = upload_document(
            self.db,
            FakeUploadFile(
                "redis-cache.md",
                "Cache penetration mitigation uses Bloom filters and null-value caching.".encode("utf-8"),
            ),
            embed_texts=fake_embed_texts,
            vector_store=vector_store,
        )
        self.saved_paths.append(document.file_path)
        self.db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).update({"embedding": None})
        self.db.commit()

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="mars oxygen recycling design"),
            embed_texts=fake_embed_texts,
            vector_store=vector_store,
        )

        self.assertFalse(result.has_evidence)
        self.assertEqual(result.sources, [])
        self.assertIn("不会自动联网搜索", result.answer)

    def test_rag_chat_rejects_medium_confidence_vector_only_matches_without_keyword_overlap(self):
        vector_store = FakeVectorStore()

        def fake_embed_texts(texts: list[str]) -> list[list[float]]:
            vectors: list[list[float]] = []
            for text in texts:
                lowered = text.lower()
                if "redis cache" in lowered:
                    vectors.append([1.0, 0.0])
                elif "python gil" in lowered:
                    vectors.append([0.52, 0.0])
                else:
                    vectors.append([0.0, 1.0])
            return vectors

        document = upload_document(
            self.db,
            FakeUploadFile("redis-cache.md", "Redis cache stores hot data in memory.".encode("utf-8")),
            embed_texts=fake_embed_texts,
            vector_store=vector_store,
        )
        self.saved_paths.append(document.file_path)
        self.db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).update({"embedding": None})
        self.db.commit()

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="python gil"),
            embed_texts=fake_embed_texts,
            vector_store=vector_store,
        )

        self.assertFalse(result.has_evidence)
        self.assertEqual(result.sources, [])

    def test_rag_chat_searches_query_rewrite_variants(self):
        document = upload_document(
            self.db,
            FakeUploadFile("redis-cache.md", "缓存穿透可以通过布隆过滤器和缓存空值来缓解。".encode("utf-8")),
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="不存在的数据一直打到数据库怎么办？"),
            rewrite_queries=lambda question: [question, "缓存穿透是什么"],
        )

        self.assertTrue(result.has_evidence)
        self.assertEqual(result.sources[0].document_id, document.id)
        self.assertIn("缓存穿透", result.sources[0].snippet)

    def test_rag_chat_persists_server_side_conversation_messages(self):
        document = upload_document(
            self.db,
            FakeUploadFile("rag.txt", "RAG 回答应该保留用户问题和 AI 回答。".encode("utf-8")),
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_ids=[document.id], question="RAG 回答应该保留什么？"),
        )
        messages = list_rag_conversation_messages(self.db, result.conversation_id)

        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0].role, "user")
        self.assertEqual(messages[0].content, "RAG 回答应该保留什么？")
        self.assertEqual(messages[1].role, "assistant")
        self.assertEqual(messages[1].content, result.answer)
        self.assertEqual(messages[1].sources[0].document_id, document.id)

    def test_upload_rejects_unsupported_file_type(self):
        with self.assertRaises(HTTPException) as context:
            upload_document(self.db, FakeUploadFile("slides.pptx", b"content"))

        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(list_knowledge_bases(self.db), [])


if __name__ == "__main__":
    unittest.main()
