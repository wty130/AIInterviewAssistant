import re
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.resume.schemas import ResumeOut
from app.modules.resume.models import Resume, ResumeAnalysis
from app.modules.resume.parser import parse_resume_file

ALLOWED_EXTENSIONS = {".pdf", ".doc", ".docx", ".txt"}


def list_resumes(db: Session) -> list[ResumeOut]:
    resumes = db.query(Resume).order_by(Resume.created_at.desc()).all()
    resume_ids = [resume.id for resume in resumes]
    scores_by_resume_id = _get_latest_analysis_scores(db, resume_ids)

    return [
        ResumeOut(
            id=r.id,
            file_name=r.file_name,
            file_path=r.file_path,
            file_size=r.file_size,
            status=r.status,
            created_at=r.created_at,
            overall_score=scores_by_resume_id.get(r.id),
        )
        for r in resumes
    ]


def get_resume(db: Session, resume_id: str) -> dict:
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if not resume:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found",
        )
    return {
        "id": resume.id,
        "file_name": resume.file_name,
        "file_path": resume.file_path,
        "file_size": resume.file_size,
        "content_text": resume.content_text,
        "status": resume.status,
        "created_at": resume.created_at.isoformat() if resume.created_at else None,
        "updated_at": resume.updated_at.isoformat() if resume.updated_at else None,
    }


def delete_resume(db: Session, resume_id: str) -> None:
    resume = db.query(Resume).filter(Resume.id == resume_id).first()

    if not resume:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found",
        )

    _delete_resume_file(resume.file_path)
    db.delete(resume)
    db.commit()


async def save_resume(db: Session, file: UploadFile) -> ResumeOut:
    original_name = Path(file.filename or "").name
    extension = Path(original_name).suffix.lower()

    if not original_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing file name",
        )

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF, DOC, DOCX and TXT files are supported",
        )

    content = await file.read()
    if len(content) > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size must not exceed {settings.max_upload_size_mb}MB",
        )

    resume_id = str(uuid4())
    safe_name = _safe_file_name(original_name)
    stored_name = f"{resume_id}-{safe_name}"
    storage_dir = settings.resume_storage_dir
    storage_dir.mkdir(parents=True, exist_ok=True)

    file_path = storage_dir / stored_name
    file_path.write_bytes(content)

    relative_path = str(file_path.relative_to(settings.project_root))

    # Initialize DB record
    db_resume = Resume(
        id=resume_id,
        file_name=original_name,
        file_path=relative_path,
        file_size=len(content),
        file_hash=hashlib.sha256(content).hexdigest(),
        status="uploaded",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(db_resume)
    db.commit()
    db.refresh(db_resume)

    # Attempt to parse document text
    try:
        db_resume.status = "parsing"
        db.commit()
        
        extracted_text = parse_resume_file(str(file_path), extension)
        db_resume.content_text = extracted_text
        db_resume.status = "parsed"
    except Exception as e:
        print(f"Failed to parse resume {resume_id}: {e}")
        db_resume.status = "failed"
        
    db_resume.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(db_resume)

    return ResumeOut(
        id=db_resume.id,
        file_name=db_resume.file_name,
        file_path=db_resume.file_path,
        file_size=db_resume.file_size,
        status=db_resume.status,
        created_at=db_resume.created_at,
        overall_score=None,
    )


def _get_latest_analysis_scores(db: Session, resume_ids: list[str]) -> dict[str, int]:
    if not resume_ids:
        return {}

    analyses = (
        db.query(ResumeAnalysis)
        .filter(
            ResumeAnalysis.resume_id.in_(resume_ids),
            ResumeAnalysis.overall_score.isnot(None),
            ResumeAnalysis.error_message.is_(None),
        )
        .order_by(ResumeAnalysis.resume_id.asc(), ResumeAnalysis.created_at.desc())
        .all()
    )

    scores: dict[str, int] = {}
    for analysis in analyses:
        if analysis.resume_id not in scores:
            scores[analysis.resume_id] = analysis.overall_score
    return scores


def _delete_resume_file(file_path: str) -> None:
    if not isinstance(file_path, str) or not file_path:
        return

    storage_root = settings.storage_dir.resolve()
    absolute_path = (settings.project_root / file_path).resolve()

    if not absolute_path.is_relative_to(storage_root):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Stored file path is invalid",
        )

    if absolute_path.exists() and absolute_path.is_file():
        absolute_path.unlink()


def _safe_file_name(file_name: str) -> str:
    safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", file_name).strip()
    return safe_name or "resume"
