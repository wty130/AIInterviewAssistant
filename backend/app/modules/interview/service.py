from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.interview.models import InterviewAnswer, InterviewQuestion, InterviewReport, InterviewSession
from app.modules.interview.schemas import (
    InterviewAnswerCreate,
    InterviewAnswerOut,
    InterviewCreate,
    InterviewDetailOut,
    InterviewQuestionReviewOut,
    InterviewQuestionCreate,
    InterviewQuestionOut,
    InterviewReportOut,
    InterviewSessionOut,
)
from app.modules.ai.client import chat_json
from app.modules.ai.interview_prompts import (
    INTERVIEW_SYSTEM_PROMPT,
    build_answer_evaluation_prompt,
    build_interview_questions_prompt,
)
from app.modules.resume.models import Resume, ResumeAnalysis


def create_interview_session(db: Session, payload: InterviewCreate) -> InterviewSessionOut:
    resume = db.query(Resume).filter(Resume.id == payload.resume_id).first()
    if not resume:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found",
        )

    if resume.status != "analyzed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Resume must be analyzed before starting an interview",
        )

    session = InterviewSession(
        resume_id=payload.resume_id,
        target_role=payload.target_role,
        difficulty=payload.difficulty,
        question_count=payload.question_count,
        status="created",
        current_question_index=0,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return _session_to_out(session)


def list_interview_sessions(db: Session) -> list[InterviewSessionOut]:
    sessions = db.query(InterviewSession).order_by(InterviewSession.created_at.desc()).all()
    _sync_sessions_progress(db, sessions)
    return [_session_to_out(session) for session in sessions]


def get_interview_session(db: Session, session_id: str) -> InterviewDetailOut:
    session = db.query(InterviewSession).filter(InterviewSession.id == session_id).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Interview session not found",
        )
    _sync_sessions_progress(db, [session])

    return InterviewDetailOut(
        **_session_to_out(session).model_dump(),
        questions=[_question_to_out(question) for question in session.questions],
        answers=[_answer_to_out(answer) for answer in session.answers],
    )


def add_interview_questions(
    db: Session,
    session_id: str,
    questions: list[InterviewQuestionCreate],
) -> list[InterviewQuestionOut]:
    session = _get_session_or_404(db, session_id)

    created_questions = [
        InterviewQuestion(
            session_id=session.id,
            question=question.question,
            category=question.category,
            difficulty=question.difficulty,
            reference_points_json=question.reference_points_json,
            sort_order=question.sort_order,
        )
        for question in questions
    ]
    db.add_all(created_questions)
    session.status = "questioning"
    db.commit()

    for question in created_questions:
        db.refresh(question)

    return [_question_to_out(question) for question in created_questions]


def generate_interview_questions(db: Session, session_id: str, ai_chat=chat_json) -> list[InterviewQuestionOut]:
    session = _get_session_or_404(db, session_id)
    resume = _get_resume_or_404(db, session.resume_id)
    analysis = _get_latest_analysis_or_404(db, resume.id)
    existing_questions = [question.question for question in session.questions]
    resume_context = _build_resume_context_for_interview(resume.content_text or "", analysis.result_json or {})
    prompt = build_interview_questions_prompt(
        resume_text=resume_context,
        analysis_json=analysis.result_json or {},
        target_role=session.target_role,
        difficulty=session.difficulty,
        question_count=session.question_count,
        existing_questions=existing_questions,
    )

    try:
        result = ai_chat(INTERVIEW_SYSTEM_PROMPT, prompt)
    except Exception as exc:
        if _can_use_local_ai_fallback():
            return add_interview_questions(
                db,
                session_id,
                _build_local_interview_questions(session, resume, analysis, existing_questions),
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI question generation failed: {exc}",
        ) from exc

    raw_questions = result.get("questions")
    if not isinstance(raw_questions, list) or not raw_questions:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI question generation returned no questions",
        )

    question_payloads = [
        InterviewQuestionCreate(
            question=str(item.get("question", "")).strip(),
            category=str(item.get("category", "项目深挖")).strip() or "项目深挖",
            difficulty=str(item.get("difficulty", session.difficulty)).strip() or session.difficulty,
            reference_points_json=item.get("referencePoints") or item.get("reference_points") or [],
            sort_order=index,
        )
        for index, item in enumerate(raw_questions[: session.question_count])
        if isinstance(item, dict) and str(item.get("question", "")).strip()
    ]

    if not question_payloads:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI question generation returned invalid questions",
        )

    return add_interview_questions(db, session_id, question_payloads)


