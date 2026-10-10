"""Interview reports: evaluated in the background once an interview is finished.

The report row tracks the job: pending -> running -> ready | failed. Answers are scored by the
unified evaluation engine, the scores are written back to the answers, and the report JSON and a
cached PDF are produced from them.
"""

import logging
import threading
from statistics import mean

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.ai.client import chat_json
from app.modules.interview.evaluation import DEGRADED_FEEDBACK, InterviewEvaluation, QaRecord, evaluate_interview
from app.modules.interview.models import InterviewReport, InterviewSession
from app.modules.interview.report import build_interview_report_pdf
from app.modules.interview.rubric import ALL_DIMENSIONS
from app.modules.interview.schemas import CategoryScoreOut, InterviewQuestionReviewOut, InterviewReportOut
from app.modules.interview.service import (
    _build_resume_context_for_interview,
    _get_latest_answers_by_question,
    _get_session_or_404,
    _normalize_rubric_scores,
    _rubric_for_question,
    _string_list,
    _sync_sessions_progress,
    _unique_strings,
)
from app.modules.interview.stages import UNSCORED_STAGES
from app.modules.resume.models import Resume, ResumeAnalysis

logger = logging.getLogger(__name__)

REPORT_VERSION = 3
UNFINISHED_REPORT_STATUSES = ("pending", "running")
FOLLOW_UP_CATEGORY_SUFFIX = " · 追问"
RESUME_CONTEXT_MAX_CHARS = 1500
# One evaluation at a time keeps model usage predictable and avoids two jobs writing the same answers.
_report_lock = threading.Lock()


def get_interview_report(db: Session, session_id: str) -> tuple[InterviewReportOut, bool]:
    """The report in its current state; the second value says a new evaluation job must be scheduled."""
    session = _get_session_or_404(db, session_id)
    _sync_sessions_progress(db, [session])
    if session.status != "finished":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Interview report is only available after the session is finished",
        )
    report = _get_report(db, session.id)
    if report:
        return _report_to_out(report), False
    return queue_interview_report(db, session.id)


def queue_interview_report(db: Session, session_id: str, force: bool = False) -> tuple[InterviewReportOut, bool]:
    """Mark the report for (re)evaluation; the caller schedules run_interview_report when the second value is True."""
    report = _get_report(db, session_id)
    if report and report.status in UNFINISHED_REPORT_STATUSES:
        return _report_to_out(report), False
    if report and not force:
        return _report_to_out(report), False

    if report is None:
        report = InterviewReport(session_id=session_id, report_json={})
        db.add(report)
    report.status = "pending"
    report.error_message = None
    db.commit()
    db.refresh(report)
    _report_pdf_path(session_id).unlink(missing_ok=True)
    return _report_to_out(report), True


def regenerate_interview_report(db: Session, session_id: str) -> tuple[InterviewReportOut, bool]:
    session = _get_session_or_404(db, session_id)
    if session.status != "finished":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="面试结束后才能生成报告")
    return queue_interview_report(db, session.id, force=True)


def queue_report_if_finished(db: Session, session_id: str) -> bool:
    """After an answer: start the report once the last question is answered."""
    session = _get_session_or_404(db, session_id)
    if session.status != "finished":
        return False
    return queue_interview_report(db, session.id)[1]


def process_interview_report(db: Session, session_id: str, ai_chat=None) -> None:
    ai_chat = ai_chat or chat_json
    report = _get_report(db, session_id)
    if report is None or report.status not in UNFINISHED_REPORT_STATUSES:
        # Already handled by another run.
        return
    session = db.query(InterviewSession).filter(InterviewSession.id == session_id).first()
    if session is None:
        return

    report.status = "running"
    db.commit()
    try:
        report_json = _evaluate_session(db, session, ai_chat)
    except Exception as exc:
        logger.exception("Interview report for session %s failed", session_id)
        db.rollback()
        report.status = "failed"
        report.error_message = str(exc)[:500]
        db.commit()
        return

    report.report_json = report_json
    report.overall_score = report_json["overallScore"]
    report.status = "ready"
    report.error_message = None
    session.overall_score = report_json["overallScore"]
    session.summary = report_json["summary"]
    db.commit()
    db.refresh(report)

    try:
        _write_report_pdf(session, report)
    except Exception:
        # The download builds the PDF on demand if the cached copy is missing.
        logger.exception("Caching the PDF report for session %s failed", session_id)


def run_interview_report(session_id: str) -> None:
    """Background entry point with its own session."""
    from app.core.database import SessionLocal

    with _report_lock:
        db = SessionLocal()
        try:
            process_interview_report(db, session_id)
        except Exception:
            logger.exception("Unexpected error while building interview report %s", session_id)
        finally:
            db.close()


