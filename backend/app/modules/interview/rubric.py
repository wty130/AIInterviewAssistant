"""Scoring rubrics for interview answers.

The overall score is computed from the dimension scores with fixed weights instead of asking the
model for a holistic number, which tends to cluster on a few values (e.g. 85 / 92).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class RubricDimension:
    key: str
    label: str
    weight: float
    description: str
    practice_topic: str


RESUME_RUBRIC: tuple[RubricDimension, ...] = (
    RubricDimension("relevance", "相关性", 0.25, "是否正面回应问题并覆盖考察点。", "审题与考察点覆盖"),
    RubricDimension("structure", "结构表达", 0.15, "表达是否有清晰的背景、行动和结果。", "STAR 结构化表达"),
    RubricDimension("technicalDepth", "技术深度", 0.25, "技术原理、取舍、边界和风险说明是否充分。", "技术原理与取舍分析"),
    RubricDimension("projectSpecificity", "项目真实性", 0.20, "是否结合真实项目细节，而不是泛泛而谈。", "项目细节与个人职责"),
    RubricDimension("measurableOutcome", "量化结果", 0.15, "是否给出指标、规模、效果或验证方式。", "量化结果"),
)

# Knowledge questions test understanding of material, so project details and metrics are replaced
# by accuracy and depth of the underlying principles.
KNOWLEDGE_RUBRIC: tuple[RubricDimension, ...] = (
    RubricDimension("relevance", "相关性", 0.20, "是否正面回应问题并覆盖考察点。", "审题与考察点覆盖"),
    RubricDimension("accuracy", "准确性", 0.30, "概念、结论和细节是否准确，有无错误或误导性说法。", "知识点准确性"),
    RubricDimension("principleDepth", "原理深度", 0.20, "是否讲清底层原理和机制，而不只是给出结论。", "底层原理理解"),
    RubricDimension("technicalDepth", "技术深度", 0.15, "是否说明适用场景、取舍、边界条件和风险。", "技术原理与取舍分析"),
    RubricDimension("structure", "结构表达", 0.15, "表达是否条理清晰、重点突出。", "结构化表达"),
)

ALL_DIMENSIONS: dict[str, RubricDimension] = {
    dimension.key: dimension for dimension in (*RESUME_RUBRIC, *KNOWLEDGE_RUBRIC)
}

_KEY_ALIASES = {
    "technical_depth": "technicalDepth",
    "project_specificity": "projectSpecificity",
    "measurable_outcome": "measurableOutcome",
    "principle_depth": "principleDepth",
}


def rubric_for(is_knowledge_interview: bool) -> tuple[RubricDimension, ...]:
    return KNOWLEDGE_RUBRIC if is_knowledge_interview else RESUME_RUBRIC


def canonical_key(raw_key: str) -> str:
    return _KEY_ALIASES.get(raw_key, raw_key)


def weighted_score(scores: dict[str, int], rubric: tuple[RubricDimension, ...]) -> int | None:
    """Weighted average of the rubric's dimensions; None unless every dimension was scored."""
    if any(dimension.key not in scores for dimension in rubric):
        return None
    total = sum(scores[dimension.key] * dimension.weight for dimension in rubric)
    return round(total / sum(dimension.weight for dimension in rubric))