def submit_interview_answer(
    db: Session,
    session_id: str,
    payload: InterviewAnswerCreate,
) -> InterviewAnswerOut:
    session = _get_session_or_404(db, session_id)
    question = (
        db.query(InterviewQuestion)
        .filter(
            InterviewQuestion.id == payload.question_id,
            InterviewQuestion.session_id == session.id,
        )
        .first()
    )
    if not question:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Interview question not found",
        )

    answer = InterviewAnswer(
        session_id=session.id,
        question_id=question.id,
        answer_text=payload.answer_text,
    )
    db.add(answer)
    session.status = "answering"
    session.current_question_index = max(session.current_question_index, question.sort_order + 1)
    db.commit()
    db.refresh(answer)
    return _answer_to_out(answer)


def evaluate_interview_answer(
    db: Session,
    session_id: str,
    payload: InterviewAnswerCreate,
    ai_chat=chat_json,
) -> InterviewAnswerOut:
    session = _get_session_or_404(db, session_id)
    question = _get_question_or_404(db, session.id, payload.question_id)
    prompt = build_answer_evaluation_prompt(
        question=question.question,
        answer_text=payload.answer_text,
        reference_points=question.reference_points_json or [],
    )

    try:
        result = ai_chat(INTERVIEW_SYSTEM_PROMPT, prompt)
    except Exception as exc:
        if _can_use_local_ai_fallback():
            result = _build_local_answer_evaluation(question, payload.answer_text)
        else:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"AI answer evaluation failed: {exc}",
            ) from exc

    if not isinstance(result, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI answer evaluation returned invalid result",
        )

    score = result.get("score")
    rubric_scores = _normalize_rubric_scores(
        result.get("rubricScores") or result.get("rubric_scores_json") or {}
    )
    answer = InterviewAnswer(
        session_id=session.id,
        question_id=question.id,
        answer_text=payload.answer_text,
        score=int(score) if isinstance(score, int) or str(score).isdigit() else None,
        feedback=result.get("feedback"),
        rubric_scores_json=rubric_scores,
        strengths_json=result.get("strengths") or [],
        weaknesses_json=result.get("weaknesses") or [],
        follow_up_question=result.get("followUpQuestion") or result.get("follow_up_question"),
    )
    db.add(answer)
    db.flush()
    _sync_session_progress(session)
    db.commit()
    db.refresh(answer)
    return _answer_to_out(answer)


def get_interview_messages(db: Session, session_id: str) -> dict:
    session = _get_session_or_404(db, session_id)
    return {
        "questions": [_question_to_out(question).model_dump(mode="json") for question in session.questions],
        "answers": [_answer_to_out(answer).model_dump(mode="json") for answer in session.answers],
    }


def get_interview_report(db: Session, session_id: str) -> InterviewReportOut:
    session = _get_session_or_404(db, session_id)
    _sync_sessions_progress(db, [session])

    if session.status != "finished":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Interview report is only available after the session is finished",
        )

    report = (
        db.query(InterviewReport)
        .filter(InterviewReport.session_id == session.id)
        .first()
    )
    if report:
        return _report_to_out(report)

    report_json = _build_interview_report_json(session)
    report = InterviewReport(
        session_id=session.id,
        overall_score=report_json["overallScore"],
        report_json=report_json,
    )
    session.summary = report_json["summary"]
    db.add(report)
    db.commit()
    db.refresh(report)
    return _report_to_out(report)


def finish_interview_session(db: Session, session_id: str) -> InterviewSessionOut:
    session = _get_session_or_404(db, session_id)
    session.status = "finished"
    scored_answers = [answer.score for answer in session.answers if answer.score is not None]
    if scored_answers:
        session.overall_score = round(sum(scored_answers) / len(scored_answers))
    db.commit()
    db.refresh(session)
    return _session_to_out(session)


def _sync_sessions_progress(db: Session, sessions: list[InterviewSession]) -> None:
    has_changes = False
    for session in sessions:
        has_changes = _sync_session_progress(session) or has_changes
    if has_changes:
        db.commit()


def _sync_session_progress(session: InterviewSession) -> bool:
    answered_question_ids = {answer.question_id for answer in session.answers}
    generated_question_count = len(session.questions)
    answered_count = len(answered_question_ids)
    original_status = session.status
    original_question_index = session.current_question_index
    original_score = session.overall_score

    session.current_question_index = max(session.current_question_index, answered_count)

    if generated_question_count == 0:
        return (
            session.status != original_status
            or session.current_question_index != original_question_index
            or session.overall_score != original_score
        )

    if generated_question_count > 0 and answered_count >= generated_question_count:
        session.status = "finished"
        scored_answers = [answer.score for answer in session.answers if answer.score is not None]
        if scored_answers:
            session.overall_score = round(sum(scored_answers) / len(scored_answers))
        return (
            session.status != original_status
            or session.current_question_index != original_question_index
            or session.overall_score != original_score
        )

    if answered_count > 0:
        session.status = "answering"

    return (
        session.status != original_status
        or session.current_question_index != original_question_index
        or session.overall_score != original_score
    )


