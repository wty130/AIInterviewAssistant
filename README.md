# AI 智能面试辅助平台

这是一个适合边学边做的后端 + AI 项目。前端可以先用 AI 辅助生成，后端改为 **Python + FastAPI**，AI 模型预留 **豆包大模型** 接入位置，你后面自己补充 API Key、模型名和具体调用参数即可。

## 项目目标

系统提供三大核心功能：

1. 智能简历分析
   - 上传 PDF / DOCX / TXT 简历
   - 提取简历文本和结构化信息
   - AI 自动多维度评分
   - 输出改进建议、优势、风险点和优化表达

2. 模拟面试系统
   - 基于简历内容生成个性化面试题
   - 支持一问一答式模拟面试
   - 对用户回答进行评分、点评和追问
   - 保存面试记录和复盘报告

3. RAG 知识库问答
   - 上传技术文档构建私有知识库
   - 文档解析、切分、向量化入库
   - 基于向量检索召回相关文档片段
   - 调用豆包模型生成增强回答

## 推荐技术栈

- 后端框架：FastAPI
- Python 版本：Python 3.11+
- ASGI 服务：Uvicorn
- ORM：SQLAlchemy 2.x
- 数据校验：Pydantic v2
- 数据库迁移：Alembic
- 数据库：PostgreSQL + pgvector
- 缓存 / 异步任务：Redis
- 后台任务：Celery / Dramatiq / FastAPI BackgroundTasks
- 文件存储：本地存储起步，后期可换 MinIO / RustFS / S3
- 文档解析：pypdf、python-docx、unstructured
- 向量检索：pgvector
- AI 模型：豆包大模型
- 接口方式：REST + SSE

## 推荐目录结构

```text
xm/
  backend/
    app/
      main.py
      core/
        config.py
        database.py
        security.py
      common/
        response.py
        exceptions.py
      modules/
        resume/
          router.py
          service.py
          models.py
          schemas.py
        interview/
          router.py
          service.py
          models.py
          schemas.py
        knowledge/
          router.py
          service.py
          models.py
          schemas.py
        rag/
          router.py
          service.py
          schemas.py
        ai/
          doubao_client.py
          prompts.py
        storage/
          local_storage.py
        tasks/
          worker.py
    alembic/
    tests/
    requirements.txt
    .env.example
    docker-compose.yml
```

## 学习与开发路线

### 阶段 0：FastAPI 基础工程

目标：先跑通一个干净的 Python 后端。

你需要完成：

- 创建 `backend` 目录
- 创建 Python 虚拟环境
- 安装 FastAPI、Uvicorn、Pydantic
- 创建 `app/main.py`
- 提供健康检查接口
- 配置 `.env`
- 整理统一响应格式和异常处理

核心接口：

```text
GET /api/health
```

验收标准：

- 执行 `uvicorn app.main:app --reload` 能启动服务
- 访问 `http://127.0.0.1:8000/docs` 能看到 Swagger 文档
- `GET /api/health` 返回正常

### 阶段 1：数据库与基础表

目标：让 FastAPI 连接 PostgreSQL，并能完成基础 CRUD。

你需要学习：

- SQLAlchemy 2.x
- Pydantic Schema
- Alembic 数据库迁移
- FastAPI 依赖注入
- Session 生命周期管理

先建这些表：

```text
resume
  id
  file_name
  file_path
  content_text
  status
  created_at
  updated_at

resume_analysis
  id
  resume_id
  overall_score
  result_json
  raw_ai_result
  created_at
```

验收标准：

- 能通过接口创建、查询简历记录
- 数据能落到 PostgreSQL
- Alembic 能生成和执行迁移

### 阶段 2：简历上传与文本解析

目标：先不接 AI，只把文件上传、保存、解析文本跑通。

核心接口：

```text
POST /api/resumes
GET  /api/resumes
GET  /api/resumes/{resume_id}
```

你需要学习：

- FastAPI `UploadFile`
- 文件保存
- PDF 文本解析
- DOCX 文本解析
- 长文本入库

推荐库：

```text
pypdf
python-docx
unstructured
```

验收标准：

- 可以上传简历文件
- 后端能解析出文本
- 数据库中能看到 `content_text`
- 前端可以展示简历列表和详情

### 阶段 3：封装豆包 AI 客户端

目标：先不要把 AI 调用散落在业务代码里，单独封装一个 `ai` 模块。

建议文件：

```text
backend/app/modules/ai/doubao_client.py
backend/app/modules/ai/prompts.py
```

建议封装：

```text
DoubaoClient.chat()
DoubaoClient.chat_json()
DoubaoClient.embedding()
```

你自己后续补充：

- 豆包 API Key
- Base URL
- Chat 模型名
- Embedding 模型名
- 请求头和参数

业务代码只关心：

```python
result = await doubao_client.chat_json(prompt)
```

不要在简历、面试、RAG 模块里直接拼底层 HTTP 请求。

验收标准：

- 可以单独调用豆包模型得到文本回复
- 可以要求模型返回 JSON
- AI 调用失败时有清晰错误信息

### 阶段 4：智能简历分析

目标：让 AI 根据简历文本输出结构化分析结果。

核心接口：

```text
POST /api/resumes/{resume_id}/analyze
GET  /api/resumes/{resume_id}/analysis
```

AI 输出建议：

```json
{
  "overallScore": 82,
  "dimensions": [
    {
      "name": "项目经历",
      "score": 80,
      "comment": "项目描述较完整，但缺少量化成果"
    }
  ],
  "strengths": ["技术栈清晰", "项目经验完整"],
  "weaknesses": ["成果数据不足"],
  "suggestions": ["为每个项目补充业务指标、性能指标或用户规模"]
}
```

