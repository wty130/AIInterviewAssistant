import logging
import random
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.ai.client import chat_json
from app.modules.ai.interview_prompts import (
    INTERVIEW_SYSTEM_PROMPT,
    build_answer_evaluation_prompt,
    build_interview_questions_prompt,
    build_knowledge_interview_questions_prompt,
    build_report_summary_prompt,
    build_skill_interview_questions_prompt,
)
from app.modules.interview.models import InterviewAnswer, InterviewQuestion, InterviewReport, InterviewSession
from app.modules.interview.rubric import (
    ALL_DIMENSIONS,
    KNOWLEDGE_RUBRIC,
    RESUME_RUBRIC,
    RubricDimension,
    canonical_key,
    rubric_for,
    weighted_score,
)
from app.modules.interview.schemas import (
    InterviewAnswerCreate,
    InterviewAnswerOut,
    InterviewCreate,
    InterviewDetailOut,
    InterviewQuestionCreate,
    InterviewQuestionOut,
    InterviewQuestionReviewOut,
    InterviewReportOut,
    InterviewSessionOut,
    SkillCategoryOut,
    SkillOut,
    StagePlanOut,
)
from app.modules.interview.skills import Skill, category_quota, difficulty_quota, get_skill, list_skills
from app.modules.interview.stages import (
    QUESTION_STAGES,
    STAGE_LABELS,
    UNSCORED_STAGES,
    StagePlan,
    plan_stages,
    stage_question_count,
)
from app.modules.knowledge.models import DocumentChunk, KnowledgeBase
from app.modules.resume.models import Resume, ResumeAnalysis

KNOWLEDGE_EXCERPTS_PER_QUESTION = 2
KNOWLEDGE_MIN_EXCERPTS = 6
KNOWLEDGE_MAX_EXCERPTS = 24
KNOWLEDGE_MIN_EXCERPT_CHARS = 30
KNOWLEDGE_MAX_EXCERPT_CHARS = 500
LOCAL_FOLLOW_UP_TEMPLATES = [
    "能具体说说其中最关键的一步是怎么做的吗？背后的原理是什么？",
    "如果数据量或并发扩大 10 倍，这个方案还成立吗？哪里会最先出问题，你会怎么优化？",
    "这个方案有哪些边界情况或副作用？你会如何验证它真的生效？",
]

FIXED_STAGE_QUESTIONS = {
    "intro": (
        "请先做一个简短的自我介绍（1～2 分钟），重点讲讲与{target_role}相关的经历和亮点。",
        ["背景概述", "与岗位相关的核心经历", "个人亮点与求职动机"],
    ),
    "reverse": (
        "我这边的问题差不多了，你有什么想问我的吗？比如团队、业务方向、技术栈或者对这个岗位的期望。",
        [],
    ),
}
UNSCORED_STAGE_FEEDBACK = {
    "intro": "自我介绍环节不计分。建议控制在 1～2 分钟，突出与目标岗位最相关的经历和亮点。",
    "reverse": "反问环节不计分。好的反问通常围绕团队、业务方向、技术挑战和岗位期望展开。",
}
# Recent interviews with the same source whose questions should not come up again.
HISTORY_SESSION_LIMIT = 20
HISTORY_PROMPT_LIMIT = 60
# Character-level similarity of normalized question text above which a question counts as a repeat.
SIMILAR_QUESTION_RATIO = 0.85
# The first request plus top-ups for questions dropped as repeats.
QUESTION_GENERATION_ROUNDS = 3
_NON_WORD = re.compile(r"[\W_]+")

_random = random.Random()
logger = logging.getLogger(__name__)
# Bump to rebuild cached reports when the report format changes.
REPORT_VERSION = 2
REPORT_SUMMARY_MAX_ITEMS = 5


def list_interview_skills() -> list[SkillOut]:
    return [
        SkillOut(
            id=skill.id,
            name=skill.name,
            description=skill.description,
            target_role=skill.target_role,
            categories=[SkillCategoryOut(label=category.label, weight=category.weight) for category in skill.categories],
        )
        for skill in list_skills()
    ]


def preview_stage_plan(
    duration_minutes: int,
    follow_up_count: int,
    skill_id: str | None,
    has_resume: bool,
    has_knowledge: bool,
) -> list[StagePlanOut]:
    skill = get_skill(skill_id) if skill_id else None
    if not (skill or has_resume or has_knowledge):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请先选择面试方向、简历或知识库")
    plans = _plan_stages_for(
        duration_minutes,
        follow_up_count,
        skill,
        has_technical=bool(skill or has_knowledge),
        has_project=has_resume,
    )
    return [StagePlanOut(**plan.to_json()) for plan in plans]


