# AI Interview 项目开发计划

> 更新时间：2026-07-06
>
> 参考项目：[Snailclimb/interview-guide](https://github.com/Snailclimb/interview-guide)

本文档用于持续记录 AI 面试助手的产品路线和开发优先级。当前项目已经完成“简历上传、简历解析、AI 分析、结构化报告、模拟面试、PostgreSQL 持久化”的 MVP 闭环。下一阶段目标是从“简历分析工具”升级为“面试准备平台”。

## 当前状态

### 已完成 MVP

- 前后端已经跑通。
- 后端使用 FastAPI、SQLAlchemy、Alembic、PostgreSQL 和 DashScope 兼容模式 AI 调用。
- 简历上传支持 PDF、DOCX、TXT 解析。
- 简历记录和 AI 分析结果已经持久化到 PostgreSQL。
- AI 分析支持 SSE 流式输出。
- 简历库支持列表、删除、查看分析报告、触发分析。
- 前端使用 React、Vite、TypeScript、MUI、SCSS Modules、ECharts。
- AI 分析报告抽屉已经支持稳定的双栏布局、综合评分、雷达图和结构化建议卡片。
- Phase 7 模拟面试 MVP 的后端数据模型、接口、AI 题目生成、答案评分、前端入口和文本面试页面已经落地。
- 本地开发环境支持 AI 调用失败降级，避免模型欠费、权限或临时不可用时阻塞端到端验证。
- AI 请求已增加超时、关闭思考模式配置和空流错误处理，避免简历分析长期停留在 0 字符加载态。
- 简历分析已开始记录 token usage，报告页可展示输入、输出、推理和总 token 消耗。
- 简历分析 Prompt 已精简，不再生成面试题；分析结果会限制维度、优势和建议数量，降低输出 token。
- 上传简历会记录 SHA-256 文件 hash，同文件已分析结果可复用，避免重复消耗 AI token。
- 简历分析报告支持一键导出结构化 PDF，便于离线复盘和投递前检查。
- 简历分析 PDF 导出已补齐中文字体、结构化下载文件名，并修复报告中出现字面量 `<br/>` 的问题。
- 前端已引入 Nanostores 管理简历列表状态，简历库新增分析完成后不会覆盖或丢失已有简历评分。
- 面试题生成已改为优先使用简历分析摘要和结构化分析 JSON，不再重复传完整简历全文。
- 面试答案评分已升级为结构化 rubric，保存并展示相关性、结构表达、技术深度、项目真实性和量化结果 5 个维度。
- 面试记录页和模拟面试答题页已完成新版布局，答题完成后会自动结束会话并计算平均分。
- 面试会话读取时会自动校准历史状态，已答完但停留在 `answering` 的旧数据会修正为 `finished` 并补齐平均分。
- 面试设置弹窗已修复取消后保留上次选择的问题，每次重新打开都会回到默认配置。
- Phase 8 面试复盘报告已完成：新增 `interview_reports` 持久化表、`GET /api/interviews/{session_id}/report` 接口、面试记录页查看入口和只读复盘报告页。
- 面试复盘报告已汇总平均分、rubric 维度均分、主要亮点、薄弱点、练习主题、追问和逐题复盘，并在逐题复盘中展示候选人的原始回答。
- 面试复盘报告已支持 PDF 导出，内容包含总分、维度均分、亮点、薄弱点、练习主题、逐题问题、候选人回答、AI 评价和追问。
- 前端应用壳层已调整为右侧内容区独立滚动，左侧菜单固定；上传页已改为居中工作台布局。
- 知识库模型参考 interview-guide 改为“一个文件就是一个知识库”：支持自定义名称和分类、按文件 hash 去重、编辑名称/分类、按分类筛选；问答助手按分类分组，可跨分类勾选多个知识库一起检索，并统计每个知识库的提问次数。

### 已完成核心链路

```text
上传简历
  -> 解析文档文本
  -> 保存简历到 PostgreSQL
  -> 通过 SSE 触发 AI 分析
  -> 解析并规范化结构化 JSON
  -> 保存分析结果
  -> 在简历库中查看报告
```

### 当前关键代码位置

- 后端入口：`backend/app/main.py`
- 简历模块：`backend/app/modules/resume/`
- AI 客户端与 Prompt：`backend/app/modules/ai/`
- 数据库配置：`backend/app/core/database.py`
- 前端入口：`frontend/src/App.tsx`
- 简历库页面：`frontend/src/pages/LibraryPage.tsx`
- 分析报告抽屉：`frontend/src/components/ResumeAnalysisDrawer.tsx`
- 前端 API 客户端：`frontend/src/api/resume.ts`
- 面试页面：`frontend/src/pages/InterviewPage.tsx`
- 面试设置弹窗：`frontend/src/components/InterviewSetupDialog.tsx`
- 前端全局状态：`frontend/src/stores/resumeStore.ts`

### 当前开发环境

- 后端默认地址：`http://127.0.0.1:8000`
- 后端健康检查：`GET /api/health`
- 前端默认地址：`http://127.0.0.1:5173`，如果端口被占用，Vite 会自动切到下一个可用端口。
- 当前数据库：PostgreSQL `dbx`，连接配置以 `backend/.env` 的 `DATABASE_URL` 为准。
- 固定启动命令：
  - 一键后台启动：在项目根目录执行 `node .\scripts\start-dev.cjs`，后端通过 `scripts/run-backend-dev.py` 启动并自动重载（监听 `backend/app` 下的 `.py` 改动），日志写入 `*.codex.*.log`
  - PowerShell 包装启动：在项目根目录执行 `powershell -ExecutionPolicy Bypass -File .\scripts\start-dev.ps1`
  - 手动启动后端：进入 `backend` 后执行 `python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`
  - 手动启动前端：进入 `frontend` 后执行 `pnpm.cmd run dev -- --host 127.0.0.1 --port 5173`
- 本地日志：
  - 后端：`backend/backend.codex.out.log`、`backend/backend.codex.err.log`（每次启动会清空重写）
  - 前端：`frontend/frontend.codex.out.log`、`frontend/frontend.codex.err.log`

## 参考 `Snailclimb/interview-guide` 的结论

参考项目不能直接作为技术模板照搬，它更适合作为产品方向和内容组织方式的参考。

### 值得借鉴

- 把面试准备当作长期知识系统，而不是一次性的简历点评。
- 按岗位、主题、难度、学习路径组织内容。
- 用结构化题库作为模拟面试的基础。
- 支持答案复盘、薄弱点诊断和重复练习。
- 增加知识库检索/RAG，让用户基于面试资料提问。
- 保持内容导入、题目生成、面试会话、答案评分、复盘报告之间的边界清晰。
- 借鉴 Skill 驱动出题：把面试方向、考察范围、难度分布、参考知识库和历史题去重从 Prompt 文案中抽出来，形成可维护的配置。
- 借鉴统一评估架构：文字面试和后续语音面试共用同一套评分 rubric、结构化输出、降级兜底和最终汇总。
- 借鉴知识库工程能力：文档上传后要有分块、向量化、TopK 检索、相似度阈值、来源引用和重新向量化。
- 借鉴可靠性设计：AI 长任务要有任务状态、错误原因、重试次数和可恢复机制。

### 不直接照搬

- 不因为参考项目偏 Java/Spring 就切换当前 Python/FastAPI 技术栈。
- 不把静态题库内容复制进项目作为主要产品价值。
- 不在核心面试闭环稳定前做复杂登录、权限、多用户系统。
- 不过早开发大型后台题库管理系统。
- 不一开始引入 Redis、对象存储、语音实时通信等重组件；先用 PostgreSQL 和本地存储把产品闭环跑稳。
- 不照搬 Java 后端内容体系；只借鉴“主题树、学习路径、题型组织、复盘推荐”的内容组织方法。

### 当前差距与补齐方向

| 参考项目能力 | 当前项目状态 | 补齐方式 |
| --- | --- | --- |
| Skill 驱动出题 | 当前主要由模型基于简历分析即时生成题目 | Phase 10 建立面试方向、主题树、难度分布和参考知识库绑定 |
| 统一评估引擎 | 已完成结构化评分 rubric，答案评分会保存逐项维度、总分、反馈和追问 | Phase 8 汇总为整场复盘报告 |
| RAG 知识库 | 已完成知识库创建、文档上传、解析分块、关键词 TopK 检索、SSE 问答和 RAG 会话持久化 | Phase 9B 补下载、删除、分类、统计、向量化状态，再接 pgvector |
| 复盘报告 | 已生成并持久化整场复盘，支持前端查看和 PDF 导出 | Phase 10/11 开始把薄弱点和练习主题接入知识库检索 |
| 异步任务与重试 | 当前主要同步调用 AI，只有局部 fallback | Phase 11 增加任务状态、错误记录和重试 |
| 多模型配置 | 当前通过 `.env` 配置一个兼容 OpenAI 的 DashScope 模型 | Phase 12 做本地 Provider 配置与模型连通性测试 |
| PDF 导出与部署 | 简历分析报告已支持 PDF 导出，面试复盘报告和部署文档仍较轻 | Phase 8/13 增加面试复盘报告导出和 Docker Compose |

## 产品方向

产品后续分三层推进：

1. 简历智能：解析、分析、评分、解释简历质量。
2. 模拟面试：生成问题、进行类聊天式面试、评分答案、生成复盘报告。
3. 知识辅助：维护技术知识库，用 RAG 支持面试准备和答案优化。

近期优先级是 Phase 8：面试复盘报告。RAG 应该放在评分、复盘报告和核心文本面试闭环稳定之后。

## 阶段路线图

### Phase 1：简历库真实数据闭环

状态：已完成。

已实现接口：

```text
POST   /api/resumes
GET    /api/resumes
GET    /api/resumes/{resume_id}
DELETE /api/resumes/{resume_id}
```

验收标准：

- 文件可以上传并保存。
- 简历元数据可以保存到 PostgreSQL。
- 前端可以从真实接口加载简历列表。
- 简历记录可以删除。

### Phase 2：PostgreSQL 持久化

状态：已完成。

已实现数据表：

```text
resumes
resume_analysis
alembic_version
```

验收标准：

- 后端通过 `DATABASE_URL` 连接数据库。
- SQLAlchemy Session 通过 FastAPI 依赖注入使用。
- Alembic 迁移可以重建数据库结构。

### Phase 3：简历文本解析

状态：已完成。

支持格式：

```text
PDF
DOCX
TXT
```

验收标准：

- 能提取简历正文文本。
- 解析失败时返回清晰错误。
- 解析出的文本可以进入 AI 分析链路。

### Phase 4：AI 简历分析

状态：已完成。

已实现能力：

- DashScope 兼容模式 AI 客户端。
- 简历分析结构化 Prompt。
- 防御式 JSON 提取。
- 分析结果持久化。
- 前端报告展示。

验收标准：

- 用户可以在 UI 中触发简历分析。
- AI 返回总分、维度评分、优势、改进建议和面试题种子。
- 分析结果可以复查，不需要每次重新调用 AI。

### Phase 5：流式分析体验

状态：已完成。

已实现能力：

- SSE 分析接口。
- 前端流式读取。
- 分析中的加载状态。

验收标准：

- 用户能看到分析进度，不是空白等待。
- 最终结构化结果可以解析并保存。

### Phase 6：分析报告体验

状态：已完成。

已实现能力：

- 右侧报告抽屉。
- 双栏报告布局。
- 综合评分卡片。
- ECharts 雷达图。
- 按优先级和类型展示建议卡片。
- 一键导出结构化 PDF 简历分析报告。

验收标准：

- 桌面端报告可读。
- 雷达图宽度正常，标签不被裁切。
- 长建议文本自动换行，不破坏布局。
- PDF 导出接口返回 `application/pdf` 附件，中文分析内容可生成报告。

---

## Phase 7：模拟面试 MVP

状态：已完成 MVP，后续重点转入复盘报告、RAG 和题库体系。

目标：用户可以从已分析简历开始一次模拟面试，回答 AI 生成的问题，并获得逐题反馈。

### 后端数据模型

新增数据表：

```text
interview_sessions
  id
  resume_id
  target_role
  difficulty
  status
  current_question_index
  overall_score
  summary
  created_at
  updated_at

interview_questions
  id
  session_id
  question
  category
  difficulty
  reference_points_json
  sort_order
  created_at

interview_answers
  id
  session_id
  question_id
  answer_text
  score
  feedback
  strengths_json
  weaknesses_json
  follow_up_question
  created_at
```

### 后端接口

```text
POST /api/interviews
GET  /api/interviews
GET  /api/interviews/{session_id}
POST /api/interviews/{session_id}/questions/generate
POST /api/interviews/{session_id}/answers
GET  /api/interviews/{session_id}/messages
POST /api/interviews/{session_id}/finish
```

### 前端页面

- 在已分析简历上增加“开始面试”操作。
- 增加面试设置面板：
  - 目标岗位
  - 难度
  - 题目数量
- 增加类聊天式面试页面：
  - 展示当前问题
  - 输入答案
  - 提交答案
  - 展示反馈卡片
  - 进入下一题
- 增加面试总结视图。
- 增加面试记录页：
  - 展示面试总数、已完成数和平均分
  - 支持按简历名搜索
  - 展示题目数、状态、得分和创建时间
- 优化模拟面试答题页：
  - 独立答题视图
  - 进度条和当前题号
  - 底部固定答案输入区
  - 完成后展示本轮平均分和最后一题反馈

### AI Prompt 策略

生成问题时输入：

- 简历正文
- 已保存的简历分析 JSON
- 目标岗位
- 难度
- 当前会话中已经生成过的问题

评估答案时返回：

```json
{
  "score": 82,
  "feedback": "回答清楚说明了项目背景，但缺少量化结果。",
  "strengths": ["项目上下文清晰", "技术关键词明确"],
  "weaknesses": ["缺少指标", "缺少取舍分析"],
  "followUpQuestion": "你当时如何衡量这个优化是否成功？"
}
```

### 验收标准

- 用户可以从已分析简历开始模拟面试。已完成。
- AI 为 MVP 生成 3 到 5 道针对性问题。已完成，开发环境具备本地降级。
- 用户可以一题一答。已完成。
- 每个答案都有评分、反馈、优势、不足和追问。已完成，评分中会锁定本次输入。
- 面试会话可以重新打开并复盘。已具备基础恢复能力，完整复盘报告放到 Phase 8。
- 所有数据保存到 PostgreSQL。已完成。
- 最后一题提交后会自动把会话状态更新为已完成，并写入本轮平均分。已完成。
- 面试设置弹窗取消、遮罩关闭或重新打开时不会复用上次未提交的选择。已完成。

### Phase 7 暂不做

- 语音输入。
- 多用户账号。
- 实时 WebSocket 协作。
- 完整题库后台管理。
- 面试复盘 PDF 报告导出。

---

## Phase 7.5：结构化评分 Rubric

状态：已完成。

目标：把“模型直接给总分”升级为“逐项评分 + 总分汇总 + 可解释反馈”，为 Phase 8 复盘报告和后续语音面试共用评估引擎打基础。

### 后端数据模型

在 `interview_answers` 上补充：

```text
rubric_scores_json
  relevance
  structure
  technical_depth
  project_specificity
  measurable_outcome
```

### 评分维度

```text
相关性 relevance：是否正面回答问题，是否覆盖考察点
结构表达 structure：是否有背景、行动、结果，表达是否清晰
技术深度 technical_depth：是否体现原理、取舍、边界和风险
项目真实性 project_specificity：是否结合真实项目，而不是泛泛而谈
量化结果 measurable_outcome：是否有指标、规模、效果或验证方式
```

### 验收标准

- 每次答案评分都会保存逐项评分和总分。已完成。
- 总分由模型返回；本地降级评分会按逐项分数平均计算。已完成。
- 前端反馈卡片能展示各维度得分。已完成。
- 本地降级评分也按同一套 rubric 返回结构化结果。已完成。

---

## Phase 8：面试复盘报告

状态：已完成。

目标：把一次完成的模拟面试转化为结构化复盘报告。

### 能力

- 计算平均分和维度分。
- 汇总每道题暴露出的薄弱点。
- 生成最终总结。
- 推荐后续练习方向。
- 后续可把薄弱点关联到知识库主题。
- 导出结构化 PDF 复盘报告，便于离线查看和复习。

### 接口

```text
GET  /api/interviews/{session_id}/report
GET  /api/interviews/{session_id}/report.pdf
POST /api/interviews/{session_id}/report/regenerate
```

### 前端

- 增加复盘报告抽屉或独立报告页。
- 展示：
  - 总分
  - 逐题反馈
  - 候选人原始回答
  - 薄弱点标签
  - 推荐追问题目
  - 推荐知识主题
  - PDF 导出入口

### 验收标准

- 完成的面试有持久化报告。已完成。
- 报告可以复查，不需要重新调用 AI。已完成。
- 用户能清楚看到下一步该练什么。已完成。
- 复盘报告可以导出 PDF，且中文内容、文件名和长文本换行稳定。已完成。

---

## Phase 9：知识库与 RAG

状态：进行中。基础闭环已落地：知识库创建/列表、PDF/DOCX/TXT/Markdown 文档上传、解析/分块、基于关键词命中的 RAG 问答先跑通；知识库管理页已按参考图收敛为「统计卡片 + 搜索筛选 + 文档表格」的单页台账；问答助手回答已清理 Markdown 符号噪声，来源展示收敛为来源文档名；RAG 问答已接入 SSE 流式输出，并把前端问答助手改为左右气泡对话布局，支持用户消息、AI 消息、生成中状态、来源片段和本地对话历史回放；服务端已新增 RAG 会话和消息持久化，问答结果会返回 `conversation_id`，并可通过消息接口回放。pgvector、Embedding、提问/访问统计持久化放到后续增强。

目标：构建私有面试知识库，借鉴参考项目的结构化内容组织方式。

### 后端数据模型

```text
knowledge_bases
  id
  name
  description
  created_at

knowledge_documents
  id
  knowledge_base_id
  file_name
  file_path
  file_size
  status
  content_text
  created_at
  updated_at

document_chunks
  id
  document_id
  chunk_index
  content
  embedding
  metadata_json
  created_at
```

### 接口

```text
POST /api/knowledge-bases
GET  /api/knowledge-bases
POST /api/knowledge-bases/{kb_id}/documents
GET  /api/knowledge-bases/{kb_id}/documents
GET  /api/knowledge-documents/{document_id}/chunks
POST /api/rag/chat
POST /api/rag/chat/stream
GET  /api/rag/chat/{conversation_id}/messages
```

### 实现说明

- 如果 pgvector 还没准备好，先用 PostgreSQL/本地关键词文本检索打通流程。
- Embedding 链路稳定后再接入 pgvector。
- 文档切片逻辑要独立于 AI 客户端，并优先保留 Markdown 标题、段落和列表语义。
- 回答必须带来源信息，第一版先做本地摘要整理并只展示来源文档名，避免把原文片段大段堆到回答区。
- 第一版不引入异步任务队列；文档解析失败时直接返回明确错误，并保留失败状态。
- 知识库管理页先按资料台账实现：顶部上传入口、问答助手入口、统计卡片、搜索/排序/分类筛选和文档表格。
- 问答助手页按工作台实现：左侧本地对话历史，中间左右气泡消息流，右侧知识库和文档范围选择；SSE token 到达时更新 AI 气泡，完成后在气泡底部展示命中状态和来源片段。

### 验收标准

- 用户可以上传 PDF、DOCX、TXT、Markdown 面试准备资料。
- 文档可以解析成 chunks。
- 知识库管理页可按分类筛选、按名称搜索并查看文档状态。
- 用户可以基于知识库提问。
- 回答包含来源片段。
- 没有相关依据时，明确说明知识库中没有依据。
- 问答助手以对话形式展示：用户问题靠右、AI 回答靠左，流式生成时持续更新同一条 AI 消息。
- 已验证：`pnpm.cmd run typecheck` 通过，`pnpm.cmd run build` 通过，浏览器实测 `/api/rag/chat/stream` 能生成用户气泡、AI 气泡和来源片段。

---

## Phase 10：题库与学习路径

目标：增加类似参考项目的主题化练习内容，并逐步演进为 Skill 驱动出题。

### 内容模型

```text
question_topics
  id
  name
  parent_id
  description

question_bank_items
  id
  topic_id
  question
  answer_outline
  difficulty
  tags_json
  source
  created_at
```

### 能力

- 按后端、前端、数据库、分布式、算法、项目经验等主题组织题目。
- 允许 AI 生成的问题映射到主题。
- 支持用户按主题练习。
- 根据面试复盘中的薄弱点推荐练习主题。
- 增加面试 Skill 配置：岗位方向、考察范围、难度分布、题型比例、绑定知识库。
- 出题时结合 Skill 配置、简历分析、历史题目和 RAG 检索结果。

### 验收标准

- 用户可以查看主题分组。
- 用户可以按主题练题。
- 面试薄弱点可以映射到推荐练习主题。

---

## Phase 11：可靠性与任务管理

目标：让耗时 AI 和文档任务可观察、可恢复。

### 能力

增加任务状态模型：

```text
PENDING -> RUNNING -> SUCCESS
PENDING -> RUNNING -> FAILED
```

用于跟踪：

- 文档解析
- 简历分析
- 面试题生成
- Embedding 生成
- 报告生成

### 实现说明

- 保存错误信息和重试次数。
- 用户侧仍优先使用 SSE 展示进度。
- 只有当后台任务明显增多后，再考虑 Redis/Celery。

### 验收标准

- 长任务失败后不会留下不明确状态。
- 失败原因可以从数据库中诊断。
- 用户可以重试失败的分析或题目生成。

---

## Phase 12：语音面试

目标：在文本面试稳定后，增加可选语音输入/输出。

### 能力

- 浏览器录制回答音频。
- 语音转文字。
- 评估转写后的答案。
- 可选：合成面试官语音。

### 验收标准

- 文本面试仍然是基础链路。
- 语音模式不改变核心面试数据模型。
- 转写文本和答案一起保存。

---

## Phase 13：部署与运维

目标：让项目可以稳定本地部署和云端部署。

### 能力

- Docker Compose 编排 backend、frontend、PostgreSQL、可选 Redis。
- Docker 快速部署：新增 `.env.example`、`docker-compose.yml`、后端 Dockerfile、前端 Dockerfile/Nginx 配置和一条命令启动文档。
- 环境变量文档。
- Alembic 迁移流程文档。
- 基础健康检查。
- Demo 简历和面试种子数据。

### 验收标准

- 新开发者可以按文档启动系统。
- 数据库可以通过迁移初始化。
- 前后端访问地址清楚。

---

## 立即下一步

Phase 8 面试复盘报告已完成，Phase 9 知识库与 RAG 基础闭环也已跑通。Phase 9B 已补齐文档下载、删除和基础统计；Phase 9C 已接入 pgvector/Embedding、查询改写和关键词 + 向量 RRF 混合检索。当前下一步进入向量化任务状态、重试/重新向量化入口和轻量问答统计。

推荐实现顺序：

1. Phase 9B：知识库管理补齐，文档下载、删除和基础统计已完成；后续继续补分类/标签、重新解析/重新向量化入口。
2. Phase 9C：检索质量升级，Embedding、pgvector 和查询改写已接入；后续补相似度阈值调参、命中解释和批量回填状态。
3. Phase 10：Skill 驱动出题，建立面试方向、主题树、难度分布和历史题去重。
4. Phase 11：任务与可靠性，把简历分析、题目生成、报告生成、文档解析、向量化变成可观察任务。
5. Phase 13A：Docker 快速部署，先补本地一键启动的 Docker Compose，再扩展云端部署说明。

### 下一步建议起点

1. 后端补 `DELETE /api/knowledge-documents/{document_id}` 和 `GET /api/knowledge-documents/{document_id}/download`，删除时同步清理本地文件和 chunks。
2. 前端启用知识库管理表格里的下载、删除按钮，并在操作后刷新统计卡。
3. 知识库列表补分类字段、分类筛选和分类更新；先用 `knowledge_bases.description` 之外的独立字段，避免语义混用。
4. 设计重新解析/重新向量化状态模型，先记录 `failed`、错误原因、重试次数、embedding 维度和最后向量化时间，再接后台任务。
5. 把复盘报告里的薄弱点跳转到知识库检索，并记录命中率用于后续测评。

## 开发原则

- MVP 保持窄范围：文本面试优先，3 到 5 题，单用户，本地 PostgreSQL。
- AI 结果必须先持久化，再认为流程完成。
- 核心面试闭环稳定前，不做复杂登录权限系统。
- Prompt 统一维护在 `backend/app/modules/ai/prompts.py`。
- 前端按 API、types、page、components、styles 拆分。
- 优先保证数据模型清晰，不追求过早抽象。
- 每个阶段实现前必须明确接口、数据表、前端入口和验收标准。

## 2026-07-05 知识库计划同步

参考 `Snailclimb/interview-guide` 的知识库模块后，Phase 9 后续按五条能力线推进：

1. 文档智能处理：已支持 PDF、DOCX、TXT、Markdown 上传、解析和分块；下一步补异步向量化任务状态。
2. RAG 检索增强：已从 PostgreSQL/本地关键词 TopK 升级为查询改写 + pgvector 语义检索 + JSON 向量兜底 + 关键词检索，并用 RRF 融合排序；下一步补相似度阈值、命中解释和向量化任务状态。
3. 流式响应交互：简历分析已有 SSE；RAG 问答已增加 SSE 打字机式输出；问答助手前端已改为左右气泡对话布局，SSE token 会持续更新同一条 AI 消息；当 AI 流式调用失败并进入本地摘要兜底时，后端也会把兜底答案拆成多个 token 事件输出，避免回答一次性整段落地；下一步补异常重试展示和代理环境下的流式回归验证。
4. 智能问答对话：当前有本地对话历史、资料勾选、用户/AI 双气泡、来源片段展示和历史回放；已补服务端会话持久化和消息回放接口；下一步补置顶、多知识库关联、Markdown 展示和虚拟列表。
5. 知识库运维：当前有上传、搜索、筛选和统计页面；下一步补下载、重新向量化、分类管理、提问/访问统计持久化。

本次已完成：RAG 命中资料后优先通过 AI 结合知识片段生成面试复习式回答，不再把原始片段、片段编号和参考来源清单直接拼进回答正文；问答助手前端已切到 SSE 流式输出，并进一步改为左右气泡对话布局，支持用户消息、AI 流式消息、生成中状态、命中状态、最多 3 条来源片段和本地历史回放；Markdown 上传入口已补全 `.md/.markdown` 和常见 Markdown MIME；模型不可用时仍保留本地摘要兜底。后端已修复兜底路径只返回一个大 token 的问题：本地摘要兜底、无 AI 流式客户端和 AI 返回大块文本时都会切分成多个 SSE token，并在流式路由上补充 `Cache-Control: no-cache` 与 `X-Accel-Buffering: no`，降低代理缓冲导致一次性显示的概率。后端运行态已确认 `/api/rag/chat/stream` 注册并可通过 Vite 代理访问；前端已通过 `pnpm.cmd run typecheck`、`pnpm.cmd run build` 和浏览器交互验证。全量 lint 仍受其他历史文件的 `react-hooks/set-state-in-effect` 等问题阻塞，本次改动文件 `src/pages/AssistantPage.tsx` 单独 lint 通过。

## 2026-07-06 知识库管理模块对比更新

参考对象：

- GitHub 仓库：`https://github.com/Snailclimb/interview-guide/tree/master`
- 重点模块：`app/src/main/java/interview/guide/modules/knowledgebase`

### 对方知识库管理模块的主要能力

- 文档库管理：支持知识库列表、详情、删除、下载、搜索和统计。
- 分类体系：支持分类列表、分类筛选和上传时绑定分类。
- 文档处理：上传后解析、分块、向量化，并暴露向量化状态筛选。
- RAG 查询：支持普通查询和流式查询。
- 运维动作：支持重新向量化、根据状态批量筛选和统计查看。
- 工程集成：技术栈中包含 Spring AI、pgvector、Redis Stream、Tika、WebSocket，说明它更偏完整内容平台和异步任务平台。

### 我们当前已有能力

- 知识库创建、列表。
- PDF、DOCX、TXT、Markdown 上传。
- 文档解析、Markdown 清洗、分块。
- 文档列表、搜索、按知识库筛选、排序。
- 查询改写 + pgvector 语义检索 + 关键词检索的 RRF 混合排序，并保留本地 JSON 向量兜底。
- 普通 RAG 问答和 SSE 流式 RAG 问答。
- RAG 流式兜底路径已拆分 token 输出；模型不可用或流式客户端异常时，前端仍能看到渐进式回答，而不是最后一次性整段显示。
- RAG 会话和消息持久化。
- 问答助手支持知识库选择、文档范围选择、左右气泡、来源依据、复制/反馈按钮和本地历史操作。

### 当前差距

| 能力 | 当前状态 | 处理方式 |
| --- | --- | --- |
| 文档下载 | 前端按钮存在但禁用，后端暂无下载接口 | Phase 9B 优先实现 |
| 文档删除 | 前端按钮存在但禁用，后端暂无删除接口；删除知识库时本地文件也需要同步清理 | Phase 9B 优先实现 |
| 分类字段 | 当前用知识库本身做粗粒度分类，没有文档级分类字段 | Phase 9B 实现文档级分类或标签 |
| 统计 | 之前总提问/总访问为硬编码 0；本次已先改成真实文档总数、切片总数 | 已做低风险优化，提问统计后续持久化 |
| 向量化状态 | 已写入 embedding 和 pgvector 向量，但还没有独立状态、错误原因、重试次数 | Phase 9B/9C 继续设计任务状态 |
| 重新向量化 | 当前没有入口 | embedding 已接入，下一步补单文档重新向量化和批量回填 |
| 检索质量 | 已接入查询改写、pgvector 语义检索、关键词检索和 RRF 融合 | 后续补阈值调参、命中解释和测评集 |
| 问答统计 | 当前没有保存提问次数、访问次数、命中率 | Phase 9B 加轻量统计表 |
| 批量操作 | 当前没有批量删除、批量重试、批量向量化 | 收益中等，放到管理能力稳定后 |
| 多用户/权限 | 当前单用户本地工具，没有权限模型 | 棘手且暂不重要，后置 |

### 本次可直接优化

- 已把知识库管理页顶部两个硬编码为 0 的统计卡改成真实数据：
  - `文档总数`：来自当前加载的文档列表。
  - `切片总数`：来自各文档 `chunk_count` 汇总。
- 已修复 RAG 问答本地兜底流式输出：`stream_chat_with_knowledge_base` 会把兜底答案和大块 token 切成多个 SSE `token` 事件，并保留最终 `done` 事件用于持久化结果回填。

### 棘手项记录

- pgvector/Embedding：本地 PostgreSQL 18 已安装 `vector` 扩展，已新增 `document_chunks.embedding_vector` 并完成现有 chunk 回填；仍需补任务状态、失败重试、重新向量化入口和生产部署脚本。
- 异步任务：文档解析、Embedding、重试和批量处理最好统一进任务模型，否则后续会分散在多个模块里。
- 删除清理：不仅要删数据库记录，还要删本地存储文件、chunks、可能的 embedding 和相关问答引用，需要先明确引用保留策略。

### 暂不优先的优化

- 访问次数统计：没有真实访问事件定义前容易变成装饰数据。
- 批量管理：当前文档量不大，单文档操作更符合 MVP。
- 多用户权限：现在仍是本地单用户面试准备工具，权限系统会拖慢核心闭环。

### 下一步执行计划

1. 文档删除和下载：已完成。新增 `GET /api/knowledge-documents/{document_id}/download`、`DELETE /api/knowledge-documents/{document_id}`，前端表格下载/删除按钮已启用，删除会同步清理本地文件和数据库 chunks。
2. pgvector/Embedding 检索升级：已完成。新增 `document_chunks.embedding_vector`，上传时生成 embedding，问答时做查询改写、pgvector 语义检索、JSON 向量兜底、关键词检索和 RRF 融合；现有 126 个 chunk 已回填。
3. 流式输出体验：已修复本地兜底只输出一个大 token 的问题；下一步用浏览器和代理环境补充手工回归，确认 Redis 教程知识库问答会逐步刷新同一条 AI 气泡。
4. 再做文档分类/标签：让上传、筛选、列表展示都能围绕分类工作。
5. 补轻量问答统计：保存知识库提问次数、命中次数、最近提问时间，替代临时 UI 统计。
6. 设计向量化任务状态：记录 pending/running/succeeded/failed、错误原因、重试次数、embedding 维度和最后向量化时间，并提供重新向量化入口。

## 2026-07-08 项目计划同步

本次围绕知识库 RAG 问答继续收敛，重点从“能检索”推进到“切片可信、页面同步、回答可用”。

### 已完成

- Redis 教程资料已从 Gitee `mood6666/introduction-to-redis` 合并为单个 Markdown 文档：`docs/redis-tutorial/Redis入门教程-合并版.md`，包含大纲、第一章到第十二章和附录。
- 修复混合型 Markdown 教程的 RAG 切片策略：当文档里既有问句标题又有普通章节标题时，不再因为命中 QA 模式而丢失非问句章节；`缓存穿透是什么？` 已能命中 `7.1 缓存穿透` 的问题描述和解决方案片段。
- 重建现有知识库切片：2 个已解析文档重建为 456 个 chunk，其中 `Redis入门教程-合并版.md` 重建为 170 个 chunk。
- 问答助手右侧知识库/文档范围同步已补请求过期保护和切换清空逻辑，避免上传、删除、切换知识库后显示旧文档列表。
- 知识库管理页统计已改为真实知识库数、文档数、切片数；文档所属知识库展示口径已统一，不再把“分类”误认为文件分类字段。
- 问答助手消息区已支持随流式回答自动滚动到底部，避免长回答生成时滚动条停留在旧位置。
- 已补回归测试覆盖混合 Markdown 文档切片；后端 `python -m unittest discover -s tests` 通过 57 个测试，前端 `pnpm.cmd run typecheck` 和 `pnpm.cmd run build` 均通过。

### 当前状态

- Phase 9 知识库与 RAG 基础闭环已经可用：上传、解析、切片、Embedding/pgvector、RRF 混合检索、SSE 问答、来源片段、会话持久化、文档下载/删除和基础统计均已落地。
- 当前重点不再是“能否回答”，而是继续提升 RAG 运维能力和检索质量可观测性。

### 下一步优先级

1. 向量化任务状态：记录 pending/running/succeeded/failed、错误原因、重试次数、embedding 维度和最后向量化时间。
2. 重新解析/重新向量化入口：支持单文档重建、失败重试和后续批量回填。
3. 问答统计持久化：保存知识库提问次数、命中次数、最近提问时间和命中率。
4. 文档分类/标签：给上传、筛选、列表展示补独立分类字段，避免复用知识库名称或 description。
5. RAG 质量评估：沉淀典型问题集，调优关键词、向量阈值和 RRF 排序，输出命中解释。

## 2026-07-09 项目计划同步

本次继续把知识库从“能用”推进到“可维护、可观察”，并补了问答生成时的即时反馈。

### 已完成

- 文档向量化状态已落库：新增 `embedding_status`、错误原因、重试次数、向量维度和最后向量化时间，前端列表可区分“向量完成 / 待向量化 / 向量失败”。
- 上传流程已改为解析和向量化分层记录：解析成功但向量化失败时，文档仍可保留为已解析状态，方便后续重试和排查。
- 新增单文档重新向量化入口：后端提供 `POST /api/knowledge-documents/{document_id}/reindex`，前端表格已接入重试按钮。
- 问答助手生成中状态已增强：首次等待回答时显示动态 loading，流式回答过程中保留 inline 动态点，减少“页面没反应”的感觉。
- 已补知识库服务测试覆盖上传向量成功、向量失败和重新向量化重建场景。

### 当前状态

- 本地 MVP 的知识库核心闭环已经比较完整：上传、解析、切片、向量化、状态展示、失败重试、RAG 检索、流式回答和来源片段都已经串起来。
- 下一步不需要急着拆分前后端仓库；当前阶段前后端放在一个仓库更方便本地开发、统一计划文档、统一提交和部署配置。

### 下一步优先级

1. 先做本地回归测试：重点验证上传新资料、向量失败重试、Redis 教程问答、长回答流式 loading 和浏览器刷新后的历史记录。
2. 补问答统计持久化：保存知识库提问次数、命中次数、最近提问时间和命中率，替换临时统计口径。
3. 做文档分类/标签：让上传、筛选和问答范围选择可以按技术栈或面试方向组织资料。
4. 准备部署上线：等本地验证稳定后，再整理 `.env` 示例、数据库迁移步骤、生产启动命令和部署说明。
