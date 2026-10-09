import hashlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.common.utils import safe_file_name
from app.core.config import settings
from app.modules.resume.models import Resume, ResumeAnalysis
from app.modules.resume.parser import parse_resume_file, validate_document_content
from app.modules.resume.schemas import ResumeOut, ResumeUploadOut

ALLOWED_EXTENSIONS = {".pdf", ".doc", ".docx", ".txt"}


def list_resumes(db: Session) -> list[ResumeOut]:
    resumes = db.query(Resume).order_by(Resume.created_at.desc()).all()
    resume_ids = [resume.id for resume in resumes]
    scores_by_resume_id = _get_latest_analysis_scores(db, resume_ids)
    errors_by_resume_id = _get_analysis_errors(db, [resume.id for resume in resumes if resume.status == "failed"])

    return [
        resume_to_out(resume, scores_by_resume_id.get(resume.id), errors_by_resume_id.get(resume.id))
        for resume in resumes
    ]


def resume_to_out(resume: Resume, overall_score: int | None = None, analysis_error: str | None = None) -> ResumeOut:
    return ResumeOut(
        id=resume.id,
        file_name=resume.file_name,
        file_path=resume.file_path,
        file_size=resume.file_size,
        status=resume.status,
        created_at=resume.created_at,
        overall_score=overall_score,
        analysis_attempts=resume.analysis_attempts or 0,
        analysis_error=analysis_error,
    )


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


def save_resume(db: Session, file_name: str, content: bytes) -> ResumeUploadOut:
    """Store and parse the resume. A parsed resume is queued; the caller schedules the analysis."""
    original_name = Path(file_name or "").name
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

    if len(content) > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size must not exceed {settings.max_upload_size_mb}MB",
        )
    try:
        validate_document_content(content, extension)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    file_hash = hashlib.sha256(content).hexdigest()
    existing = (
        db.query(Resume)
        .filter(Resume.file_hash == file_hash)
        .order_by(Resume.created_at.asc())
        .first()
    )
    if existing:
        scores = _get_latest_analysis_scores(db, [existing.id])
        return ResumeUploadOut(resume=resume_to_out(existing, scores.get(existing.id)), duplicate=True)

    resume_id = str(uuid4())
    safe_name = safe_file_name(original_name, "resume")
    stored_name = f"{resume_id}-{safe_name}"
    storage_dir = settings.resume_storage_dir
    storage_dir.mkdir(parents=True, exist_ok=True)

    file_path = storage_dir / stored_name
    file_path.write_bytes(content)

    # A file that cannot be read is rejected outright instead of leaving a broken record behind.
    try:
        extracted_text = parse_resume_file(str(file_path), extension)
    except Exception as exc:
        file_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"简历解析失败：{exc}",
        ) from exc
    if not extracted_text.strip():
        file_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="没有从文件中提取到文字，可能是扫描件或图片，请上传可复制文字的简历",
        )

    now = datetime.now(timezone.utc)
    db_resume = Resume(
        id=resume_id,
        file_name=original_name,
        file_path=str(file_path.relative_to(settings.project_root)),
        file_size=len(content),
        file_hash=file_hash,
        content_text=extracted_text,
        status="queued",
        analysis_attempts=0,
        created_at=now,
        updated_at=now,
    )
    db.add(db_resume)
    db.commit()
    db.refresh(db_resume)
    return ResumeUploadOut(resume=resume_to_out(db_resume), duplicate=False)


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


def _get_analysis_errors(db: Session, resume_ids: list[str]) -> dict[str, str]:
    if not resume_ids:
        return {}
    analyses = (
        db.query(ResumeAnalysis)
        .filter(ResumeAnalysis.resume_id.in_(resume_ids), ResumeAnalysis.error_message.isnot(None))
        .all()
    )
    return {analysis.resume_id: analysis.error_message for analysis in analyses}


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