def _plan_stages_for(
    duration_minutes: int,
    follow_up_count: int,
    skill: Skill | None,
    has_technical: bool,
    has_project: bool,
) -> list[StagePlan]:
    return plan_stages(
        duration_minutes,
        follow_up_count,
        has_technical=has_technical,
        has_project=has_project,
        stage_ratio=skill.stage_ratio if skill else None,
    )


def create_interview_session(db: Session, payload: InterviewCreate) -> InterviewSessionOut:
    skill = get_skill(payload.skill_id) if payload.skill_id else None
    knowledge_bases = _get_ready_knowledge_bases(db, payload.knowledge_base_ids) if payload.knowledge_base_ids else []
    resume = _get_analyzed_resume(db, payload.resume_id) if payload.resume_id else None

    question_count = payload.question_count
    stage_plan_json = None
    if payload.duration_minutes is not None:
        plans = _plan_stages_for(
            payload.duration_minutes,
            payload.follow_up_count,
            skill,
            has_technical=bool(skill or knowledge_bases),
            has_project=resume is not None,
        )
        stage_plan_json = [plan.to_json() for plan in plans]
        question_count = sum(plan.question_count for plan in plans if plan.stage in QUESTION_STAGES)

    session = InterviewSession(
        skill_id=skill.id if skill else None,
        resume_id=resume.id if resume else None,
        knowledge_base_ids=[knowledge_base.id for knowledge_base in knowledge_bases] or None,
        source_title=_build_source_title(skill, knowledge_bases, resume),
        target_role=payload.target_role,
        difficulty=payload.difficulty,
        question_count=question_count,
        follow_up_count=payload.follow_up_count,
        duration_minutes=payload.duration_minutes,
        stage_plan_json=stage_plan_json,
        status="created",
        current_question_index=0,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return _session_to_out(session)


def _get_analyzed_resume(db: Session, resume_id: str) -> Resume:
    resume = _get_resume_or_404(db, resume_id)
    if resume.status != "analyzed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Resume must be analyzed before starting an interview",
        )
    return resume


def _build_source_title(skill: Skill | None, knowledge_bases: list[KnowledgeBase], resume: Resume | None) -> str | None:
    """Snapshot of the source names; resume-only interviews show the live resume name instead."""
    parts = []
    if skill:
        parts.append(skill.name)
    if knowledge_bases:
        parts.append(_build_knowledge_source_title(knowledge_bases))
    if skill and resume:
        parts.append(resume.file_name)
    return " · ".join(parts)[:255] or None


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

    created_questions: list[InterviewQuestion] = []
    parent: InterviewQuestion | None = None
    for question in questions:
        created = InterviewQuestion(
            id=str(uuid4()),
            session_id=session.id,
            parent_question_id=parent.id if question.is_follow_up and parent else None,
            question=question.question,
            category=question.category,
            stage=question.stage,
            difficulty=question.difficulty,
            reference_points_json=question.reference_points_json,
            sort_order=question.sort_order,
        )
        if not question.is_follow_up:
            parent = created
        created_questions.append(created)
    db.add_all(created_questions)
    session.status = "questioning"
    db.commit()

    for question in created_questions:
        db.refresh(question)

    return [_question_to_out(question) for question in created_questions]


@dataclass(frozen=True)
class KnowledgeExcerpt:
    knowledge_base_name: str
    question: str | None
    content: str


@dataclass
class _QuestionGroup:
    """A main question with its pre-generated follow-ups; kept or dropped as a whole."""

    stage: str
    main: InterviewQuestionCreate
    follow_ups: list[InterviewQuestionCreate] = field(default_factory=list)


@dataclass
class _QuestionSource:
    skill: Skill | None
    resume: Resume | None
    analysis: ResumeAnalysis | None
    excerpts: list[KnowledgeExcerpt]


class _QuestionHistory:
    """Questions a new one must not repeat: this session's, ones accepted so far, and recently practiced ones."""

    def __init__(self, session_questions: list[str], practiced_questions: list[str]):
        self._pinned: list[str] = []
        self._practiced = practiced_questions
        self._normalized: list[str] = []
        for question in practiced_questions:
            self._normalized.append(_normalize_question(question))
        for question in session_questions:
            self.add(question)

    def add(self, question: str) -> None:
        self._pinned.append(question)
        self._normalized.append(_normalize_question(question))

    def is_repeat(self, question: str) -> bool:
        normalized = _normalize_question(question)
        for other in self._normalized:
            if normalized == other:
                return True
            matcher = SequenceMatcher(None, normalized, other)
            if (
                matcher.real_quick_ratio() >= SIMILAR_QUESTION_RATIO
                and matcher.quick_ratio() >= SIMILAR_QUESTION_RATIO
                and matcher.ratio() >= SIMILAR_QUESTION_RATIO
            ):
                return True
        return False

    def prompt_questions(self) -> list[str]:
        return self._pinned + self._practiced[:HISTORY_PROMPT_LIMIT]


