from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.common.response import success
from app.core.database import get_db
from app.modules.ai.client import (
    chat_text,
    chat_text_stream,
    embed_texts,
    expand_rag_chunk_queries,
    rewrite_rag_queries,
)
from app.modules.resume.report import build_content_disposition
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
    reindex_knowledge_document,
    stream_chat_with_knowledge_base,
    upload_knowledge_document,
)
from app.modules.knowledge.vector_store import get_vector_store

router = APIRouter()


@router.post("/knowledge-bases")
async def create_base(payload: KnowledgeBaseCreate, db: Session = Depends(get_db)):
    knowledge_base = create_knowledge_base(db, payload)
    return success(knowledge_base.model_dump(mode="json"), message="created")


@router.get("/knowledge-bases")
async def get_bases(db: Session = Depends(get_db)):
    bases = list_knowledge_bases(db)
    return success([base.model_dump(mode="json") for base in bases])


@router.post("/knowledge-bases/{knowledge_base_id}/documents")
async def upload_document(
    knowledge_base_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    document = await upload_knowledge_document(
        db,
        knowledge_base_id,
        file,
        embed_texts=embed_texts,
        # expand_chunk_queries 已禁用：该功能对每个 chunk 单独调用 AI 生成扩展查询，
        # 导致上传耗时与 chunk 数量成正比（百个 chunk 的文档需要数百次 AI 请求）。
        # 如需启用，请在后台异步任务中处理，不要在上传接口的同步流程中调用。
        expand_chunk_queries=None,
        vector_store=get_vector_store(),
    )
    return success(document.model_dump(mode="json"), message="uploaded")


@router.get("/knowledge-bases/{knowledge_base_id}/documents")
async def get_documents(knowledge_base_id: str, db: Session = Depends(get_db)):
    documents = list_knowledge_base_documents(db, knowledge_base_id)
    return success([document.model_dump(mode="json") for document in documents])


@router.get("/knowledge-documents/{document_id}/chunks")
async def get_chunks(document_id: str, db: Session = Depends(get_db)):
    chunks = list_document_chunks(db, document_id)
    return success([chunk.model_dump(mode="json") for chunk in chunks])


@router.get("/knowledge-documents/{document_id}/download")
async def download_document(document_id: str, db: Session = Depends(get_db)):
    download = get_knowledge_document_download(db, document_id)
    return FileResponse(
        path=download.file_path,
        filename=download.file_name,
        media_type="application/octet-stream",
        headers={"Content-Disposition": build_content_disposition(download.file_name)},
    )


@router.delete("/knowledge-documents/{document_id}")
async def remove_document(document_id: str, db: Session = Depends(get_db)):
    delete_knowledge_document(db, document_id, vector_store=get_vector_store())
    return success(message="deleted")


@router.post("/knowledge-documents/{document_id}/reindex")
async def reindex_document(document_id: str, db: Session = Depends(get_db)):
    document = reindex_knowledge_document(
        db,
        document_id,
        embed_texts=embed_texts,
        expand_chunk_queries=None,
        vector_store=get_vector_store(),
    )
    return success(document.model_dump(mode="json"), message="reindexed")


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
