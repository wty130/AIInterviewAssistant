from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=1000)


class KnowledgeBaseOut(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    document_count: int = 0
    chunk_count: int = 0
    created_at: datetime
    updated_at: datetime


class KnowledgeDocumentOut(BaseModel):
    id: str
    knowledge_base_id: str
    file_name: str
    file_path: str
    file_size: int
    status: str
    embedding_status: str = "pending"
    embedding_error: Optional[str] = None
    embedding_retry_count: int = 0
    embedding_dimension: Optional[int] = None
    last_embedded_at: Optional[datetime] = None
    chunk_count: int = 0
    created_at: datetime
    updated_at: datetime


class DocumentChunkOut(BaseModel):
    id: str
    document_id: str
    chunk_index: int
    content: str
    metadata_json: Optional[Any] = None
    created_at: datetime


class RagChatCreate(BaseModel):
    knowledge_base_id: str
    conversation_id: Optional[str] = None
    question: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=4, ge=1, le=8)
    document_ids: list[str] = Field(default_factory=list)


class RagSourceOut(BaseModel):
    document_id: str
    document_name: str
    chunk_id: str
    chunk_index: int
    snippet: str
    knowledge_base_id: Optional[str] = None
    knowledge_base_name: Optional[str] = None
    chunk_type: Optional[str] = None
    score: Optional[float] = None
    question: Optional[str] = None


class RagAnswerSection(BaseModel):
    heading: str
    bullets: list[str] = Field(default_factory=list)


class RagAnswerJson(BaseModel):
    title: str
    summary: Optional[str] = None
    sections: list[RagAnswerSection] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)


class RagChatOut(BaseModel):
    conversation_id: str
    knowledge_base_id: str
    question: str
    answer: str
    answer_json: Optional[RagAnswerJson] = None
    has_evidence: bool
    degraded: bool = False
    answer_source: str = "local_fallback"
    error_type: Optional[str] = None
    sources: list[RagSourceOut] = Field(default_factory=list)


class RagMessageOut(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    sources: list[RagSourceOut] = Field(default_factory=list)
    created_at: datetime