def _normalize_question(question: str) -> str:
    return _NON_WORD.sub("", question.lower())


def generate_interview_questions(db: Session, session_id: str, ai_chat=chat_json) -> list[InterviewQuestionOut]:
    session = _get_session_or_404(db, session_id)
    if session.stage_plan_json and session.questions:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="本场面试的题目已经生成")

    needs = {stage: count for stage, count in _question_stage_counts(session).items() if count > 0}
    source = _load_question_source(db, session, needs)
    history = _QuestionHistory(
        [question.question for question in session.questions],
        _recent_practiced_questions(db, session),
    )
    groups = _collect_question_groups(session, source, needs, history, ai_chat)
    return add_interview_questions(db, session.id, _arrange_questions(session, groups))


def _question_stage_counts(session: InterviewSession) -> dict[str, int]:
    if session.stage_plan_json:
        return {stage: stage_question_count(session.stage_plan_json, stage) for stage in QUESTION_STAGES}
    # Sessions created without a duration ask question_count questions from their only source.
    return {"technical" if session.knowledge_base_ids else "project": session.question_count}


def _load_question_source(db: Session, session: InterviewSession, needs: dict[str, int]) -> _QuestionSource:
    skill = get_skill(session.skill_id) if session.skill_id else None
    resume = analysis = None
    if session.resume_id:
        resume = _get_resume_or_404(db, session.resume_id)
        analysis = _get_latest_analysis_or_404(db, resume.id)

    excerpts: list[KnowledgeExcerpt] = []
    if session.knowledge_base_ids:
        excerpts = _sample_knowledge_excerpts(
            db,
            session.knowledge_base_ids,
            limit=min(
                max(needs.get("technical", 0) * KNOWLEDGE_EXCERPTS_PER_QUESTION, KNOWLEDGE_MIN_EXCERPTS),
                KNOWLEDGE_MAX_EXCERPTS,
            ),
        )
        if not excerpts:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="所选知识库中没有可用于出题的内容，请确认知识库已解析完成",
            )
    return _QuestionSource(skill=skill, resume=resume, analysis=analysis, excerpts=excerpts)


def _recent_practiced_questions(db: Session, session: InterviewSession) -> list[str]:
    """Main questions from recent interviews with the same source, newest first."""
    query = db.query(InterviewSession).filter(InterviewSession.id != session.id)
    if session.skill_id:
        query = query.filter(InterviewSession.skill_id == session.skill_id)
    elif session.resume_id:
        query = query.filter(InterviewSession.resume_id == session.resume_id)
    else:
        query = query.filter(InterviewSession.skill_id.is_(None), InterviewSession.resume_id.is_(None))
    candidates = query.order_by(InterviewSession.created_at.desc()).limit(HISTORY_SESSION_LIMIT * 5).all()
    if not session.skill_id and not session.resume_id:
        knowledge_base_ids = set(session.knowledge_base_ids or [])
        candidates = [item for item in candidates if knowledge_base_ids & set(item.knowledge_base_ids or [])]
    session_ids = [item.id for item in candidates[:HISTORY_SESSION_LIMIT]]
    if not session_ids:
        return []

    rows = (
        db.query(InterviewQuestion.question)
        .filter(
            InterviewQuestion.session_id.in_(session_ids),
            InterviewQuestion.parent_question_id.is_(None),
            or_(InterviewQuestion.stage.is_(None), InterviewQuestion.stage.in_(QUESTION_STAGES)),
        )
        .order_by(InterviewQuestion.created_at.desc())
        .all()
    )
    return list(dict.fromkeys(row.question for row in rows))


