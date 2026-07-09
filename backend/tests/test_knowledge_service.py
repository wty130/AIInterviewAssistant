import asyncio
import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base
from app.modules.knowledge import service as knowledge_service
from app.modules.knowledge.models import DocumentChunk
from app.modules.knowledge.schemas import KnowledgeBaseCreate, RagChatCreate
from app.modules.knowledge.service import (
    chat_with_knowledge_base,
    create_knowledge_base,
    delete_knowledge_document,
    get_knowledge_document_download,
    list_document_chunks,
    list_knowledge_base_documents,
    list_knowledge_bases,
    list_rag_conversation_messages,
    split_document_text,
    stream_chat_with_knowledge_base,
    upload_knowledge_document,
)


class FakeUploadFile:
    def __init__(self, filename: str, content: bytes):
        self.filename = filename
        self._content = content

    async def read(self) -> bytes:
        return self._content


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
        knowledge_base_id: str,
        query_vectors: list[list[float]],
        top_k: int,
        document_ids: list[str] | None = None,
    ) -> list[tuple[str, float]]:
        self.search_calls.append(
            {
                "knowledge_base_id": knowledge_base_id,
                "query_vectors": query_vectors,
                "top_k": top_k,
                "document_ids": document_ids,
            }
        )
        allowed_documents = set(document_ids or [])
        scored: list[tuple[str, float]] = []
        for chunk_id, record in self.records.items():
            if record["knowledge_base_id"] != knowledge_base_id:
                continue
            if allowed_documents and record["document_id"] not in allowed_documents:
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

    def test_create_and_list_knowledge_bases(self):
        created = create_knowledge_base(
            self.db,
            KnowledgeBaseCreate(
                name="Python 面试资料",
                description="后端、数据库和工程实践",
            ),
        )

        bases = list_knowledge_bases(self.db)

        self.assertEqual(created.name, "Python 面试资料")
        self.assertEqual(len(bases), 1)
        self.assertEqual(bases[0].document_count, 0)
        self.assertEqual(bases[0].chunk_count, 0)

    def test_upload_txt_document_parses_and_chunks_content(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="RAG 资料"))
        content = (
            "KV Cache 可以减少重复前缀计算，降低大模型推理延迟。\n\n"
            "RAG 检索需要保留来源片段，回答时必须引用命中的文档内容。"
        ).encode("utf-8")

        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("rag-note.txt", content),
            )
        )
        self.saved_paths.append(document.file_path)

        documents = list_knowledge_base_documents(self.db, knowledge_base.id)
        chunks = list_document_chunks(self.db, document.id)

        self.assertEqual(document.status, "parsed")
        self.assertEqual(len(documents), 1)
        self.assertGreaterEqual(document.chunk_count, 1)
        self.assertGreaterEqual(len(chunks), 1)
        self.assertIn("KV Cache", chunks[0].content)

    def test_upload_records_embedding_metadata(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Embedding 状态"))

        def fake_embed_texts(texts: list[str]) -> list[list[float]]:
            return [[0.1, 0.2, 0.3] for _ in texts]

        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("embedding-note.txt", "向量化成功状态测试。".encode("utf-8")),
                embed_texts=fake_embed_texts,
            )
        )
        self.saved_paths.append(document.file_path)

        self.assertEqual(getattr(document, "embedding_status", None), "succeeded")
        self.assertIsNone(getattr(document, "embedding_error", "unexpected"))
        self.assertEqual(getattr(document, "embedding_retry_count", None), 0)
        self.assertEqual(getattr(document, "embedding_dimension", None), 3)
        self.assertIsNotNone(getattr(document, "last_embedded_at", None))

    def test_upload_records_embedding_failure(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Embedding 失败"))

        def failing_embed_texts(_texts: list[str]) -> list[list[float]]:
            raise RuntimeError("embedding provider unavailable")

        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("embedding-fail.txt", "向量化失败状态测试。".encode("utf-8")),
                embed_texts=failing_embed_texts,
            )
        )
        self.saved_paths.append(document.file_path)

        documents = list_knowledge_base_documents(self.db, knowledge_base.id)
        self.assertEqual(len(documents), 1)
        self.assertEqual(getattr(documents[0], "status", None), "parsed")
        self.assertEqual(getattr(documents[0], "embedding_status", None), "failed")
        self.assertIn("embedding provider unavailable", getattr(documents[0], "embedding_error", "") or "")

    def test_reindex_knowledge_document_rebuilds_chunks_and_vectors(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="重新向量化"))
        vector_store = FakeVectorStore()

        def first_embed_texts(texts: list[str]) -> list[list[float]]:
            return [[1.0, 0.0] for _ in texts]

        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("reindex-note.txt", "旧内容。".encode("utf-8")),
                embed_texts=first_embed_texts,
                vector_store=vector_store,
            )
        )
        self.saved_paths.append(document.file_path)
        stored_path = settings.project_root / document.file_path
        stored_path.write_text("新内容用于重新向量化。", encoding="utf-8")

        def second_embed_texts(texts: list[str]) -> list[list[float]]:
            return [[0.0, 1.0, 0.5] for _ in texts]

        reindex = getattr(knowledge_service, "reindex_knowledge_document", None)
        self.assertTrue(callable(reindex))

        updated = reindex(
            self.db,
            document.id,
            embed_texts=second_embed_texts,
            vector_store=vector_store,
        )
        chunks = list_document_chunks(self.db, document.id)

        self.assertEqual(updated.status, "parsed")
        self.assertEqual(getattr(updated, "embedding_status", None), "succeeded")
        self.assertEqual(getattr(updated, "embedding_retry_count", None), 1)
        self.assertEqual(getattr(updated, "embedding_dimension", None), 3)
        self.assertIn("新内容", chunks[0].content)
        self.assertTrue(all(record["vector"] == [0.0, 1.0, 0.5] for record in vector_store.records.values()))

    def test_upload_markdown_document_parses_headings_and_content(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Markdown 资料"))
        content = (
            "# MySQL 索引底层数据结构\n\n"
            "## B+Tree 是 MySQL 索引的核心数据结构\n\n"
            "- B+Tree 的叶子节点通过链表连接，适合范围查询。\n"
            "- InnoDB 聚簇索引的叶子节点保存完整行数据。\n"
        ).encode("utf-8")

        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("mysql-index.md", content),
            )
        )
        self.saved_paths.append(document.file_path)

        chunks = list_document_chunks(self.db, document.id)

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
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="题库资料"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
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
        )
        self.saved_paths.append(document.file_path)

        chunks = list_document_chunks(self.db, document.id)
        neural_chunks = [chunk.content for chunk in chunks if "神经网络的基本结构" in chunk.content]

        self.assertEqual(len(chunks), 3)
        self.assertEqual(len(neural_chunks), 1)
        self.assertIn("输入层接收特征", neural_chunks[0])
        self.assertNotIn("N-gram", neural_chunks[0])
        self.assertNotIn("词向量", neural_chunks[0])

    def test_upload_markdown_builds_qa_chunks_for_common_question_formats(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="AI 应用开发题库"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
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
        )
        self.saved_paths.append(document.file_path)

        chunks = list_document_chunks(self.db, document.id)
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

    def test_get_knowledge_document_download_returns_file_path_and_original_name(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="下载资料"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("download-note.md", "# 下载测试\n\nRedis 可以作为缓存。".encode("utf-8")),
            )
        )
        self.saved_paths.append(document.file_path)

        download = get_knowledge_document_download(self.db, document.id)

        self.assertEqual(download.file_name, "download-note.md")
        self.assertTrue(download.file_path.exists())
        self.assertIn("Redis", download.file_path.read_text(encoding="utf-8"))

    def test_delete_knowledge_document_removes_database_rows_and_stored_file(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="删除资料"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("delete-note.txt", "Redis 删除测试。".encode("utf-8")),
            )
        )
        stored_path = settings.project_root / document.file_path
        self.assertTrue(stored_path.exists())
        self.assertGreaterEqual(len(list_document_chunks(self.db, document.id)), 1)

        delete_knowledge_document(self.db, document.id)

        self.assertFalse(stored_path.exists())
        self.assertEqual(list_knowledge_base_documents(self.db, knowledge_base.id), [])
        with self.assertRaises(HTTPException) as context:
            list_document_chunks(self.db, document.id)
        self.assertEqual(context.exception.status_code, 404)

    def test_rag_chat_returns_answer_with_source_chunks(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="推理优化"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile(
                    "llm.txt",
                    "KV Cache 会缓存历史 token 的 key/value，避免每轮重复计算。".encode("utf-8"),
                ),
            )
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="KV Cache 为什么能降低推理延迟？"),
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
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="面试知识"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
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
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="MySQL 索引底层数据结构是什么？"),
        )

        self.assertTrue(result.has_evidence)
        self.assertIn("B+Tree", result.answer)
        self.assertIn("InnoDB", result.answer)
        self.assertNotIn("参考来源", result.answer)
        self.assertNotIn("...", result.sources[0].snippet)

    def test_rag_chat_answer_strips_markdown_noise_and_uses_simple_sources(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Python 知识库"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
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
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="Python 的性能相比 JavaScript 如何？"),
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
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Redis 知识库"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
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
        )
        self.saved_paths.append(document.file_path)

        chunks = list_document_chunks(self.db, document.id)
        self.assertTrue(any("缓存穿透" in chunk.content for chunk in chunks))

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="缓存穿透是什么？"),
        )

        self.assertTrue(result.has_evidence)
        self.assertIn("业务要查的数据", result.answer)
        self.assertIn("缓存穿透", result.sources[0].snippet)

    def test_rag_chat_uses_ai_callable_to_synthesize_clean_answer(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="AI 应用开发"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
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
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="Python 的性能相比 JavaScript 如何？"),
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
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="AI 降级"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile(
                    "redis-cache.md",
                    "缓存穿透通常可以通过缓存空值、布隆过滤器和参数校验来降低数据库压力。".encode("utf-8"),
                ),
            )
        )
        self.saved_paths.append(document.file_path)

        def failing_ai_chat(_system_prompt: str, _user_prompt: str) -> str:
            raise RuntimeError("DashScope unavailable")

        with self.assertLogs("app.modules.knowledge.service", level="ERROR") as logs:
            result = chat_with_knowledge_base(
                self.db,
                RagChatCreate(knowledge_base_id=knowledge_base.id, question="缓存穿透如何缓解？"),
                ai_chat=failing_ai_chat,
            )

        self.assertTrue(result.has_evidence)
        self.assertTrue(result.degraded)
        self.assertEqual(result.answer_source, "local_fallback")
        self.assertEqual(result.error_type, "llm_unavailable")
        self.assertIn("缓存穿透", result.answer)
        self.assertIn("AI RAG answer generation failed", "\n".join(logs.output))

    def test_rag_chat_stream_yields_meta_tokens_and_done_result(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="流式知识库"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile(
                    "python-vs-js.md",
                    (
                        "Python 的性能相比 JavaScript 如何？\n\n"
                        "结论：Node.js 通常更快，但 Python 在 AI 生态更强。"
                    ).encode("utf-8"),
                ),
            )
        )
        self.saved_paths.append(document.file_path)

        def fake_ai_stream(_system_prompt: str, _user_prompt: str):
            yield "结论：Node.js 通常更快。"
            yield "Python 在 AI 生态更强。"

        chunks = list(
            stream_chat_with_knowledge_base(
                self.db,
                RagChatCreate(knowledge_base_id=knowledge_base.id, question="Python 的性能相比 JavaScript 如何？"),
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
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="流式兜底知识库"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile(
                    "redis-cache.md",
                    (
                        "Redis 缓存场景中有三类经典问题：缓存穿透、缓存击穿和缓存雪崩。"
                        "缓存穿透通常可以通过缓存空值、布隆过滤器和参数校验来降低数据库压力。"
                        "热点 Key 失效时可以通过互斥锁、逻辑过期和过期时间随机抖动来缓解。"
                    ).encode("utf-8"),
                ),
            )
        )
        self.saved_paths.append(document.file_path)

        def failing_ai_stream(_system_prompt: str, _user_prompt: str):
            raise RuntimeError("stream unavailable")
            yield ""

        with self.assertLogs("app.modules.knowledge.service", level="ERROR") as logs:
            chunks = list(
                stream_chat_with_knowledge_base(
                    self.db,
                    RagChatCreate(knowledge_base_id=knowledge_base.id, question="缓存穿透是什么？"),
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
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="数据库资料"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("mysql.txt", "MySQL 索引可以减少扫描行数。".encode("utf-8")),
            )
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="React 组件如何拆分？"),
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
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Redis 资料"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile(
                    "redis-client.md",
                    "Python 项目常用 redis-py 连接 Redis，但这里没有解释解释器锁。".encode("utf-8"),
                ),
            )
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="python gil"),
        )

        self.assertFalse(result.has_evidence)
        self.assertEqual(result.sources, [])

    def test_rag_chat_can_limit_search_to_selected_documents(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="混合资料"))
        mysql_document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("mysql.txt", "MySQL 索引可以减少扫描行数。".encode("utf-8")),
            )
        )
        react_document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("react.txt", "React 组件拆分要围绕职责边界。".encode("utf-8")),
            )
        )
        self.saved_paths.extend([mysql_document.file_path, react_document.file_path])

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(
                knowledge_base_id=knowledge_base.id,
                document_ids=[mysql_document.id],
                question="React 组件如何拆分？",
            ),
        )

        self.assertFalse(result.has_evidence)
        self.assertEqual(result.sources, [])

    def test_rag_chat_rejects_document_ids_from_another_knowledge_base(self):
        redis_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Redis 知识库"))
        ai_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="AI 应用开发"))
        redis_document = asyncio.run(
            upload_knowledge_document(
                self.db,
                redis_base.id,
                FakeUploadFile("redis.txt", "Redis 是内存数据库。".encode("utf-8")),
            )
        )
        ai_document = asyncio.run(
            upload_knowledge_document(
                self.db,
                ai_base.id,
                FakeUploadFile("ai.txt", "神经网络包括输入层、隐藏层和输出层。".encode("utf-8")),
            )
        )
        self.saved_paths.extend([redis_document.file_path, ai_document.file_path])

        with self.assertRaises(HTTPException) as context:
            chat_with_knowledge_base(
                self.db,
                RagChatCreate(
                    knowledge_base_id=redis_base.id,
                    document_ids=[ai_document.id],
                    question="神经网络的基本结构是什么？",
                ),
            )

        self.assertEqual(context.exception.status_code, 400)
        self.assertIn("不属于当前知识库", str(context.exception.detail))

    def test_rag_chat_uses_vector_search_when_keywords_do_not_overlap(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Hybrid 检索"))

        def fake_embed_texts(texts: list[str]) -> list[list[float]]:
            vectors: list[list[float]] = []
            for text in texts:
                lowered = text.lower()
                if "cache penetration" in lowered or "unknown keys overload storage layer" in lowered:
                    vectors.append([1.0, 0.0])
                else:
                    vectors.append([0.0, 1.0])
            return vectors

        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile(
                    "redis-cache.md",
                    "Cache penetration mitigation uses Bloom filters and null-value caching.".encode("utf-8"),
                ),
                embed_texts=fake_embed_texts,
            )
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="unknown keys overload storage layer"),
            embed_texts=fake_embed_texts,
        )

        self.assertTrue(result.has_evidence)
        self.assertEqual(result.sources[0].document_id, document.id)
        self.assertIn("Bloom filters", result.sources[0].snippet)

    def test_rag_chat_uses_local_vector_store_when_keyword_and_json_vector_search_miss(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Local Vector Store"))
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

        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile(
                    "redis-cache.md",
                    "Cache penetration mitigation uses Bloom filters and null-value caching.".encode("utf-8"),
                ),
                embed_texts=fake_embed_texts,
                vector_store=vector_store,
            )
        )
        self.saved_paths.append(document.file_path)
        self.assertGreaterEqual(len(vector_store.records), 1)

        self.db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).update({"embedding": None})
        self.db.commit()

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="unknown keys overload storage layer"),
            embed_texts=fake_embed_texts,
            vector_store=vector_store,
        )

        self.assertTrue(result.has_evidence)
        self.assertGreaterEqual(len(vector_store.search_calls), 1)
        self.assertEqual(result.sources[0].document_id, document.id)
        self.assertIn("Bloom filters", result.sources[0].snippet)

    def test_rag_chat_rejects_low_confidence_vector_only_matches(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Low Confidence Vector Store"))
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

        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile(
                    "redis-cache.md",
                    "Cache penetration mitigation uses Bloom filters and null-value caching.".encode("utf-8"),
                ),
                embed_texts=fake_embed_texts,
                vector_store=vector_store,
            )
        )
        self.saved_paths.append(document.file_path)
        self.db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).update({"embedding": None})
        self.db.commit()

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="mars oxygen recycling design"),
            embed_texts=fake_embed_texts,
            vector_store=vector_store,
        )

        self.assertFalse(result.has_evidence)
        self.assertEqual(result.sources, [])
        self.assertIn("不会自动联网搜索", result.answer)

    def test_rag_chat_rejects_medium_confidence_vector_only_matches_without_keyword_overlap(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="Medium Confidence Vector Store"))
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

        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("redis-cache.md", "Redis cache stores hot data in memory.".encode("utf-8")),
                embed_texts=fake_embed_texts,
                vector_store=vector_store,
            )
        )
        self.saved_paths.append(document.file_path)
        self.db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).update({"embedding": None})
        self.db.commit()

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="python gil"),
            embed_texts=fake_embed_texts,
            vector_store=vector_store,
        )

        self.assertFalse(result.has_evidence)
        self.assertEqual(result.sources, [])

    def test_rag_chat_searches_query_rewrite_variants(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="查询改写"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("redis-cache.md", "缓存穿透可以通过布隆过滤器和缓存空值来缓解。".encode("utf-8")),
            )
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="不存在的数据一直打到数据库怎么办？"),
            rewrite_queries=lambda question: [question, "缓存穿透是什么"],
        )

        self.assertTrue(result.has_evidence)
        self.assertEqual(result.sources[0].document_id, document.id)
        self.assertIn("缓存穿透", result.sources[0].snippet)

    def test_rag_chat_persists_server_side_conversation_messages(self):
        knowledge_base = create_knowledge_base(self.db, KnowledgeBaseCreate(name="RAG 会话"))
        document = asyncio.run(
            upload_knowledge_document(
                self.db,
                knowledge_base.id,
                FakeUploadFile("rag.txt", "RAG 回答应该保留用户问题和 AI 回答。".encode("utf-8")),
            )
        )
        self.saved_paths.append(document.file_path)

        result = chat_with_knowledge_base(
            self.db,
            RagChatCreate(knowledge_base_id=knowledge_base.id, question="RAG 回答应该保留什么？"),
        )
        messages = list_rag_conversation_messages(self.db, result.conversation_id)

        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0].role, "user")
        self.assertEqual(messages[0].content, "RAG 回答应该保留什么？")
        self.assertEqual(messages[1].role, "assistant")
        self.assertEqual(messages[1].content, result.answer)
        self.assertEqual(messages[1].sources[0].document_id, document.id)

    def test_upload_rejects_unknown_knowledge_base(self):
        with self.assertRaises(HTTPException) as context:
            asyncio.run(
                upload_knowledge_document(
                    self.db,
                    "missing",
                    FakeUploadFile("note.txt", b"content"),
                )
            )

        self.assertEqual(context.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
