from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.common.response import success
from app.core.database import get_db
from app.modules.interview.models import InterviewReport, InterviewSession
from app.modules.interview.report import (
    build_interview_report_filename,
    export_interview_report_pdf,
)
from app.modules.interview.schemas import InterviewAnswerCreate, InterviewCreate, InterviewQuestionCreate
from app.modules.interview.service import (
    add_interview_questions,
    create_interview_session,
    evaluate_interview_answer,
    finish_interview_session,
    generate_interview_questions,
    get_interview_messages,
    get_interview_report,
    get_interview_session,
    list_interview_sessions,
    list_interview_skills,
    preview_stage_plan,
    submit_interview_answer,
)
from app.modules.resume.report import build_content_disposition

router = APIRouter()


@router.post("")
def create_interview(payload: InterviewCreate, db: Session = Depends(get_db)):
    session = create_interview_session(db, payload)
    return success(session.model_dump(mode="json"), message="created")


@router.get("")
def get_interviews(db: Session = Depends(get_db)):
    sessions = list_interview_sessions(db)
    return success([session.model_dump(mode="json") for session in sessions])


@router.get("/skills")
def get_skills():
    return success([skill.model_dump(mode="json") for skill in list_interview_skills()])


@router.get("/stage-plan")
def get_stage_plan(
    duration_minutes: int = Query(ge=10, le=90),
    follow_up_count: int = Query(default=0, ge=0, le=3),
    skill_id: str | None = None,
    has_resume: bool = False,
    has_knowledge: bool = False,
):
    plan = preview_stage_plan(duration_minutes, follow_up_count, skill_id, has_resume, has_knowledge)
    return success([item.model_dump(mode="json") for item in plan])


@router.get("/{session_id}")
def get_interview_detail(session_id: str, db: Session = Depends(get_db)):
    session = get_interview_session(db, session_id)
    return success(session.model_dump(mode="json"))


@router.post("/{session_id}/questions")
def create_questions(
    session_id: str,
    questions: list[InterviewQuestionCreate],
    db: Session = Depends(get_db),
):
    created_questions = add_interview_questions(db, session_id, questions)
    return success([question.model_dump(mode="json") for question in created_questions], message="created")


@router.post("/{session_id}/questions/generate")
def generate_questions(session_id: str, db: Session = Depends(get_db)):
    created_questions = generate_interview_questions(db, session_id)
    return success([question.model_dump(mode="json") for question in created_questions], message="generated")


@router.post("/{session_id}/answers")
def create_answer(
    session_id: str,
    payload: InterviewAnswerCreate,
    db: Session = Depends(get_db),
):
    answer = submit_interview_answer(db, session_id, payload)
    return success(answer.model_dump(mode="json"), message="created")


@router.post("/{session_id}/answers/evaluate")
def evaluate_answer(
    session_id: str,
    payload: InterviewAnswerCreate,
    db: Session = Depends(get_db),
):
    answer = evaluate_interview_answer(db, session_id, payload)
    return success(answer.model_dump(mode="json"), message="evaluated")


@router.get("/{session_id}/messages")
def get_messages(session_id: str, db: Session = Depends(get_db)):
    return success(get_interview_messages(db, session_id))


@router.get("/{session_id}/report")
def get_report(session_id: str, db: Session = Depends(get_db)):
    report = get_interview_report(db, session_id)
    return success(report.model_dump(mode="json"))


@router.get("/{session_id}/report.pdf")
def download_report(session_id: str, db: Session = Depends(get_db)):
    pdf_bytes = export_interview_report_pdf(db, session_id)
    session = db.query(InterviewSession).filter(InterviewSession.id == session_id).first()
    report = db.query(InterviewReport).filter(InterviewReport.session_id == session_id).first()
    filename = build_interview_report_filename(session, report) if session else "interview-review-report.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": build_content_disposition(filename)},
    )


@router.post("/{session_id}/finish")
def finish_interview(session_id: str, db: Session = Depends(get_db)):
    session = finish_interview_session(db, session_id)
    return success(session.model_dump(mode="json"), message="finished")
