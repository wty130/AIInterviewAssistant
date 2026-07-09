# 问答助手（知识库 RAG）修复计划

> 创建时间：2026-07-07
>
> 背景：用户反馈"问答助手"页面（[AssistantPage.tsx](../frontend/src/pages/AssistantPage.tsx)）右侧知识库/文档选择面板会串到别的知识库，且回答内容驴唇不对马嘴。已定位并用真实代码 + 真实数据复现三个根因，均已确认，尚未修复。本文档记录诊断过程和待办事项，供下次继续。

## 复现场景

- 知识库："Redis 入门教程"（`73691bec-ba2f-4181-8bad-6b27f24c2cbb`），文档 `Redis入门教程.md`。
- 另一个知识库："AI应用开发"（`d1d56cf4-7ef1-4c7f-9fbe-c8944b717754`），文档 `懂王-Ai应用开发-独家绝密押题200道 副本.md`。
- 现象：右侧面板标题显示"Redis 入门教程"，但勾选中的却是"AI应用开发"知识库的文件；提问"神经网络的基本结构是什么？每一层的作用？"后，回答内容是位置编码（正弦/余弦）和 FFN 的片段，跟问题毫无关系，且格式是"核心答案 / 核心要点"这种模板化输出。

## 根因一（P0，已用真实 API 调用确认）：DashScope 账户欠费，AI 调用全部静默失败并降级成假答案

用 `backend/.env` 里的 key 直接调用了一次 DashScope，返回：

```
400 Arrearage — Access denied, please make sure your account is in good standing (欠费)
```

`chat_text()`（[client.py](../backend/app/modules/ai/client.py)）因此必然抛异常。[service.py:279-286](../backend/app/modules/knowledge/service.py) 捕获异常后，因为 `app_env=development` 且 `ai_local_fallback_enabled=True`（默认值），会**静默**切到本地兜底模板 `_build_rag_answer_json`（[service.py:1026](../backend/app/modules/knowledge/service.py)）。

这个兜底模板只是把检索片段按标点切句子、原样取前几句拼成"核心要点"列表，不判断这句话是否真的回答了问题。截图里"核心答案""可以从知识库中提炼出这些要点："这些文案就是模板里硬编码的——用户看到的从来不是大模型生成的回答。

**待办：**
- [ ] 给 DashScope / 阿里云百炼账户充值，解除欠费。
- [ ] 充值后重新跑一遍下面"验证方法"确认 `chat_text` 恢复正常。
- [ ] 把"AI 调用失败 → 静默换成假答案"这条路径改掉：至少要在返回给前端的结构里加一个 `degraded: true` 标记，前端据此在回答上方展示"AI 服务当前不可用，以下是简化版摘要，准确度有限"的提示条，不能让用户误以为是正常回答。
- [ ] 给 `chat_text` / `chat_text_stream` 的失败加日志或告警，不要只是吞掉异常。

## 根因二（P0，已用真实文档复现）：Markdown 切片时标题被提前抹掉，多个问题被硬拼进同一片段

`_parse_markdown()`（[service.py:460](../backend/app/modules/knowledge/service.py)）在切片**之前**就把所有 `#`/`##` 标记 strip 掉了，但切片器 `DocumentProcessor._parse_heading()`（[rag_pipeline.py:146](../backend/app/modules/knowledge/rag_pipeline.py)）依赖 `#` 标记，或"数字/第X题 + 疑问词"格式来识别标题、强制分段。`docs/rag-vector-stack.md` 里说的"`21. GIL 是什么？` 这种编号题会触发新分段"对这份文档不生效，因为"懂王-AI应用开发-独家绝密押题200道"这份文档的标题是 `## 问题句子？` 格式，**没有数字前缀**，两种识别方式全部失效。

**已复现**：切片器实际产出的第 23 号片段（873 字符），把"N-gram 的缺陷""什么是词向量""神经网络的基本结构"三道完全不相关的题目硬拼在一起，且 `parent_context`（应记录的标题链）是空的。复现脚本见文末。

**待办：**
- [ ] 放宽 `_parse_heading()` 的 Q&A 标题识别规则：不强制要求数字/"第X题"前缀，只要"该行较短（<=120字）+ 以问号结尾或包含疑问词"就可判定为标题（`_parse_markdown` 剥离 `#` 之前，这些行本来是有 `##` 前缀的，剥离后只剩问句本身）。
- [ ] 或者更根本的修法：`_parse_markdown` 不要在切片前就把 `#`/`##` 去掉，而是把标题信息带着一起传给 `DocumentProcessor`，由切片器自己决定何时剥离、何时强制分段。
- [ ] 规则改完后，运行 `backend/scripts/rebuild_knowledge_chunks.py` 重建所有已上传文档的切片和向量（`docs/rag-vector-stack.md` 已有说明）。
- [ ] 重建后再跑一次文末的复现脚本，确认"神经网络的基本结构"能独立成片，不再和别的题目粘在一起。

## 根因三（P0，已用真实数据库确认）：知识库文档选择面板存在竞态，会显示成别的知识库的文件