你需要学习：

- Prompt 设计
- JSON 输出约束
- Pydantic 校验 AI 返回
- AI 结果落库
- 错误重试与兜底

验收标准：

- 上传简历后可以触发 AI 分析
- AI 返回结构化评分和建议
- 分析结果保存到数据库
- 前端可以展示评分、维度评价和改进建议

### 阶段 5：模拟面试题生成

目标：基于简历内容生成个性化问题。

核心接口：

```text
POST /api/interviews
GET  /api/interviews/{interview_id}
POST /api/interviews/{interview_id}/questions/generate
```

核心表：

```text
interview_session
  id
  resume_id
  target_role
  difficulty
  status
  created_at

interview_question
  id
  session_id
  question
  category
  difficulty
  reference_points_json
```

问题类型：

- 简历深挖题
- 项目架构题
- 技术基础题
- 场景设计题
- 行为面试题

验收标准：

- 选择简历和目标岗位
- 生成 8 到 12 道个性化面试题
- 每道题有考察点和参考方向

### 阶段 6：回答评估与追问

目标：实现真正的模拟面试流程。

核心接口：

```text
POST /api/interviews/{interview_id}/answers
GET  /api/interviews/{interview_id}/messages
GET  /api/interviews/{interview_id}/stream
```

核心表：

```text
interview_answer
  id
  question_id
  answer_text
  score
  feedback
  follow_up_question
  created_at
```

你需要学习：

- 面试上下文管理
- 答案评分 Prompt
- 追问生成
- SSE 流式输出
- 面试记录持久化

验收标准：

- 用户回答后，AI 能给出评分
- AI 能指出亮点和不足
- AI 能根据回答生成追问
- 面试过程可以完整回看

### 阶段 7：知识库文档上传

目标：实现 RAG 的前半段：文档入库。

核心接口：

```text
POST /api/knowledge-bases
GET  /api/knowledge-bases
POST /api/knowledge-bases/{kb_id}/documents
GET  /api/knowledge-bases/{kb_id}/documents
```

核心表：

```text
knowledge_base
  id
  name
  description
  created_at

knowledge_document
  id
  knowledge_base_id
  file_name
  file_path
  status
  created_at

document_chunk
  id
  document_id
  chunk_index
  content
  embedding vector
  metadata_json
```

你需要学习：

- 文档解析
- 文本切分
- Embedding 调用
- pgvector 字段
- 批量入库

验收标准：

- 上传技术文档
- 后端自动切成 chunk
- 每个 chunk 生成向量并保存到 pgvector

### 阶段 8：RAG 知识库问答

目标：实现“检索 + 生成”的知识库问答。

核心接口：

```text
POST /api/rag/chat
GET  /api/rag/chat/{conversation_id}/messages
```

RAG 流程：

```text
用户问题
  -> 生成问题向量
  -> pgvector 相似度检索 topK 文档片段
  -> 拼接上下文
  -> 调用豆包模型回答
  -> 返回答案和引用来源
  -> 保存问答记录
```

你需要学习：

- 相似度检索
- topK / score threshold
- 上下文拼接
- 限制模型胡编
- 引用来源返回

验收标准：

- 用户可以基于私有文档提问
- 回答会引用命中的文档片段
- 没有相关内容时，AI 明确说明知识库中没有依据

### 阶段 9：异步任务

目标：把耗时任务从接口请求中拆出来。

适合异步化的任务：

- 简历深度分析
- 文档解析
- 文档向量化
- 面试报告生成
- PDF 报告导出

起步建议：

- MVP 阶段先用 FastAPI `BackgroundTasks`
- 稳定后再引入 Celery / Dramatiq + Redis

任务状态：

```text
PENDING -> RUNNING -> SUCCESS
PENDING -> RUNNING -> FAILED
```

验收标准：

- 上传文档后立即返回任务 ID
- 前端可以查询任务状态
- 任务失败能保存错误原因

## 第一版 MVP

第一版不要做太大，建议只做这条闭环：

```text
上传简历
  -> 解析简历文本
  -> 豆包 AI 分析简历
  -> 生成 10 道面试题
  -> 用户回答
  -> AI 评分和追问
```

先不要做：

- 登录注册
- 多用户权限
- Redis Stream
- 完整 RAG
- PDF 报告导出
- 复杂对象存储

## 后端接口总览

```text
GET  /api/health

POST /api/resumes
GET  /api/resumes
GET  /api/resumes/{resume_id}
POST /api/resumes/{resume_id}/analyze
GET  /api/resumes/{resume_id}/analysis

POST /api/interviews
GET  /api/interviews/{interview_id}
POST /api/interviews/{interview_id}/questions/generate
POST /api/interviews/{interview_id}/answers
GET  /api/interviews/{interview_id}/messages

POST /api/knowledge-bases
GET  /api/knowledge-bases
POST /api/knowledge-bases/{kb_id}/documents
GET  /api/knowledge-bases/{kb_id}/documents

POST /api/rag/chat
```

## 每天学习节奏

建议每天做一个小闭环：

1. 学一个 FastAPI / Python 后端知识点
2. 写一个接口
3. 用 Swagger / Apifox 测试
4. 落库验证
5. 接一点点 AI 能力
6. 记录问题和下一步

这个项目不要一开始追求完整架构。最重要的是按业务链路一个个跑通：文件上传、文本解析、AI 调用、数据入库、前端展示、再逐步增加 RAG 和异步任务。

## 下一步建议

下一步先创建 FastAPI 后端基础工程，并完成：

- `GET /api/health`
- 统一响应结构
- 全局异常处理
- `.env` 配置读取
- PostgreSQL 连接
- 第一张 `resume` 表