def list_unfinished_report_session_ids(db: Session) -> list[str]:
    """Reports queued or interrupted (e.g. by a server restart)."""
    rows = (
        db.query(InterviewReport.session_id)
        .filter(InterviewReport.status.in_(UNFINISHED_REPORT_STATUSES))
        .order_by(InterviewReport.updated_at.asc())
        .all()
    )
    return [row[0] for row in rows]


def export_interview_report_pdf(db: Session, session_id: str) -> tuple[bytes, InterviewSession, InterviewReport]:
    session = _get_session_or_404(db, session_id)
    report = _get_report(db, session.id)
    if report is None or report.status != "ready":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="复盘报告还在生成中，请稍后再导出")
    path = _report_pdf_path(session.id)
    if not path.exists():
        _write_report_pdf(session, report)
    return path.read_bytes(), session, report


def _evaluate_session(db: Session, session: InterviewSession, ai_chat) -> dict:
    latest_answers = _get_latest_answers_by_question(session)
    questions_by_id = {question.id: question for question in session.questions}
    records = [
        QaRecord(
            index=question.sort_order,
            question=question.question,
            answer_text=latest_answers[question.id].answer_text,
            category=_base_category(question.category),
            rubric=_rubric_for_question(session, question),
            reference_points=tuple(str(point) for point in (question.reference_points_json or []) if str(point).strip()),
            parent_index=(
                questions_by_id[question.parent_question_id].sort_order
                if question.parent_question_id in questions_by_id
                else None
            ),
        )
        for question in session.questions
        if question.id in latest_answers and question.stage not in UNSCORED_STAGES
    ]
    evaluation = evaluate_interview(records, ai_chat, context=_evaluation_context(db, session)) if records else None

    # Scores live on the answers too, so the session view and later reports see the same numbers.
    for question in session.questions:
        answer = latest_answers.get(question.id)
        result = evaluation.questions.get(question.sort_order) if evaluation and answer else None
        if result is None:
            continue
        answer.score = result.score
        answer.rubric_scores_json = result.rubric_scores
        answer.feedback = result.feedback or (DEGRADED_FEEDBACK if result.degraded else None)
        answer.strengths_json = result.strengths
        answer.weaknesses_json = result.weaknesses
    db.flush()
    return _build_report_json(session, latest_answers, evaluation)


def _evaluation_context(db: Session, session: InterviewSession) -> str:
    lines = [f"目标岗位：{session.target_role}；难度：{session.difficulty}"]
    if session.resume_id:
        resume = db.query(Resume).filter(Resume.id == session.resume_id).first()
        analysis = (
            db.query(ResumeAnalysis)
            .filter(ResumeAnalysis.resume_id == session.resume_id)
            .order_by(ResumeAnalysis.created_at.desc())
            .first()
        )
        if resume:
            analysis_json = (analysis.result_json if analysis else None) or {}
            summary = _build_resume_context_for_interview(resume.content_text or "", analysis_json)
            lines.append(f"候选人简历摘要：{summary[:RESUME_CONTEXT_MAX_CHARS]}")
    return "\n".join(lines)


def _build_report_json(session: InterviewSession, latest_answers: dict, evaluation: InterviewEvaluation | None) -> dict:
    reviews = []
    for question in session.questions:
        answer = latest_answers.get(question.id)
        if not answer:
            continue
        result = evaluation.questions.get(question.sort_order) if evaluation else None
        reviews.append(
            {
                "questionId": question.id,
                "isFollowUp": question.parent_question_id is not None,
                "question": question.question,
                "answerText": answer.answer_text,
                "category": question.category,
                "stage": question.stage,
                "score": answer.score,
                "feedback": answer.feedback,
                "strengths": _string_list(answer.strengths_json),
                "weaknesses": _string_list(answer.weaknesses_json),
                "rubricScores": _normalize_rubric_scores(answer.rubric_scores_json or {}),
                "referenceAnswer": result.reference_answer if result else "",
                "keyPoints": result.key_points if result else [],
                "degraded": bool(result and result.degraded),
                "unscored": question.stage in UNSCORED_STAGES,
            }
        )

    scored = [review for review in reviews if isinstance(review["score"], int)]
    overall_score = round(mean(review["score"] for review in scored)) if scored else None
    rubric_totals: dict[str, list[int]] = {}
    category_totals: dict[str, list[int]] = {}
    for review in scored:
        for key, score in review["rubricScores"].items():
            rubric_totals.setdefault(key, []).append(score)
        category_totals.setdefault(_base_category(review["category"]), []).append(review["score"])
    rubric_averages = {key: round(mean(scores)) for key, scores in rubric_totals.items()}

    strengths = evaluation.strengths if evaluation else []
    weaknesses = evaluation.weaknesses if evaluation else []
    practice_topics = (evaluation.practice_topics if evaluation else []) or _build_practice_topics(weaknesses, rubric_averages)
    overall_feedback = evaluation.overall_feedback if evaluation else ""
    return {
        "version": REPORT_VERSION,
        "overallScore": overall_score,
        "answeredCount": len(reviews),
        "questionCount": len(session.questions),
        "degradedCount": sum(1 for review in reviews if review["degraded"]),
        "rubricAverages": rubric_averages,
        "categoryScores": [
            {"category": category, "score": round(mean(scores)), "count": len(scores)}
            for category, scores in category_totals.items()
        ],
        "overallFeedback": overall_feedback,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "practiceTopics": practice_topics,
        "questionReviews": reviews,
        "summary": _build_report_summary(overall_score, len(scored), practice_topics),
    }


