"""Unified evaluation of interview answers, shared by text and (later) voice interviews.

Answers are scored after the interview in batches: a main question and its follow-ups form a group
that is never split, groups are packed into batches, and each batch is one model call with a
validated JSON result. A batch that fails is split in half and retried within a fixed budget of
extra calls; whatever still fails is marked as degraded instead of getting a made-up score. A final
call condenses the per-question results into the report's conclusions.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.modules.ai.interview_prompts import (
    INTERVIEW_SYSTEM_PROMPT,
    build_batch_evaluation_prompt,
    build_report_summary_prompt,
)
from app.modules.interview.rubric import RubricDimension, canonical_key, weighted_score

logger = logging.getLogger(__name__)

# Answers per model call; a group larger than this gets a batch of its own.
EVALUATION_BATCH_SIZE = 8
# Extra calls one evaluation may spend on retrying failed batches (format corrections not included).
EVALUATION_EXTRA_CALL_BUDGET = 6
SUMMARY_MAX_ITEMS = 5
DEGRADED_FEEDBACK = "模型评估失败，本题未计分，可以稍后重新生成报告。"

AiChat = Callable[[str, str], dict]


@dataclass(frozen=True)
class QaRecord:
    """One answered question; index is its position in the interview and identifies it in prompts."""

    index: int
    question: str
    answer_text: str
    category: str
    rubric: tuple[RubricDimension, ...]
    reference_points: tuple[str, ...] = ()
    parent_index: int | None = None


@dataclass
class QuestionEvaluation:
    index: int
    score: int | None
    rubric_scores: dict[str, int] = field(default_factory=dict)
    feedback: str = ""
    strengths: list[str] = field(default_factory=list)
    weaknesses: list[str] = field(default_factory=list)
    reference_answer: str = ""
    key_points: list[str] = field(default_factory=list)
    degraded: bool = False


@dataclass
class InterviewEvaluation:
    questions: dict[int, QuestionEvaluation]
    overall_feedback: str
    strengths: list[str]
    weaknesses: list[str]
    practice_topics: list[str]


class _QuestionResult(BaseModel):
    questionIndex: int
    rubricScores: dict[str, int]
    feedback: str = ""
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    referenceAnswer: str = ""
    keyPoints: list[str] = Field(default_factory=list)

    @field_validator("rubricScores", mode="before")
    @classmethod
    def clamp_scores(cls, value):
        if not isinstance(value, dict):
            raise ValueError("rubricScores must be an object")
        return {canonical_key(str(key)): max(0, min(100, round(float(score)))) for key, score in value.items()}


class _BatchResult(BaseModel):
    evaluations: list[_QuestionResult]


class _SummaryResult(BaseModel):
    overallFeedback: str = ""
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    practiceTopics: list[str] = Field(default_factory=list)


@dataclass
class _Budget:
    remaining: int


def evaluate_interview(records: list[QaRecord], ai_chat: AiChat, context: str = "") -> InterviewEvaluation:
    """Score every record; records the model could not score come back degraded with no score."""
    budget = _Budget(EVALUATION_EXTRA_CALL_BUDGET)
    results: dict[int, QuestionEvaluation] = {}
    for batch in _pack_batches(_build_groups(records)):
        results.update(_evaluate_groups(batch, ai_chat, context, budget, is_retry=False))

    for record in records:
        if record.index not in results:
            results[record.index] = QuestionEvaluation(index=record.index, score=None, feedback=DEGRADED_FEEDBACK, degraded=True)

    summary = _summarize(records, results, ai_chat)
    return InterviewEvaluation(questions=results, **summary)


def _build_groups(records: list[QaRecord]) -> list[list[QaRecord]]:
    """Follow-ups join their main question's group; a follow-up whose parent is missing stands alone."""
    groups: list[list[QaRecord]] = []
    group_by_index: dict[int, list[QaRecord]] = {}
    for record in records:
        group = group_by_index.get(record.parent_index) if record.parent_index is not None else None
        if group is None:
            group = []
            groups.append(group)
        group.append(record)
        group_by_index[record.index] = group
    return groups


def _pack_batches(groups: list[list[QaRecord]]) -> list[list[list[QaRecord]]]:
    batches: list[list[list[QaRecord]]] = []
    current: list[list[QaRecord]] = []
    size = 0
    for group in groups:
        if current and size + len(group) > EVALUATION_BATCH_SIZE:
            batches.append(current)
            current, size = [], 0
        current.append(group)
        size += len(group)
    if current:
        batches.append(current)
    return batches


def _evaluate_groups(
    groups: list[list[QaRecord]],
    ai_chat: AiChat,
    context: str,
    budget: _Budget,
    is_retry: bool,
) -> dict[int, QuestionEvaluation]:
    """Evaluate the groups in one call; split what failed in half and retry while the budget lasts."""
    if is_retry:
        if budget.remaining <= 0:
            return {}
        budget.remaining -= 1

    results = _evaluate_batch([record for group in groups for record in group], ai_chat, context)
    failed = [group for group in groups if any(record.index not in results for record in group)]
    if not failed:
        return results

    # A group is judged as a whole, so a partly scored group is evaluated again together.
    for group in failed:
        for record in group:
            results.pop(record.index, None)
    if len(failed) >= 2:
        middle = len(failed) // 2
        for part in (failed[:middle], failed[middle:]):
            results.update(_evaluate_groups(part, ai_chat, context, budget, is_retry=True))
    elif not is_retry:
        results.update(_evaluate_groups(failed, ai_chat, context, budget, is_retry=True))
    return results


