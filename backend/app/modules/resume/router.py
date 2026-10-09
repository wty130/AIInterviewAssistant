import logging
import threading

from fastapi import APIRouter, BackgroundTasks, Depends, File, Response, UploadFile
from sqlalchemy.orm import Session

from app.common.response import success
from app.core.database import SessionLocal, get_db
from app.modules.resume.analyzer import (
    get_resume_analysis,
    list_unfinished_resume_ids,
    queue_resume_analysis,
    run_resume_analysis,
)
from app.modules.resume.models import Resume, ResumeAnalysis
from app.modules.resume.report import (
    build_content_disposition,
    build_resume_analysis_report_filename,
    export_resume_analysis_report_pdf,
)
from app.modules.resume.service import delete_resume, get_resume, list_resumes, save_resume

router = APIRouter()
logger = logging.getLogger(__name__)


def resume_unfinished_analyses() -> None:
    """Re-run analyses left queued or interrupted by a restart, in a background thread."""

    def run() -> None:
        db = SessionLocal()
        try:
            resume_ids = list_unfinished_resume_ids(db)
        finally:
            db.close()
        if resume_ids:
            logger.info("Resuming analysis for %d resume(s)", len(resume_ids))
        for resume_id in resume_ids:
            run_resume_analysis(resume_id)

    threading.Thread(target=run, name="resume-analysis-recovery", daemon=True).start()


@router.get("")
def get_resumes(db: Session = Depends(get_db)):
    resumes = list_resumes(db)
    return success([resume.model_dump(mode="json") for resume in resumes])


@router.get("/{resume_id}")
def get_resume_detail(resume_id: str, db: Session = Depends(get_db)):
    resume_data = get_resume(db, resume_id)
    return success(resume_data)


@router.post("")
def upload_resume(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    result = save_resume(db, file.filename or "", file.file.read())
    if not result.duplicate:
        background_tasks.add_task(run_resume_analysis, result.resume.id)
    return success(result.model_dump(mode="json"), message="duplicate" if result.duplicate else "uploaded")


@router.delete("/{resume_id}")
def remove_resume(resume_id: str, db: Session = Depends(get_db)):
    delete_resume(db, resume_id)
    return success(message="deleted")


@router.post("/{resume_id}/analyze")
def analyze_resume(resume_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    resume = queue_resume_analysis(db, resume_id)
    background_tasks.add_task(run_resume_analysis, resume.id)
    return success(resume.model_dump(mode="json"), message="queued")


@router.get("/{resume_id}/analysis")
def get_analysis(resume_id: str, db: Session = Depends(get_db)):
    analysis_data = get_resume_analysis(db, resume_id)
    return success(analysis_data)


@router.get("/{resume_id}/analysis/report.pdf")
def download_analysis_report(resume_id: str, db: Session = Depends(get_db)):
    pdf_bytes = export_resume_analysis_report_pdf(db, resume_id)
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    analysis = (
        db.query(ResumeAnalysis)
        .filter(ResumeAnalysis.resume_id == resume_id)
        .order_by(ResumeAnalysis.created_at.desc())
        .first()
    )
    filename = build_resume_analysis_report_filename(resume, analysis) if resume and analysis else "resume-analysis-report.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": build_content_disposition(filename)},
    )
