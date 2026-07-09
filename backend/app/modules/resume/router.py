from fastapi import APIRouter, File, UploadFile, Depends, Response
from sqlalchemy.orm import Session

from app.common.response import success
from app.core.database import get_db
from app.modules.resume.service import delete_resume, list_resumes, save_resume, get_resume
from app.modules.resume.analyzer import trigger_resume_analysis, get_resume_analysis
from app.modules.resume.report import (
    build_content_disposition,
    build_resume_analysis_report_filename,
    export_resume_analysis_report_pdf,
)
from app.modules.resume.models import Resume, ResumeAnalysis

router = APIRouter()


@router.get("")
async def get_resumes(db: Session = Depends(get_db)):
    resumes = list_resumes(db)
    return success([resume.model_dump(mode="json") for resume in resumes])


@router.get("/{resume_id}")
async def get_resume_detail(resume_id: str, db: Session = Depends(get_db)):
    resume_data = get_resume(db, resume_id)
    return success(resume_data)


@router.post("")
async def upload_resume(file: UploadFile = File(...), db: Session = Depends(get_db)):
    resume = await save_resume(db, file)
    return success(resume.model_dump(mode="json"), message="uploaded")


@router.delete("/{resume_id}")
async def remove_resume(resume_id: str, db: Session = Depends(get_db)):
    delete_resume(db, resume_id)
    return success(message="deleted")


@router.post("/{resume_id}/analyze")
async def analyze_resume(resume_id: str, db: Session = Depends(get_db)):
    analysis_data = trigger_resume_analysis(db, resume_id)
    return success(analysis_data, message="analysis complete")


@router.post("/{resume_id}/analyze/stream", summary="Stream resume analysis")
def analyze_resume_stream(resume_id: str, db: Session = Depends(get_db)):
    """
    Stream the AI analysis process using SSE.
    """
    from fastapi.responses import StreamingResponse
    from app.modules.resume.analyzer import trigger_resume_analysis_stream
    
    return StreamingResponse(
        trigger_resume_analysis_stream(db, resume_id),
        media_type="text/event-stream"
    )


@router.get("/{resume_id}/analysis")
async def get_analysis(resume_id: str, db: Session = Depends(get_db)):
    analysis_data = get_resume_analysis(db, resume_id)
    return success(analysis_data)


@router.get("/{resume_id}/analysis/report.pdf")
async def download_analysis_report(resume_id: str, db: Session = Depends(get_db)):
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