def _evaluate_batch(records: list[QaRecord], ai_chat: AiChat, context: str) -> dict[int, QuestionEvaluation]:
    """One model call (plus one format correction); returns the records it scored completely."""
    prompt = build_batch_evaluation_prompt(_records_for_prompt(records), _dimensions_for_prompt(records), context)
    parsed: _BatchResult | None = None
    for attempt in range(2):
        try:
            parsed = _BatchResult.model_validate(ai_chat(INTERVIEW_SYSTEM_PROMPT, prompt))
            break
        except ValidationError as exc:
            logger.warning("Evaluation batch returned an invalid result (attempt %d): %s", attempt + 1, exc)
            prompt += f"\n\n上一次输出不符合要求：{str(exc)[:500]}\n请严格按要求的 JSON 结构重新输出全部题目的评估。"
        except Exception as exc:
            logger.warning("Evaluation batch failed (attempt %d): %s", attempt + 1, exc)
    if parsed is None:
        return {}

    by_index = _match_indexes(parsed.evaluations, [record.index for record in records])
    results: dict[int, QuestionEvaluation] = {}
    for record in records:
        item = by_index.get(record.index)
        if item is None:
            continue
        rubric_scores = {d.key: item.rubricScores[d.key] for d in record.rubric if d.key in item.rubricScores}
        score = weighted_score(rubric_scores, record.rubric)
        if score is None:
            # Missing dimensions: retry rather than score on part of the rubric.
            continue
        results[record.index] = QuestionEvaluation(
            index=record.index,
            score=score,
            rubric_scores=rubric_scores,
            feedback=item.feedback.strip(),
            strengths=_clean_list(item.strengths),
            weaknesses=_clean_list(item.weaknesses),
            reference_answer=item.referenceAnswer.strip(),
            key_points=_clean_list(item.keyPoints),
        )
    return results


def _match_indexes(items: list[_QuestionResult], expected: list[int]) -> dict[int, _QuestionResult]:
    """Map results to records by questionIndex, tolerating a model that renumbered the whole batch from 1."""
    returned = [item.questionIndex for item in items]
    if len(items) == len(expected):
        if sorted(returned) == sorted(index + 1 for index in expected):
            return {item.questionIndex - 1: item for item in items}
        if not set(returned) & set(expected):
            # Indexes unusable but the count matches: align by position.
            return dict(zip(expected, items, strict=True))
    by_index: dict[int, _QuestionResult] = {}
    for item in items:
        if item.questionIndex in expected:
            by_index.setdefault(item.questionIndex, item)
    return by_index


def _records_for_prompt(records: list[QaRecord]) -> list[dict]:
    return [
        {
            "index": record.index,
            "question": record.question,
            "answer": record.answer_text,
            "category": record.category,
            "parentIndex": record.parent_index,
            "referencePoints": list(record.reference_points),
            "dimensions": [dimension.key for dimension in record.rubric],
        }
        for record in records
    ]


def _dimensions_for_prompt(records: list[QaRecord]) -> list[RubricDimension]:
    dimensions: dict[str, RubricDimension] = {}
    for record in records:
        for dimension in record.rubric:
            dimensions.setdefault(dimension.key, dimension)
    return list(dimensions.values())


def _summarize(records: list[QaRecord], results: dict[int, QuestionEvaluation], ai_chat: AiChat) -> dict:
    """Report-level conclusions from the model, or the leading point of each question if that fails."""
    scored = [(record, results[record.index]) for record in records if not results[record.index].degraded]
    fallback = {
        "overall_feedback": "",
        "strengths": _first_points(evaluation.strengths for _, evaluation in scored),
        "weaknesses": _first_points(evaluation.weaknesses for _, evaluation in scored),
        "practice_topics": [],
    }
    if not scored:
        return fallback

    reviews = [
        {
            "question": record.question,
            "isFollowUp": record.parent_index is not None,
            "category": record.category,
            "score": evaluation.score,
            "strengths": evaluation.strengths,
            "weaknesses": evaluation.weaknesses,
        }
        for record, evaluation in scored
    ]
    try:
        summary = _SummaryResult.model_validate(ai_chat(INTERVIEW_SYSTEM_PROMPT, build_report_summary_prompt(reviews)))
    except Exception:
        logger.exception("Interview summary failed; using per-question highlights")
        return fallback
    strengths = _clean_list(summary.strengths)[:SUMMARY_MAX_ITEMS]
    weaknesses = _clean_list(summary.weaknesses)[:SUMMARY_MAX_ITEMS]
    if not strengths and not weaknesses:
        return fallback
    return {
        "overall_feedback": summary.overallFeedback.strip(),
        "strengths": strengths,
        "weaknesses": weaknesses,
        "practice_topics": _clean_list(summary.practiceTopics)[:SUMMARY_MAX_ITEMS],
    }


def _first_points(point_lists) -> list[str]:
    return _clean_list(points[0] for points in point_lists if points)[:SUMMARY_MAX_ITEMS]


def _clean_list(values) -> list[str]:
    return list(dict.fromkeys(str(value).strip() for value in values if str(value).strip()))