def _collect_question_groups(
    session: InterviewSession,
    source: _QuestionSource,
    needs: dict[str, int],
    history: _QuestionHistory,
    ai_chat,
) -> list[_QuestionGroup]:
    """Ask for questions, drop repeats of earlier ones, and ask again for the shortfall a limited number of times."""
    accepted: dict[str, list[_QuestionGroup]] = {stage: [] for stage in needs}
    for round_index in range(QUESTION_GENERATION_ROUNDS):
        missing = {stage: count - len(accepted[stage]) for stage, count in needs.items() if count > len(accepted[stage])}
        if not missing:
            break

        prompt, default_category = _build_question_prompt(session, source, missing, history.prompt_questions())
        is_local_fallback = False
        try:
            result = ai_chat(INTERVIEW_SYSTEM_PROMPT, prompt)
            groups = _parse_question_groups(result, session, missing, default_category)
        except Exception as exc:
            if round_index > 0:
                # Keep the questions already accepted rather than failing the whole generation.
                logger.warning("Topping up repeated questions failed for session %s: %s", session.id, exc)
                break
            if isinstance(exc, HTTPException):
                raise
            if not settings.local_ai_fallback_active:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"AI question generation failed: {exc}",
                ) from exc
            groups = _build_local_question_groups(session, source, missing, history.prompt_questions())
            is_local_fallback = True

        for group in groups:
            stage_groups = accepted.get(group.stage)
            if stage_groups is None or len(stage_groups) >= needs[group.stage]:
                continue
            # Local templates differ only in their topic, so they would read as repeats of each other.
            if not is_local_fallback and history.is_repeat(group.main.question):
                logger.info("Dropped a repeated interview question for session %s: %s", session.id, group.main.question)
                continue
            history.add(group.main.question)
            stage_groups.append(group)
        if is_local_fallback:
            break

    if not any(accepted.values()):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI question generation returned no new questions",
        )
    return [group for stage in QUESTION_STAGES for group in accepted.get(stage, [])]


def _build_question_prompt(
    session: InterviewSession,
    source: _QuestionSource,
    missing: dict[str, int],
    avoided_questions: list[str],
) -> tuple[str, str]:
    """The prompt for the missing questions and the category to use when the model leaves it out."""
    follow_up_count = session.follow_up_count or 0
    technical_count = missing.get("technical", 0)
    project_count = missing.get("project", 0)
    resume_context = (
        _build_resume_context_for_interview(source.resume.content_text or "", source.analysis.result_json or {})
        if source.resume and source.analysis
        else ""
    )

    if source.skill:
        prompt = build_skill_interview_questions_prompt(
            skill_name=source.skill.name,
            skill_guide=source.skill.guide,
            target_role=session.target_role,
            technical_count=technical_count,
            category_quota=category_quota(source.skill, technical_count),
            difficulty_quota=difficulty_quota(source.skill, session.difficulty, technical_count),
            project_count=project_count,
            resume_context=resume_context if project_count else "",
            knowledge_context=_format_knowledge_excerpts(source.excerpts) if technical_count else "",
            avoided_questions=avoided_questions,
            follow_up_count=follow_up_count,
        )
        return prompt, "技术考察"

    if source.excerpts:
        prompt = build_knowledge_interview_questions_prompt(
            knowledge_context=_format_knowledge_excerpts(source.excerpts),
            target_role=session.target_role,
            difficulty=session.difficulty,
            question_count=technical_count,
            existing_questions=avoided_questions,
            follow_up_count=follow_up_count,
        )
        return prompt, "知识点"

    prompt = build_interview_questions_prompt(
        resume_text=resume_context,
        analysis_json=(source.analysis.result_json or {}) if source.analysis else {},
        target_role=session.target_role,
        difficulty=session.difficulty,
        question_count=project_count,
        existing_questions=avoided_questions,
        follow_up_count=follow_up_count,
    )
    return prompt, "项目深挖"


def _parse_question_groups(
    result,
    session: InterviewSession,
    missing: dict[str, int],
    default_category: str,
) -> list[_QuestionGroup]:
    raw_questions = result.get("questions") if isinstance(result, dict) else None
    if not isinstance(raw_questions, list) or not raw_questions:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI question generation returned no questions",
        )

    follow_up_count = session.follow_up_count or 0
    remaining = dict(missing)
    groups: list[_QuestionGroup] = []
    for item in raw_questions:
        if not isinstance(item, dict) or not str(item.get("question", "")).strip():
            continue
        stage = _pick_stage(item.get("stage"), remaining)
        if stage is None:
            continue
        remaining[stage] -= 1

        category = str(item.get("category", default_category)).strip() or default_category
        difficulty = str(item.get("difficulty", session.difficulty)).strip() or session.difficulty
        main = InterviewQuestionCreate(
            question=str(item.get("question", "")).strip(),
            category=category,
            stage=stage,
            difficulty=difficulty,
            reference_points_json=item.get("referencePoints") or item.get("reference_points") or [],
        )
        follow_ups = [
            InterviewQuestionCreate(
                question=follow_up_text,
                is_follow_up=True,
                category=f"{category} · 追问",
                stage=stage,
                difficulty=difficulty,
                reference_points_json=reference_points,
            )
            for follow_up_text, reference_points in _parse_follow_ups(item)[:follow_up_count]
        ]
        groups.append(_QuestionGroup(stage=stage, main=main, follow_ups=follow_ups))

    if not groups:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI question generation returned invalid questions",
        )
    return groups


