import logging
import threading

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.common.response import success
from app.core.database import SessionLocal, get_db
from app.modules.ai.client import (
    chat_text,
    chat_text_stream,
    embed_texts,
    expand_rag_chunk_queries,
    rewrite_rag_queries,
)
from app.modules.resume.report import build_content_disposition
from app.modules.knowledge.schemas import KnowledgeBaseUpdate, RagChatCreate
from app.modules.knowledge.service import (
    chat_with_knowledge_base,
    delete_knowledge_base,
    get_knowledge_base_download,
    list_knowledge_base_categories,
    list_knowledge_base_chunks,
    list_knowledge_bases,
    list_rag_conversation_messages,
    list_unfinished_knowledge_base_ids,
    reindex_knowledge_base,
    run_knowledge_base_processing,
    stream_chat_with_knowledge_base,
    update_knowledge_base,
    upload_knowledge_base,
)
from app.modules.knowledge.vector_store import get_vector_store

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/knowledge-bases")
async def get_bases(db: Session = Depends(get_db)):
    bases = list_knowledge_bases(db)
    return success([base.model_dump(mode="json") for base in bases])


@router.get("/knowledge-bases/categories")
async def get_categories(db: Session = Depends(get_db)):
    return success(list_knowledge_base_categories(db))


def schedule_processing(background_tasks: BackgroundTasks, knowledge_base_id: str) -> None:
    background_tasks.add_task(
        run_knowledge_base_processing,
        knowledge_base_id,
        embed_texts=embed_texts,
        # expand_chunk_queries 已禁用：该功能对每个 chunk 单独调用 AI 生成扩展查询，
        # 处理耗时与 chunk 数量成正比（百个 chunk 的文档需要数百次 AI 请求）。
        expand_chunk_queries=None,
        vector_store=get_vector_store(),
    )


def resume_unfinished_processing() -> None:
    """Re-run knowledge bases left half-processed by a restart, in a background thread."""

    def run() -> None:
        db = SessionLocal()
        try:
            knowledge_base_ids = list_unfinished_knowledge_base_ids(db)
        finally:
            db.close()
        if knowledge_base_ids:
            logger.info("Resuming processing for %d knowledge base(s)", len(knowledge_base_ids))
        for knowledge_base_id in knowledge_base_ids:
            run_knowledge_base_processing(
                knowledge_base_id,
                embed_texts=embed_texts,
                expand_chunk_queries=None,
                vector_store=get_vector_store(),
            )

    threading.Thread(target=run, name="knowledge-base-recovery", daemon=True).start()


@router.post("/knowledge-bases/upload")
async def upload_base(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    category: str | None = Form(default=None),
    db: Session = Depends(get_db),
):
    result = await upload_knowledge_base(db, file, name=name, category=category)
    if not result.duplicate:
        schedule_processing(background_tasks, result.knowledge_base.id)
    return success(result.model_dump(mode="json"), message="duplicate" if result.duplicate else "uploaded")


@router.patch("/knowledge-bases/{knowledge_base_id}")
async def update_base(knowledge_base_id: str, payload: KnowledgeBaseUpdate, db: Session = Depends(get_db)):
    knowledge_base = update_knowledge_base(db, knowledge_base_id, payload)
    return success(knowledge_base.model_dump(mode="json"), message="updated")


@router.get("/knowledge-bases/{knowledge_base_id}/chunks")
async def get_chunks(knowledge_base_id: str, db: Session = Depends(get_db)):
    chunks = list_knowledge_base_chunks(db, knowledge_base_id)
    return success([chunk.model_dump(mode="json") for chunk in chunks])


@router.get("/knowledge-bases/{knowledge_base_id}/download")
async def download_base(knowledge_base_id: str, db: Session = Depends(get_db)):
    download = get_knowledge_base_download(db, knowledge_base_id)
    return FileResponse(
        path=download.file_path,
        filename=download.file_name,
        media_type="application/octet-stream",
        headers={"Content-Disposition": build_content_disposition(download.file_name)},
    )


@router.delete("/knowledge-bases/{knowledge_base_id}")
async def remove_base(knowledge_base_id: str, db: Session = Depends(get_db)):
    delete_knowledge_base(db, knowledge_base_id, vector_store=get_vector_store())
    return success(message="deleted")


@router.post("/knowledge-bases/{knowledge_base_id}/reindex")
async def reindex_base(knowledge_base_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    knowledge_base = reindex_knowledge_base(db, knowledge_base_id)
    schedule_processing(background_tasks, knowledge_base.id)
    return success(knowledge_base.model_dump(mode="json"), message="queued")


@router.post("/rag/chat")
async def rag_chat(payload: RagChatCreate, db: Session = Depends(get_db)):
    result = chat_with_knowledge_base(
        db,
        payload,
        ai_chat=chat_text,
        embed_texts=embed_texts,
        rewrite_queries=rewrite_rag_queries,
        vector_store=get_vector_store(),
    )
    return success(result.model_dump(mode="json"))


@router.post("/rag/chat/stream")
async def rag_chat_stream(payload: RagChatCreate, db: Session = Depends(get_db)):
    return StreamingResponse(
        stream_chat_with_knowledge_base(
            db,
            payload,
            ai_chat_stream=chat_text_stream,
            embed_texts=embed_texts,
            rewrite_queries=rewrite_rag_queries,
            vector_store=get_vector_store(),
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/rag/chat/{conversation_id}/messages")
async def rag_chat_messages(conversation_id: str, db: Session = Depends(get_db)):
    messages = list_rag_conversation_messages(db, conversation_id)
    return success([message.model_dump(mode="json") for message in messages])