def _base_category(category: str) -> str:
    """Follow-ups are counted under their main question's category."""
    return category.removesuffix(FOLLOW_UP_CATEGORY_SUFFIX)


def _build_practice_topics(weaknesses: list[str], rubric_averages: dict[str, int]) -> list[str]:
    topics = [
        ALL_DIMENSIONS[key].practice_topic
        for key, average in rubric_averages.items()
        if key in ALL_DIMENSIONS and average < 75
    ]

    weakness_text = " ".join(weaknesses)
    keyword_topics = [
        ("量化", "量化结果"),
        ("指标", "量化结果"),
        ("压测", "验证方法"),
        ("验证", "验证方法"),
        ("技术", "技术原理与取舍分析"),
        ("结构", "STAR 结构化表达"),
    ]
    for keyword, topic in keyword_topics:
        if keyword in weakness_text:
            topics.append(topic)

    return _unique_strings(topics)[:6]


def _build_report_summary(overall_score: int | None, scored_count: int, practice_topics: list[str]) -> str:
    score_text = f"{overall_score} 分" if overall_score is not None else "暂无总分"
    if practice_topics:
        return f"本轮面试共评分 {scored_count} 题，平均表现为 {score_text}。后续优先练习：{'、'.join(practice_topics[:3])}。"
    return f"本轮面试共评分 {scored_count} 题，平均表现为 {score_text}。建议继续复盘逐题反馈并补充项目细节。"


def _get_report(db: Session, session_id: str) -> InterviewReport | None:
    return db.query(InterviewReport).filter(InterviewReport.session_id == session_id).first()


def _report_pdf_path(session_id: str):
    return settings.storage_dir / "interview_reports" / f"{session_id}.pdf"


def _write_report_pdf(session: InterviewSession, report: InterviewReport) -> None:
    path = _report_pdf_path(session.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(build_interview_report_pdf(session, _report_to_out(report).model_dump(mode="json")))


def _report_to_out(report: InterviewReport) -> InterviewReportOut:
    data = report.report_json or {}
    question_reviews = [
        InterviewQuestionReviewOut(
            question_id=str(item.get("questionId") or ""),
            is_follow_up=bool(item.get("isFollowUp")),
            question=str(item.get("question") or ""),
            answer_text=str(item.get("answerText") or ""),
            category=str(item.get("category") or ""),
            stage=item.get("stage"),
            score=item.get("score") if isinstance(item.get("score"), int) else None,
            feedback=item.get("feedback"),
            strengths=_string_list(item.get("strengths")),
            weaknesses=_string_list(item.get("weaknesses")),
            follow_up_question=item.get("followUpQuestion"),
            rubric_scores=_normalize_rubric_scores(item.get("rubricScores") or {}),
            reference_answer=str(item.get("referenceAnswer") or ""),
            key_points=_string_list(item.get("keyPoints")),
            degraded=bool(item.get("degraded")),
            unscored=bool(item.get("unscored")),
        )
        for item in data.get("questionReviews", [])
        if isinstance(item, dict)
    ]
    return InterviewReportOut(
        id=report.id,
        session_id=report.session_id,
        status=report.status,
        error=report.error_message,
        overall_score=data.get("overallScore") if isinstance(data.get("overallScore"), int) else report.overall_score,
        answered_count=int(data.get("answeredCount") or len(question_reviews)),
        question_count=int(data.get("questionCount") or len(question_reviews)),
        degraded_count=int(data.get("degradedCount") or 0),
        rubric_averages=_normalize_rubric_scores(data.get("rubricAverages") or {}),
        category_scores=[
            CategoryScoreOut(
                category=str(item.get("category") or ""),
                score=int(item.get("score") or 0),
                count=int(item.get("count") or 0),
            )
            for item in data.get("categoryScores", [])
            if isinstance(item, dict)
        ],
        overall_feedback=str(data.get("overallFeedback") or ""),
        strengths=_string_list(data.get("strengths")),
        weaknesses=_string_list(data.get("weaknesses")),
        follow_up_questions=_string_list(data.get("followUpQuestions")),
        practice_topics=_string_list(data.get("practiceTopics")),
        question_reviews=question_reviews,
        summary=str(data.get("summary") or ""),
        created_at=report.created_at,
        updated_at=report.updated_at,
    )