def _pick_stage(raw_stage, remaining: dict[str, int]) -> str | None:
    """The stage the model asked for if it still has room, otherwise the first stage that does."""
    stage = str(raw_stage or "").strip().lower()
    if remaining.get(stage, 0) > 0:
        return stage
    return next((candidate for candidate in QUESTION_STAGES if remaining.get(candidate, 0) > 0), None)


def _parse_follow_ups(item: dict) -> list[tuple[str, list]]:
    """Accept follow-ups as plain strings or as {question, referencePoints} objects."""
    raw_follow_ups = item.get("followUps") or item.get("follow_ups") or []
    if not isinstance(raw_follow_ups, list):
        return []
    follow_ups: list[tuple[str, list]] = []
    for raw in raw_follow_ups:
        if isinstance(raw, str) and raw.strip():
            follow_ups.append((raw.strip(), []))
        elif isinstance(raw, dict) and str(raw.get("question", "")).strip():
            reference_points = raw.get("referencePoints") or raw.get("reference_points") or []
            follow_ups.append((str(raw["question"]).strip(), reference_points if isinstance(reference_points, list) else []))
    return follow_ups


def _build_local_question_groups(
    session: InterviewSession,
    source: _QuestionSource,
    missing: dict[str, int],
    existing_questions: list[str],
) -> list[_QuestionGroup]:
    """Template questions for local development when the model is unavailable."""
    main_questions: list[InterviewQuestionCreate] = []
    technical_count = missing.get("technical", 0)
    if technical_count:
        if source.skill:
            main_questions += _build_local_skill_questions(session, source.skill, technical_count)
        else:
            main_questions += _build_local_knowledge_interview_questions(
                session, source.excerpts, existing_questions, technical_count
            )
    project_count = missing.get("project", 0)
    if project_count and source.resume and source.analysis:
        main_questions += _build_local_interview_questions(
            session, source.resume, source.analysis, existing_questions, project_count
        )

    follow_up_count = session.follow_up_count or 0
    return [
        _QuestionGroup(
            stage=main.stage,
            main=main,
            follow_ups=[
                InterviewQuestionCreate(
                    question=template,
                    is_follow_up=True,
                    category=f"{main.category} · 追问",
                    stage=main.stage,
                    difficulty=main.difficulty,
                    reference_points_json=main.reference_points_json,
                )
                for template in LOCAL_FOLLOW_UP_TEMPLATES[:follow_up_count]
            ],
        )
        for main in main_questions
    ]


def _build_local_skill_questions(session: InterviewSession, skill: Skill, count: int) -> list[InterviewQuestionCreate]:
    labels = [label for label, _ in category_quota(skill, count)]
    return [
        InterviewQuestionCreate(
            question=(
                f"请结合实际经验，讲讲「{label}」中你最熟悉的一个核心知识点：它解决什么问题、底层原理是什么、"
                "使用时有哪些坑？（本地开发降级生成）"
            ),
            category=label,
            stage="technical",
            difficulty=session.difficulty,
            reference_points_json=["适用场景", "底层原理", "常见问题与规避"],
        )
        for label in labels
    ]


def _arrange_questions(session: InterviewSession, groups: list[_QuestionGroup]) -> list[InterviewQuestionCreate]:
    """Fixed intro and reverse questions around the generated ones, numbered after existing questions."""
    planned_stages = {item.get("stage") for item in session.stage_plan_json or []}
    ordered: list[InterviewQuestionCreate] = []
    if "intro" in planned_stages:
        ordered.append(_fixed_stage_question(session, "intro"))
    for group in groups:
        ordered.append(group.main)
        ordered.extend(group.follow_ups)
    if "reverse" in planned_stages:
        ordered.append(_fixed_stage_question(session, "reverse"))

    start = len(session.questions)
    return [question.model_copy(update={"sort_order": start + index}) for index, question in enumerate(ordered)]