def _get_session_or_404(db: Session, session_id: str) -> InterviewSession:
    session = db.query(InterviewSession).filter(InterviewSession.id == session_id).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Interview session not found",
        )
    return session


def _get_resume_or_404(db: Session, resume_id: str) -> Resume:
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if not resume:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found",
        )
    return resume


def _get_latest_analysis_or_404(db: Session, resume_id: str) -> ResumeAnalysis:
    analysis = (
        db.query(ResumeAnalysis)
        .filter(ResumeAnalysis.resume_id == resume_id)
        .order_by(ResumeAnalysis.created_at.desc())
        .first()
    )
    if not analysis:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume analysis not found",
        )
    return analysis


def _get_question_or_404(db: Session, session_id: str, question_id: str) -> InterviewQuestion:
    question = (
        db.query(InterviewQuestion)
        .filter(
            InterviewQuestion.id == question_id,
            InterviewQuestion.session_id == session_id,
        )
        .first()
    )
    if not question:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Interview question not found",
        )
    return question


def _can_use_local_ai_fallback() -> bool:
    return settings.ai_local_fallback_enabled and settings.app_env.lower() in {"development", "local", "test"}


def _build_resume_context_for_interview(resume_text: str, analysis_json: dict) -> str:
    if isinstance(analysis_json, dict):
        parts = []
        summary = str(analysis_json.get("summary") or analysis_json.get("overallComment") or "").strip()
        if summary:
            parts.append(f"摘要：{summary}")

        dimensions = analysis_json.get("dimensions")
        if isinstance(dimensions, list) and dimensions:
            dimension_lines = []
            for item in dimensions[:4]:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                comment = str(item.get("comment") or "").strip()
                if name or comment:
                    dimension_lines.append(f"{name}：{comment}".strip("："))
            if dimension_lines:
                parts.append("关键维度：" + "；".join(dimension_lines))

        suggestions = analysis_json.get("suggestions")
        if isinstance(suggestions, list) and suggestions:
            suggestion_titles = [
                str(item.get("title") or item.get("detail") or "").strip()
                for item in suggestions[:4]
                if isinstance(item, dict) and str(item.get("title") or item.get("detail") or "").strip()
            ]
            if suggestion_titles:
                parts.append("重点改进：" + "；".join(suggestion_titles))

        if parts:
            return "\n".join(parts)

    return resume_text.strip()[:800]


def _build_local_interview_questions(
    session: InterviewSession,
    resume: Resume,
    analysis: ResumeAnalysis,
    existing_questions: list[str],
) -> list[InterviewQuestionCreate]:
    summary = ""
    if isinstance(analysis.result_json, dict):
        summary = str(analysis.result_json.get("summary") or analysis.result_json.get("overallComment") or "").strip()
    context = summary or (resume.content_text or "").strip()[:80] or "候选人的简历经历"

    templates = [
        (
            f"请结合简历，介绍一个最能体现你胜任{session.target_role}的项目，并说明你的核心职责。",
            "项目深挖",
            ["项目背景", "个人职责", "业务或技术结果"],
        ),
        (
            f"围绕你简历中的技术栈，说明一次关键技术选型或架构取舍，为什么适合{session.target_role}岗位？",
            "技术能力",
            ["技术选型", "取舍分析", "风险控制"],
        ),
        (
            "请描述一次你处理性能、稳定性或工程效率问题的经历，重点说明定位过程和最终效果。",
            "工程实践",
            ["问题定位", "优化方案", "量化结果"],
        ),
        (
            "如果让你重新设计简历中的一个项目，你会优先改进哪里？请说明原因和落地方案。",
            "工程判断",
            ["复盘能力", "改进优先级", "落地路径"],
        ),
        (
            "请讲一次你在项目协作中遇到分歧或不确定性的经历，你是如何推进决策的？",
            "行为面试",
            ["沟通方式", "决策依据", "结果复盘"],
        ),
    ]

    payloads: list[InterviewQuestionCreate] = []
    existing_set = set(existing_questions)
    for question, category, reference_points in templates:
        if question in existing_set:
            continue
        payloads.append(
            InterviewQuestionCreate(
                question=f"{question}（本地开发降级生成，参考：{context}）",
                category=category,
                difficulty=session.difficulty,
                reference_points_json=reference_points,
                sort_order=len(existing_questions) + len(payloads),
            )
        )
        if len(payloads) >= session.question_count:
            break

    return payloads


