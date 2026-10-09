import json
import logging
import threading
import time
from copy import deepcopy
from typing import Callable

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.common.utils import utc_now
from app.modules.ai.client import analyze_resume_text
from app.modules.resume.models import Resume, ResumeAnalysis
from app.modules.resume.schemas import ResumeOut
from app.modules.resume.service import resume_to_out

# A failed analysis is retried automatically; only after the last attempt is the resume marked failed.
ANALYSIS_MAX_ATTEMPTS = 3
ANALYSIS_RETRY_DELAYS_SECONDS = (5, 15)
UNFINISHED_STATUSES = ("queued", "analyzing")

logger = logging.getLogger(__name__)
# One analysis at a time keeps model usage predictable and avoids two jobs writing the same resume.
_analysis_lock = threading.Lock()

ResumeAnalyzer = Callable[[str], tuple[dict, dict | None]]


def queue_resume_analysis(db: Session, resume_id: str) -> ResumeOut:
    """Mark a parsed or failed resume for analysis; the caller schedules the background job."""
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if not resume:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found",
        )
    if resume.status not in ("parsed", "failed"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot analyze resume in '{resume.status}' status",
        )
    if not (resume.content_text or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Resume text content is empty. Please ensure it was parsed correctly.",
        )

    resume.status = "queued"
    resume.analysis_attempts = 0
    resume.updated_at = utc_now()
    db.commit()
    db.refresh(resume)
    return resume_to_out(resume)


def process_resume_analysis(
    db: Session,
    resume_id: str,
    analyze: ResumeAnalyzer = analyze_resume_text,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Analyze a queued resume, retrying failures; the outcome is recorded on the resume."""
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if resume is None or resume.status not in UNFINISHED_STATUSES:
        # Deleted, or already handled by another run.
        return

    analysis = db.query(ResumeAnalysis).filter(ResumeAnalysis.resume_id == resume_id).first()
    if not analysis:
        analysis = ResumeAnalysis(resume_id=resume_id)
        db.add(analysis)

    reusable_analysis = _find_reusable_analysis(db, resume)
    if reusable_analysis:
        _copy_analysis_result(analysis, reusable_analysis)
        resume.status = "analyzed"
        resume.updated_at = utc_now()
        db.commit()
        return

    for attempt in range(1, ANALYSIS_MAX_ATTEMPTS + 1):
        resume.status = "analyzing"
        resume.analysis_attempts = attempt
        resume.updated_at = utc_now()
        db.commit()
        try:
            result_dict, usage = analyze(resume.content_text or "")
            result_dict = _normalize_resume_analysis_result(result_dict)
        except Exception as exc:
            logger.warning("Resume %s analysis attempt %d/%d failed: %s", resume_id, attempt, ANALYSIS_MAX_ATTEMPTS, exc)
            analysis.error_message = str(exc)
            db.commit()
            if attempt < ANALYSIS_MAX_ATTEMPTS:
                sleep(ANALYSIS_RETRY_DELAYS_SECONDS[min(attempt - 1, len(ANALYSIS_RETRY_DELAYS_SECONDS) - 1)])
            continue

        analysis.result_json = result_dict
        analysis.raw_ai_result = json.dumps(result_dict, ensure_ascii=False)
        analysis.usage_json = usage
        analysis.overall_score = result_dict.get("overallScore")
        analysis.error_message = None
        analysis.created_at = utc_now()
        resume.status = "analyzed"
        resume.updated_at = utc_now()
        db.commit()
        return

    resume.status = "failed"
    resume.updated_at = utc_now()
    db.commit()


def run_resume_analysis(resume_id: str, analyze: ResumeAnalyzer = analyze_resume_text) -> None:
    """Background entry point with its own session."""
    from app.core.database import SessionLocal

    with _analysis_lock:
        db = SessionLocal()
        try:
            process_resume_analysis(db, resume_id, analyze=analyze)
        except Exception:
            logger.exception("Unexpected error while analyzing resume %s", resume_id)
        finally:
            db.close()


def list_unfinished_resume_ids(db: Session) -> list[str]:
    """Resumes whose analysis was queued or interrupted (e.g. by a server restart)."""
    rows = (
        db.query(Resume.id)
        .filter(Resume.status.in_(UNFINISHED_STATUSES))
        .order_by(Resume.created_at.asc())
        .all()
    )
    return [row[0] for row in rows]


def get_resume_analysis(db: Session, resume_id: str) -> dict:
    analysis = db.query(ResumeAnalysis).filter(ResumeAnalysis.resume_id == resume_id).first()
    if not analysis:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Analysis not found for this resume",
        )
    return get_resume_analysis_dict(analysis)

def get_resume_analysis_dict(analysis: ResumeAnalysis) -> dict:
    return {
        "id": analysis.id,
        "resume_id": analysis.resume_id,
        "overall_score": analysis.overall_score,
        "result_json": analysis.result_json,
        "usage_json": analysis.usage_json,
        "error_message": analysis.error_message,
        "created_at": analysis.created_at.isoformat() if analysis.created_at else None,
    }


def _find_reusable_analysis(db: Session, resume: Resume) -> ResumeAnalysis | None:
    if not resume.file_hash:
        return None

    return (
        db.query(ResumeAnalysis)
        .join(Resume, ResumeAnalysis.resume_id == Resume.id)
        .filter(
            Resume.file_hash == resume.file_hash,
            Resume.id != resume.id,
            Resume.status == "analyzed",
            ResumeAnalysis.result_json.isnot(None),
            ResumeAnalysis.error_message.is_(None),
        )
        .order_by(ResumeAnalysis.created_at.desc())
        .first()
    )


def _copy_analysis_result(target: ResumeAnalysis, source: ResumeAnalysis) -> None:
    target.result_json = deepcopy(source.result_json)
    target.raw_ai_result = source.raw_ai_result
    target.usage_json = deepcopy(source.usage_json)
    target.overall_score = source.overall_score
    target.error_message = None
    target.created_at = utc_now()


def _normalize_resume_analysis_result(result: dict) -> dict:
    if not isinstance(result, dict):
        return result

    normalized = dict(result)
    normalized.pop("interviewQuestions", None)

    if isinstance(normalized.get("dimensions"), list):
        normalized["dimensions"] = normalized["dimensions"][:4]
    if isinstance(normalized.get("strengths"), list):
        normalized["strengths"] = normalized["strengths"][:4]
    if isinstance(normalized.get("suggestions"), list):
        normalized["suggestions"] = [
            _trim_suggestion_detail(suggestion)
            for suggestion in normalized["suggestions"][:4]
        ]

    return normalized


def _trim_suggestion_detail(suggestion):
    if not isinstance(suggestion, dict):
        return suggestion

    trimmed = dict(suggestion)
    detail = trimmed.get("detail")
    if isinstance(detail, str) and len(detail) > 80:
        trimmed["detail"] = detail[:80]
    return trimmed