def _fixed_stage_question(session: InterviewSession, stage: str) -> InterviewQuestionCreate:
    text, reference_points = FIXED_STAGE_QUESTIONS[stage]
    return InterviewQuestionCreate(
        question=text.format(target_role=session.target_role),
        category=STAGE_LABELS[stage],
        stage=stage,
        difficulty=session.difficulty,
        reference_points_json=reference_points,
    )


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
    if question.stage in UNSCORED_STAGES:
        return _store_answer(
            db,
            session,
            InterviewAnswer(
                session_id=session.id,
                question_id=question.id,
                answer_text=payload.answer_text,
                feedback=UNSCORED_STAGE_FEEDBACK[question.stage],
            ),
        )

    rubric = _rubric_for_question(session, question)
    prompt = build_answer_evaluation_prompt(
        question=question.question,
        answer_text=payload.answer_text,
        reference_points=question.reference_points_json or [],
        rubric=rubric,
    )

    try:
        result = ai_chat(INTERVIEW_SYSTEM_PROMPT, prompt)
    except Exception as exc:
        if settings.local_ai_fallback_active:
            result = _build_local_answer_evaluation(question, payload.answer_text, rubric)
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

    rubric_scores = _normalize_rubric_scores(
        result.get("rubricScores") or result.get("rubric_scores_json") or {}
    )
    # Prefer the weighted dimension score; fall back to a model-provided total only if dimensions are missing.
    score = weighted_score(rubric_scores, rubric)
    if score is None:
        score = _coerce_score(result.get("score"))
    answer = InterviewAnswer(
        session_id=session.id,
        question_id=question.id,
        answer_text=payload.answer_text,
        score=score,
        feedback=result.get("feedback"),
        rubric_scores_json=rubric_scores,
        strengths_json=result.get("strengths") or [],
        weaknesses_json=result.get("weaknesses") or [],
        follow_up_question=result.get("followUpQuestion") or result.get("follow_up_question"),
    )
    return _store_answer(db, session, answer)


def _store_answer(db: Session, session: InterviewSession, answer: InterviewAnswer) -> InterviewAnswerOut:
    db.add(answer)
    db.flush()
    _sync_session_progress(session)
    db.commit()
    db.refresh(answer)
    return _answer_to_out(answer)


def _rubric_for_question(session: InterviewSession, question: InterviewQuestion) -> tuple[RubricDimension, ...]:
    """Technical questions test knowledge, project questions test real experience."""
    if question.stage == "technical":
        return KNOWLEDGE_RUBRIC
    if question.stage == "project":
        return RESUME_RUBRIC
    return rubric_for(bool(session.knowledge_base_ids))


def get_interview_messages(db: Session, session_id: str) -> dict:
    session = _get_session_or_404(db, session_id)
    return {
        "questions": [_question_to_out(question).model_dump(mode="json") for question in session.questions],
        "answers": [_answer_to_out(answer).model_dump(mode="json") for answer in session.answers],
    }


def get_interview_report(db: Session, session_id: str, ai_chat=None) -> InterviewReportOut:
    # Resolved at call time so the AI client can be swapped out (e.g. in tests of the HTTP routes).
    ai_chat = ai_chat or chat_json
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
    if report and (report.report_json or {}).get("version") == REPORT_VERSION:
        return _report_to_out(report)

    report_json = _build_interview_report_json(session, ai_chat)
    if report:
        report.overall_score = report_json["overallScore"]
        report.report_json = report_json
    else:
        report = InterviewReport(
            session_id=session.id,
            overall_score=report_json["overallScore"],
            report_json=report_json,
        )
        db.add(report)
    session.summary = report_json["summary"]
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
    count: int,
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
                stage="project",
                difficulty=session.difficulty,
                reference_points_json=reference_points,
            )
        )
        if len(payloads) >= count:
            break

    return payloads


def _get_ready_knowledge_bases(db: Session, knowledge_base_ids: list[str]) -> list[KnowledgeBase]:
    requested_ids = list(dict.fromkeys(knowledge_base_ids))
    by_id = {
        knowledge_base.id: knowledge_base
        for knowledge_base in db.query(KnowledgeBase).filter(KnowledgeBase.id.in_(requested_ids)).all()
    }
    missing_ids = [knowledge_base_id for knowledge_base_id in requested_ids if knowledge_base_id not in by_id]
    if missing_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识库不存在: {', '.join(missing_ids)}",
        )

    knowledge_bases = [by_id[knowledge_base_id] for knowledge_base_id in requested_ids]
    not_ready = [
        knowledge_base.name
        for knowledge_base in knowledge_bases
        if knowledge_base.status != "parsed" or knowledge_base.embedding_status == "running"
    ]
    if not_ready:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"知识库尚未处理完成: {'、'.join(not_ready)}",
        )
    return knowledge_bases


