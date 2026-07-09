"""快速功能测试脚本"""
import sys
sys.path.insert(0, ".")

from app.modules.knowledge.rag_pipeline import DocumentProcessor, TwoStageRetriever, KeywordReranker

sample_text = (
    "# 第一章 Redis 是什么\n\n"
    "Redis 是一个开源的、高性能的内存数据结构存储系统，可用作数据库、缓存和消息代理。\n\n"
    "## 1.1 Redis 的数据类型\n\n"
    "Redis 支持以下主要数据类型：String、List、Set、Hash、Sorted Set。\n\n"
    "## 1.2 能解决什么问题\n\n"
    "### 场景六：分布式锁\n\n"
    "多个服务需要抢占同一个资源时，可以使用 Redis 的 SETNX 命令实现分布式锁。"
    "加锁后需要设置过期时间，防止死锁发生。推荐使用 SET key value NX EX seconds 原子命令。\n\n"
    "```python\nimport redis\nr = redis.Redis()\nacquired = r.setnx('my_lock', 1)\nif acquired:\n    r.expire('my_lock', 30)\n```\n\n"
    "### 场景七：缓存穿透\n\n"
    "当查询不存在的 key 时，请求会穿透缓存直接打到数据库，使用布隆过滤器可以解决此问题。\n\n"
    "# 第二章 Redis 集群\n\n"
    "## 2.1 主从复制\n\n"
    "主从复制是 Redis 高可用的基础，主节点写入，从节点读取。\n\n"
    "## 2.2 哨兵模式\n\n"
    "哨兵负责监控主节点，在主节点故障时自动将从节点提升为主节点。\n"
)

processor = DocumentProcessor(chunk_size=300, chunk_overlap=40)
chunks = processor.process(sample_text, source="redis_guide.md")

print(f"=== 共切出 {len(chunks)} 个 Chunk ===\n")
for i, c in enumerate(chunks):
    print(f"--- Chunk {i+1} ---")
    print(f"raw_text (前80字):       {repr(c['raw_text'][:80])}")
    print(f"embedding_text (前120字): {repr(c['embedding_text'][:120])}")
    print(f"parent_context:          {c['metadata']['parent_context']}")
    print()

# 测试两阶段检索
retriever = TwoStageRetriever()
results = retriever.retrieve_and_rerank("Redis 分布式锁如何实现", chunks, top_k=5, final_top_n=2)
print(f"=== 检索结果（最终 {len(results)} 个） ===")
for r in results:
    print(f"  score={r['rerank_score']:.4f} | context={r['metadata']['parent_context']}")
    print(f"  text={repr(r['raw_text'][:80])}\n")
