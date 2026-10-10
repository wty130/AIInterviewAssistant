import logging
import threading

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from sqlalchemy.orm import Session

from app.common.response import success
from app.core.database import SessionLocal, get_db
from app.modules.interview.report import build_interview_report_filename
from app.modules.interview.reporting import (
    export_interview_report_pdf,
    get_interview_report,
    list_unfinished_report_session_ids,
    queue_interview_report,
    queue_report_if_finished,
    regenerate_interview_report,
    run_interview_report,
)
from app.modules.interview.schemas import InterviewAnswerCreate, InterviewCreate, InterviewQuestionCreate
from app.modules.interview.service import (
    add_interview_questions,
    create_interview_session,
    evaluate_interview_answer,
    finish_interview_session,
    generate_interview_questions,
    get_interview_messages,
    get_interview_session,
    list_interview_sessions,
    list_interview_skills,
    preview_stage_plan,
    restart_interview_session,
    submit_interview_answer,
)
from app.modules.resume.report import build_content_disposition

router = APIRouter()
logger = logging.getLogger(__name__)


def resume_unfinished_reports() -> None:
    """Re-run report evaluations left queued or interrupted by a restart, in a background thread."""

    def run() -> None:
        db = SessionLocal()
        try:
            session_ids = list_unfinished_report_session_ids(db)
        finally:
            db.close()
        if session_ids:
            logger.info("Resuming %d interview report(s)", len(session_ids))
        for session_id in session_ids:
            run_interview_report(session_id)

    threading.Thread(target=run, name="interview-report-recovery", daemon=True).start()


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
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    answer = submit_interview_answer(db, session_id, payload)
    if queue_report_if_finished(db, session_id):
        background_tasks.add_task(run_interview_report, session_id)
    return success(answer.model_dump(mode="json"), message="created")


@router.post("/{session_id}/answers/evaluate")
def evaluate_answer(
    session_id: str,
    payload: InterviewAnswerCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    answer = evaluate_interview_answer(db, session_id, payload)
    if queue_report_if_finished(db, session_id):
        background_tasks.add_task(run_interview_report, session_id)
    return success(answer.model_dump(mode="json"), message="evaluated")


@router.get("/{session_id}/messages")
def get_messages(session_id: str, db: Session = Depends(get_db)):
    return success(get_interview_messages(db, session_id))


@router.get("/{session_id}/report")
def get_report(session_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    report, queued = get_interview_report(db, session_id)
    if queued:
        background_tasks.add_task(run_interview_report, session_id)
    return success(report.model_dump(mode="json"))


@router.post("/{session_id}/report/regenerate")
def regenerate_report(session_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    report, queued = regenerate_interview_report(db, session_id)
    if queued:
        background_tasks.add_task(run_interview_report, session_id)
    return success(report.model_dump(mode="json"), message="queued")


@router.get("/{session_id}/report.pdf")
def download_report(session_id: str, db: Session = Depends(get_db)):
    pdf_bytes, session, report = export_interview_report_pdf(db, session_id)
    filename = build_interview_report_filename(session, report)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": build_content_disposition(filename)},
    )


@router.post("/{session_id}/restart")
def restart_interview(session_id: str, db: Session = Depends(get_db)):
    session = restart_interview_session(db, session_id)
    return success(session.model_dump(mode="json"), message="created")


@router.post("/{session_id}/finish")
def finish_interview(session_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    session = finish_interview_session(db, session_id)
    if queue_interview_report(db, session_id)[1]:
        background_tasks.add_task(run_interview_report, session_id)
    return success(session.model_dump(mode="json"), message="finished")
