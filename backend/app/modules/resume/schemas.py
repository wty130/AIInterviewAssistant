from datetime import datetime
from typing import Literal, Optional, Any

from pydantic import BaseModel

ResumeStatus = Literal["uploaded", "parsing", "parsed", "analyzing", "analyzed", "failed"]

class ResumeOut(BaseModel):
    id: str
    file_name: str
    file_path: str
    file_size: int
    status: ResumeStatus
    created_at: datetime
    overall_score: Optional[int] = None

class ResumeAnalysisOut(BaseModel):
    id: str
    resume_id: str
    overall_score: Optional[int] = None
    result_json: Optional[Any] = None
    error_message: Optional[str] = None
    created_at: datetime