def _build_local_answer_evaluation(question: InterviewQuestion, answer_text: str) -> dict:
    answer_length = len(answer_text.strip())
    matched_points = [
        point
        for point in (question.reference_points_json or [])
        if isinstance(point, str) and point[:2] in answer_text
    ]
    relevance = min(90, 62 + len(matched_points) * 8)
    structure = 60 if answer_length < 40 else 74 if answer_length < 120 else 82
    technical_depth = 62 if answer_length < 80 else 76 if matched_points else 70
    project_specificity = 68 if answer_length < 80 else 82
    measurable_outcome = 72 if any(keyword in answer_text for keyword in ("指标", "提升", "降低", "%", "ms", "秒", "分钟", "用户", "QPS")) else 58
    rubric_scores = {
        "relevance": relevance,
        "structure": structure,
        "technicalDepth": technical_depth,
        "projectSpecificity": project_specificity,
        "measurableOutcome": measurable_outcome,
    }
    score = round(sum(rubric_scores.values()) / len(rubric_scores))

    return {
        "score": score,
        "feedback": "本地开发降级评分：已根据回答长度和考察点覆盖情况给出临时反馈。真实 AI 服务恢复后会提供更细的追问和评价。",
        "rubricScores": rubric_scores,
        "strengths": ["回答已覆盖问题本身", "可以进入后续面试流程验证数据闭环"],
        "weaknesses": ["建议补充更具体的项目背景、个人职责和量化结果"],
        "followUpQuestion": "请补充一个可量化的结果，说明这次工作最终带来了什么改进？",
    }


def _normalize_rubric_scores(raw_scores) -> dict:
    if not isinstance(raw_scores, dict):
        return {}

    key_map = {
        "relevance": "relevance",
        "structure": "structure",
        "technicalDepth": "technicalDepth",
        "technical_depth": "technicalDepth",
        "projectSpecificity": "projectSpecificity",
        "project_specificity": "projectSpecificity",
        "measurableOutcome": "measurableOutcome",
        "measurable_outcome": "measurableOutcome",
    }
    normalized = {}
    for raw_key, target_key in key_map.items():
        if raw_key not in raw_scores:
            continue
        score = _coerce_score(raw_scores[raw_key])
        if score is not None:
            normalized[target_key] = score
    return normalized