数据库里两个知识库的文档归属其实分得很清楚（AI应用开发 → 懂王押题.md；Redis 入门教程 → Redis入门教程.md），并没有真的混在一起。问题出在前端：[AssistantPage.tsx:111-144](../frontend/src/pages/AssistantPage.tsx) 的 `loadDocuments(selectedBaseId)` 每次切换知识库都会发一个新请求，**没有任何取消/过期保护**，[knowledge.ts:83](../frontend/src/api/knowledge.ts) 的 `listKnowledgeDocuments` 也是裸 `fetch`，没加 `AbortController`。如果用户切换知识库稍快，旧请求的响应后到达，就会用**上一个**知识库的文档列表覆盖当前面板——标题显示对了，勾选列表却是错的知识库的文件。

**待办：**
- [ ] `loadDocuments` 加请求序号（或 `AbortController`），只接受"最新一次发起的请求"的响应，丢弃过期响应。
- [ ] 切换 `selectedBaseId` 时先同步清空 `documents` / `selectedDocumentIds`，避免请求返回前面板短暂显示上一个知识库的旧数据。

## P1（质量类，暂不阻塞，等 P0 修完再排）

- [ ] 对识别为 FAQ/题库类文档，改成"一问一段"硬边界（过长再二次拆分），不要用"贪心攒到 900 字"的通用策略，从根上杜绝"三道题挤一段"。
- [ ] 前端把 `RagChatOut.sources`（命中文档名 + 片段摘要）渲染出来。现在 `AssistantPage.tsx` 里 `sources` 只在初始化时出现过一次，从未展示给用户，导致用户没法判断"AI 到底读了什么、答案是不是跑偏了"。建议在每条回答下加"参考片段"折叠区。
- [ ] 关键词检索排序（[service.py:589 `_rank_chunks_by_keywords`](../backend/app/modules/knowledge/service.py)）引入 IDF/逆文档频率权重，避免"神经网络"这种题库里到处出现的高频词和"基本结构"这种更具体的词加分权重一样。

## 验证方法（充值/改代码后重新跑一遍确认）

1. 大模型是否恢复正常：

   ```bash
   cd backend
   python -c "
   from app.core.config import settings
   from openai import OpenAI
   client = OpenAI(api_key=settings.dashscope_api_key, base_url=settings.dashscope_base_url)
   resp = client.chat.completions.create(model=settings.dashscope_model, messages=[{'role':'user','content':'你好，请回复ok'}], timeout=20)
   print(resp.choices[0].message.content)
   "
   ```

2. 切片是否还会把多道题粘在一起（针对"懂王"文档，或任意 `## 问题？` 格式的题库文档）：

   ```bash
   cd backend
   python -c "
   from app.modules.knowledge.service import _parse_markdown
   from app.modules.knowledge.rag_pipeline import DocumentProcessor
   from pathlib import Path
   path = Path('storage/knowledge/<knowledge_base_id>/<stored_file_name>.md')
   text = _parse_markdown(path)
   records = DocumentProcessor(chunk_size=900, chunk_overlap=120).process(text, source=path.name)
   for i, r in enumerate(records):
       if '神经网络的基本结构' in r['raw_text']:
           print('chunk', i, 'len', len(r['raw_text']))
           print(r['raw_text'])
   "
   ```

   期望结果：该片段只包含"神经网络的基本结构"这一道题，不应再夹带别的题目。

3. 知识库切换竞态：在浏览器里快速连续切换右侧知识库下拉框 2-3 次，确认文档勾选列表最终稳定显示的是"最后选中的那个知识库"的文件，不会闪现或停留在上一个知识库的文件上。

## 相关文件索引

- 前端问答页：[frontend/src/pages/AssistantPage.tsx](../frontend/src/pages/AssistantPage.tsx)
- 前端知识库 API：[frontend/src/api/knowledge.ts](../frontend/src/api/knowledge.ts)
- 后端检索/生成逻辑：[backend/app/modules/knowledge/service.py](../backend/app/modules/knowledge/service.py)
- 后端切片算法：[backend/app/modules/knowledge/rag_pipeline.py](../backend/app/modules/knowledge/rag_pipeline.py)
- 后端 AI 客户端：[backend/app/modules/ai/client.py](../backend/app/modules/ai/client.py)
- 后端配置：[backend/app/core/config.py](../backend/app/core/config.py)
- 现有 RAG 说明文档：[docs/rag-vector-stack.md](rag-vector-stack.md)

## 2026-07-08 修复结果同步

本计划中的 P0 问题已经按当前代码状态完成闭环：

- AI 调用失败降级路径已显式返回 `degraded`、`answer_source` 和 `error_type`，前端会展示降级提示；当前接口验证 `缓存穿透是什么？` 返回 `answer_source=llm`、`degraded=false`。
- 文档切片根因已修复：混合 Markdown 教程不会再因局部 QA 标题触发全量 QA-only 切片；表格行、列表项不会被误判成问题标题。
- 已运行 `backend/scripts/rebuild_knowledge_chunks.py` 重建已有文档切片，当前 2 个文档共 456 个 chunk。
- 知识库/文档选择面板已补请求序号与 `AbortController` 过期保护，切换知识库会先清空旧文档和选中范围。
- 问答助手已展示来源片段，并补充消息区自动滚动到底部，流式回答增长时不会停在旧位置。

验证记录：

- `python -m unittest discover -s tests`：57 个测试通过。
- `pnpm.cmd run typecheck`：通过。
- `pnpm.cmd run build`：通过，仅保留 Vite 大 chunk 体积 warning。
- HTTP 验证 `/api/rag/chat`：`缓存穿透是什么？` 返回 `has_evidence=true`，首个来源为 `7.1 缓存穿透` 的问题描述。