def _build_knowledge_source_title(knowledge_bases: list[KnowledgeBase]) -> str:
    names = [knowledge_base.name for knowledge_base in knowledge_bases]
    if len(names) <= 3:
        title = "、".join(names)
    else:
        title = f"{'、'.join(names[:3])} 等 {len(names)} 个知识库"
    return title[:255]


def _sample_knowledge_excerpts(db: Session, knowledge_base_ids: list[str], limit: int) -> list[KnowledgeExcerpt]:
    """Pick chunks spread across the knowledge bases, randomly within each, so each interview differs."""
    rows = (
        db.query(DocumentChunk, KnowledgeBase.name)
        .join(KnowledgeBase, DocumentChunk.document_id == KnowledgeBase.id)
        .filter(KnowledgeBase.id.in_(knowledge_base_ids), KnowledgeBase.status == "parsed")
        .all()
    )
    pools: dict[str, list[KnowledgeExcerpt]] = {}
    for chunk, knowledge_base_name in rows:
        content = (chunk.content or "").strip()
        if len(content) < KNOWLEDGE_MIN_EXCERPT_CHARS:
            continue
        metadata = chunk.metadata_json if isinstance(chunk.metadata_json, dict) else {}
        question = str(metadata.get("question") or "").strip() or None
        pools.setdefault(chunk.document_id, []).append(
            KnowledgeExcerpt(
                knowledge_base_name=knowledge_base_name,
                question=question,
                content=content[:KNOWLEDGE_MAX_EXCERPT_CHARS],
            )
        )

    for pool in pools.values():
        _random.shuffle(pool)

    # Round-robin over knowledge bases so one large file does not crowd out the others.
    excerpts: list[KnowledgeExcerpt] = []
    queues = [pools[knowledge_base_id] for knowledge_base_id in knowledge_base_ids if pools.get(knowledge_base_id)]
    while queues and len(excerpts) < limit:
        for queue in list(queues):
            if len(excerpts) >= limit:
                break
            excerpts.append(queue.pop())
            if not queue:
                queues.remove(queue)
    return excerpts


def _format_knowledge_excerpts(excerpts: list[KnowledgeExcerpt]) -> str:
    blocks = []
    for index, excerpt in enumerate(excerpts, start=1):
        header = f"[片段 {index}] 来源：{excerpt.knowledge_base_name}"
        if excerpt.question:
            header += f"\n原题：{excerpt.question}"
        blocks.append(f"{header}\n{excerpt.content}")
    return "\n\n".join(blocks)


def _build_local_knowledge_interview_questions(
    session: InterviewSession,
    excerpts: list[KnowledgeExcerpt],
    existing_questions: list[str],
    count: int,
) -> list[InterviewQuestionCreate]:
    payloads: list[InterviewQuestionCreate] = []
    existing_set = set(existing_questions)
    for excerpt in excerpts:
        sentences = _split_sentences(excerpt.content)
        topic = excerpt.question or (sentences[0][:60] if sentences else excerpt.content[:60])
        question = f"请结合你的理解回答：{topic}（本地开发降级生成，来源：{excerpt.knowledge_base_name}）"
        if question in existing_set:
            continue
        payloads.append(
            InterviewQuestionCreate(
                question=question,
                category="知识点",
                stage="technical",
                difficulty=session.difficulty,
                reference_points_json=[sentence[:80] for sentence in sentences[:3]] or [excerpt.content[:80]],
            )
        )
        if len(payloads) >= count:
            break
    return payloads


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"[。！？!?\n]+", text)
    return [part.strip(" #-*") for part in parts if len(part.strip(" #-*")) >= 6]


def _build_local_answer_evaluation(
    question: InterviewQuestion,
    answer_text: str,
    rubric: tuple[RubricDimension, ...],
) -> dict:
    answer_length = len(answer_text.strip())
    matched_points = [
        point
        for point in (question.reference_points_json or [])
        if isinstance(point, str) and point[:2] in answer_text
    ]
    relevance = min(90, 62 + len(matched_points) * 8)
    structure = 60 if answer_length < 40 else 74 if answer_length < 120 else 82
    technical_depth = 62 if answer_length < 80 else 76 if matched_points else 70
    heuristics = {
        "relevance": relevance,
        "structure": structure,
        "technicalDepth": technical_depth,
        "projectSpecificity": 68 if answer_length < 80 else 82,
        "measurableOutcome": 72
        if any(keyword in answer_text for keyword in ("指标", "提升", "降低", "%", "ms", "秒", "分钟", "用户", "QPS"))
        else 58,
        "accuracy": relevance,
        "principleDepth": technical_depth,
    }
    rubric_scores = {dimension.key: heuristics[dimension.key] for dimension in rubric}

    return {
        "feedback": "本地开发降级评分：已根据回答长度和考察点覆盖情况给出临时反馈。真实 AI 服务恢复后会提供更细的追问和评价。",
        "rubricScores": rubric_scores,
        "strengths": ["回答已覆盖问题本身"],
        "weaknesses": ["建议补充更具体的原理说明和实践细节"],
        "followUpQuestion": "能再具体说说其中最关键的一步是怎么做的吗？",
    }