def _coerce_score(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return max(0, min(100, value))
    if isinstance(value, float):
        return max(0, min(100, round(value)))
    if isinstance(value, str) and value.strip().isdigit():
        return max(0, min(100, int(value.strip())))
    return None


def _build_interview_report_json(session: InterviewSession) -> dict:
    latest_answers = _get_latest_answers_by_question(session)
    question_reviews = []
    strengths = []
    weaknesses = []
    follow_up_questions = []
    rubric_totals: dict[str, list[int]] = {}

    for question in session.questions:
        answer = latest_answers.get(question.id)
        if not answer:
            continue

        answer_strengths = _string_list(answer.strengths_json)
        answer_weaknesses = _string_list(answer.weaknesses_json)
        rubric_scores = _normalize_rubric_scores(answer.rubric_scores_json or {})

        strengths.extend(answer_strengths)
        weaknesses.extend(answer_weaknesses)
        if answer.follow_up_question:
            follow_up_questions.append(answer.follow_up_question)

        for key, score in rubric_scores.items():
            rubric_totals.setdefault(key, []).append(score)

        question_reviews.append(
            {
                "questionId": question.id,
                "question": question.question,
                "answerText": answer.answer_text,
                "category": question.category,
                "score": answer.score,
                "feedback": answer.feedback,
                "strengths": answer_strengths,
                "weaknesses": answer_weaknesses,
                "followUpQuestion": answer.follow_up_question,
                "rubricScores": rubric_scores,
            }
        )

    scored_answers = [answer.score for answer in latest_answers.values() if answer.score is not None]
    overall_score = round(sum(scored_answers) / len(scored_answers)) if scored_answers else session.overall_score
    rubric_averages = {
        key: round(sum(scores) / len(scores))
        for key, scores in rubric_totals.items()
        if scores
    }
    unique_strengths = _unique_strings(strengths)
    unique_weaknesses = _unique_strings(weaknesses)
    practice_topics = _build_practice_topics(unique_weaknesses, rubric_averages)
    summary = _build_report_summary(overall_score, len(question_reviews), practice_topics)

    return {
        "overallScore": overall_score,
        "answeredCount": len(question_reviews),
        "questionCount": len(session.questions),
        "rubricAverages": rubric_averages,
        "strengths": unique_strengths,
        "weaknesses": unique_weaknesses,
        "followUpQuestions": _unique_strings(follow_up_questions),
        "practiceTopics": practice_topics,
        "questionReviews": question_reviews,
        "summary": summary,
    }


def _get_latest_answers_by_question(session: InterviewSession) -> dict[str, InterviewAnswer]:
    latest_answers = {}
    for answer in session.answers:
        latest_answers[answer.question_id] = answer
    return latest_answers


def _string_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _unique_strings(values: list[str]) -> list[str]:
    seen = set()
    result = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _build_practice_topics(weaknesses: list[str], rubric_averages: dict[str, int]) -> list[str]:
    topics = []
    rubric_topics = {
        "relevance": "审题与考察点覆盖",
        "structure": "STAR 结构化表达",
        "technicalDepth": "技术原理与取舍分析",
        "projectSpecificity": "项目细节与个人职责",
        "measurableOutcome": "量化结果",
    }
    for key, label in rubric_topics.items():
        if rubric_averages.get(key, 100) < 75:
            topics.append(label)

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


def _build_report_summary(overall_score: int | None, answered_count: int, practice_topics: list[str]) -> str:
    score_text = f"{overall_score} 分" if overall_score is not None else "暂无总分"
    if practice_topics:
        return f"本轮面试已完成 {answered_count} 题，平均表现为 {score_text}。后续优先练习：{'、'.join(practice_topics[:3])}。"
    return f"本轮面试已完成 {answered_count} 题，平均表现为 {score_text}。建议继续复盘逐题反馈并补充项目细节。"


def _session_to_out(session: InterviewSession) -> InterviewSessionOut:
    return InterviewSessionOut(
        id=session.id,
        resume_id=session.resume_id,
        target_role=session.target_role,
        difficulty=session.difficulty,
        question_count=session.question_count,
        status=session.status,
        current_question_index=session.current_question_index,
        overall_score=session.overall_score,
        summary=session.summary,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


def _question_to_out(question: InterviewQuestion) -> InterviewQuestionOut:
    return InterviewQuestionOut(
        id=question.id,
        session_id=question.session_id,
        question=question.question,
        category=question.category,
        difficulty=question.difficulty,
        reference_points_json=question.reference_points_json,
        sort_order=question.sort_order,
        created_at=question.created_at,
    )


def _answer_to_out(answer: InterviewAnswer) -> InterviewAnswerOut:
    return InterviewAnswerOut(
        id=answer.id,
        session_id=answer.session_id,
        question_id=answer.question_id,
        answer_text=answer.answer_text,
        score=answer.score,
        feedback=answer.feedback,
        rubric_scores_json=answer.rubric_scores_json,
        strengths_json=answer.strengths_json,
        weaknesses_json=answer.weaknesses_json,
        follow_up_question=answer.follow_up_question,
        created_at=answer.created_at,
    )


def _report_to_out(report: InterviewReport) -> InterviewReportOut:
    data = report.report_json or {}
    question_reviews = [
        InterviewQuestionReviewOut(
            question_id=str(item.get("questionId") or ""),
            question=str(item.get("question") or ""),
            answer_text=str(item.get("answerText") or ""),
            category=str(item.get("category") or ""),
            score=item.get("score") if isinstance(item.get("score"), int) else None,
            feedback=item.get("feedback"),
            strengths=_string_list(item.get("strengths")),
            weaknesses=_string_list(item.get("weaknesses")),
            follow_up_question=item.get("followUpQuestion"),
            rubric_scores=_normalize_rubric_scores(item.get("rubricScores") or {}),
        )
        for item in data.get("questionReviews", [])
        if isinstance(item, dict)
    ]
    return InterviewReportOut(
        id=report.id,
        session_id=report.session_id,
        overall_score=data.get("overallScore") if isinstance(data.get("overallScore"), int) else report.overall_score,
        answered_count=int(data.get("answeredCount") or len(question_reviews)),
        question_count=int(data.get("questionCount") or len(question_reviews)),
        rubric_averages=_normalize_rubric_scores(data.get("rubricAverages") or {}),
        strengths=_string_list(data.get("strengths")),
        weaknesses=_string_list(data.get("weaknesses")),
        follow_up_questions=_string_list(data.get("followUpQuestions")),
        practice_topics=_string_list(data.get("practiceTopics")),
        question_reviews=question_reviews,
        summary=str(data.get("summary") or ""),
        created_at=report.created_at,
        updated_at=report.updated_at,
    )
