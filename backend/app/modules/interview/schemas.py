from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator

InterviewDifficulty = Literal["简单", "中等", "困难"]
InterviewStatus = Literal["created", "questioning", "answering", "finished", "failed"]
InterviewMode = Literal["text", "voice"]


class InterviewCreate(BaseModel):
    """Questions come from a skill (interview direction), an analyzed resume or knowledge bases.

    Without a skill, exactly one of resume and knowledge bases is required. A skill can stand alone or be
    combined with a resume (adds project questions) and knowledge bases (extra material).
    """

    skill_id: Optional[str] = Field(default=None, max_length=64)
    mode: InterviewMode = "text"
    resume_id: Optional[str] = None
    knowledge_base_ids: list[str] = Field(default_factory=list, max_length=20)
    target_role: str = Field(default="Python 后端开发", min_length=1, max_length=120)
    difficulty: InterviewDifficulty = "中等"
    # With a duration, the stage plan decides the number of main questions and question_count is ignored.
    duration_minutes: Optional[int] = Field(default=None, ge=10, le=90)
    # Main questions; each one is followed by follow_up_count pre-generated follow-ups.
    question_count: int = Field(default=3, ge=1, le=20)
    follow_up_count: int = Field(default=0, ge=0, le=3)

    @model_validator(mode="after")
    def require_source(self) -> "InterviewCreate":
        if self.skill_id:
            if self.duration_minutes is None:
                raise ValueError("按面试方向出题时需要设置面试时长")
        elif bool(self.resume_id) == bool(self.knowledge_base_ids):
            raise ValueError("请选择面试方向、一份简历，或至少一个知识库作为面试来源")
        return self


class StagePlanOut(BaseModel):
    stage: str
    label: str
    minutes: int
    question_count: int


class SkillCategoryOut(BaseModel):
    label: str
    weight: float


class SkillOut(BaseModel):
    id: str
    name: str
    description: str
    target_role: str
    categories: list[SkillCategoryOut]


class InterviewSessionOut(BaseModel):
    id: str
    skill_id: Optional[str] = None
    mode: str = "text"
    resume_id: Optional[str] = None
    knowledge_base_ids: list[str] = Field(default_factory=list)
    source_title: Optional[str] = None
    target_role: str
    difficulty: str
    question_count: int
    follow_up_count: int = 0
    duration_minutes: Optional[int] = None
    stage_plan: list[StagePlanOut] = Field(default_factory=list)
    status: str
    current_question_index: int
    overall_score: Optional[int] = None
    summary: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class InterviewQuestionCreate(BaseModel):
    question: str = Field(min_length=1)
    # Follow-ups are linked to the closest preceding main question in the same batch.
    is_follow_up: bool = False
    category: str = "resume"
    stage: Optional[str] = None
    difficulty: str = "中等"
    reference_points_json: Optional[Any] = None
    sort_order: int = 0


class InterviewQuestionOut(BaseModel):
    id: str
    session_id: str
    parent_question_id: Optional[str] = None
    is_follow_up: bool = False
    question: str
    category: str
    stage: Optional[str] = None
    difficulty: str
    reference_points_json: Optional[Any] = None
    sort_order: int
    created_at: datetime


class InterviewAnswerCreate(BaseModel):
    question_id: str
    answer_text: str = Field(min_length=1)


class InterviewAnswerOut(BaseModel):
    id: str
    session_id: str
    question_id: str
    answer_text: str
    score: Optional[int] = None
    feedback: Optional[str] = None
    rubric_scores_json: Optional[Any] = None
    strengths_json: Optional[Any] = None
    weaknesses_json: Optional[Any] = None
    follow_up_question: Optional[str] = None
    created_at: datetime


class InterviewDetailOut(InterviewSessionOut):
    questions: list[InterviewQuestionOut] = []
    answers: list[InterviewAnswerOut] = []


class InterviewQuestionReviewOut(BaseModel):
    question_id: str
    is_follow_up: bool = False
    question: str
    answer_text: str
    category: str
    score: Optional[int] = None
    feedback: Optional[str] = None
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    follow_up_question: Optional[str] = None
    rubric_scores: dict[str, int] = Field(default_factory=dict)
    stage: Optional[str] = None
    reference_answer: str = ""
    key_points: list[str] = Field(default_factory=list)
    # The model could not score this answer; it is left out of the averages.
    degraded: bool = False
    # Self introduction and the candidate's questions are not scored.
    unscored: bool = False


class CategoryScoreOut(BaseModel):
    category: str
    score: int
    count: int


class InterviewReportOut(BaseModel):
    id: str
    session_id: str
    # pending / running while the answers are evaluated, then ready or failed.
    status: str
    error: Optional[str] = None
    overall_score: Optional[int] = None
    answered_count: int
    question_count: int
    degraded_count: int = 0
    rubric_averages: dict[str, int] = Field(default_factory=dict)
    category_scores: list[CategoryScoreOut] = Field(default_factory=list)
    overall_feedback: str = ""
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    practice_topics: list[str] = Field(default_factory=list)
    question_reviews: list[InterviewQuestionReviewOut] = Field(default_factory=list)
    summary: str
    created_at: datetime
    updated_at: datetime