def _normalize_rubric_scores(raw_scores) -> dict:
    if not isinstance(raw_scores, dict):
        return {}

    normalized = {}
    for raw_key, value in raw_scores.items():
        key = canonical_key(str(raw_key))
        if key not in ALL_DIMENSIONS:
            continue
        score = _coerce_score(value)
        if score is not None:
            normalized[key] = score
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


def _build_interview_report_json(session: InterviewSession, ai_chat=None) -> dict:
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
                "isFollowUp": question.parent_question_id is not None,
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
    unique_weaknesses = _unique_strings(weaknesses)
    condensed = _summarize_report_with_ai(question_reviews, ai_chat) if ai_chat and question_reviews else None
    if condensed:
        report_strengths, report_weaknesses, practice_topics = condensed
    else:
        report_strengths = _first_item_per_review(question_reviews, "strengths")
        report_weaknesses = _first_item_per_review(question_reviews, "weaknesses")
        practice_topics = _build_practice_topics(unique_weaknesses, rubric_averages)
    summary = _build_report_summary(overall_score, len(question_reviews), practice_topics)

    return {
        "version": REPORT_VERSION,
        "overallScore": overall_score,
        "answeredCount": len(question_reviews),
        "questionCount": len(session.questions),
        "rubricAverages": rubric_averages,
        "strengths": report_strengths,
        "weaknesses": report_weaknesses,
        "followUpQuestions": _unique_strings(follow_up_questions),
        "practiceTopics": practice_topics,
        "questionReviews": question_reviews,
        "summary": summary,
    }


def _summarize_report_with_ai(question_reviews: list[dict], ai_chat) -> tuple[list[str], list[str], list[str]] | None:
    """Condense per-question feedback into a few report-level points; None if the model is unavailable."""
    try:
        result = ai_chat(INTERVIEW_SYSTEM_PROMPT, build_report_summary_prompt(question_reviews))
    except Exception:
        logger.exception("AI report summary failed; using per-question highlights")
        return None
    if not isinstance(result, dict):
        return None
    strengths = _unique_strings(_string_list(result.get("strengths")))[:REPORT_SUMMARY_MAX_ITEMS]
    weaknesses = _unique_strings(_string_list(result.get("weaknesses")))[:REPORT_SUMMARY_MAX_ITEMS]
    practice_topics = _unique_strings(_string_list(result.get("practiceTopics")))[:REPORT_SUMMARY_MAX_ITEMS]
    if not strengths and not weaknesses:
        return None
    return strengths, weaknesses, practice_topics


def _first_item_per_review(question_reviews: list[dict], field: str) -> list[str]:
    """Fallback summary: the leading point of each question, de-duplicated and capped."""
    firsts = [review[field][0] for review in question_reviews if review.get(field)]
    return _unique_strings(firsts)[:REPORT_SUMMARY_MAX_ITEMS]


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


def _build_report_summary(overall_score: int | None, answered_count: int, practice_topics: list[str]) -> str:
    score_text = f"{overall_score} 分" if overall_score is not None else "暂无总分"
    if practice_topics:
        return f"本轮面试已完成 {answered_count} 题，平均表现为 {score_text}。后续优先练习：{'、'.join(practice_topics[:3])}。"
    return f"本轮面试已完成 {answered_count} 题，平均表现为 {score_text}。建议继续复盘逐题反馈并补充项目细节。"


def _session_to_out(session: InterviewSession) -> InterviewSessionOut:
    return InterviewSessionOut(
        id=session.id,
        skill_id=session.skill_id,
        resume_id=session.resume_id,
        knowledge_base_ids=session.knowledge_base_ids or [],
        source_title=session.source_title,
        target_role=session.target_role,
        difficulty=session.difficulty,
        question_count=session.question_count,
        follow_up_count=session.follow_up_count or 0,
        duration_minutes=session.duration_minutes,
        stage_plan=session.stage_plan_json or [],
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
        parent_question_id=question.parent_question_id,
        is_follow_up=question.parent_question_id is not None,
        question=question.question,
        category=question.category,
        stage=question.stage,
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
            is_follow_up=bool(item.get("isFollowUp")),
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
