from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel

# queued: waiting for the background analysis; parsed: parsed but never queued (analysis started manually).
ResumeStatus = Literal["uploaded", "parsing", "parsed", "queued", "analyzing", "analyzed", "failed"]

class ResumeOut(BaseModel):
    id: str
    file_name: str
    file_path: str
    file_size: int
    status: ResumeStatus
    created_at: datetime
    overall_score: Optional[int] = None
    analysis_attempts: int = 0
    analysis_error: Optional[str] = None


class ResumeUploadOut(BaseModel):
    resume: ResumeOut
    # True when a resume with identical content already exists; that resume is returned instead.
    duplicate: bool = False
