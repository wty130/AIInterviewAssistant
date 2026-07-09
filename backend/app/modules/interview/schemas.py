from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

InterviewDifficulty = Literal["简单", "中等", "困难"]
InterviewStatus = Literal["created", "questioning", "answering", "finished", "failed"]


class InterviewCreate(BaseModel):
    resume_id: str
    target_role: str = Field(default="Python 后端开发", min_length=1, max_length=120)
    difficulty: InterviewDifficulty = "中等"
    question_count: int = Field(default=3, ge=1, le=5)


class InterviewSessionOut(BaseModel):
    id: str
    resume_id: str
    target_role: str
    difficulty: str
    question_count: int
    status: str
    current_question_index: int
    overall_score: Optional[int] = None
    summary: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class InterviewQuestionCreate(BaseModel):
    question: str = Field(min_length=1)
    category: str = "resume"
    difficulty: str = "中等"
    reference_points_json: Optional[Any] = None
    sort_order: int = 0


class InterviewQuestionOut(BaseModel):
    id: str
    session_id: str
    question: str
    category: str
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
    question: str
    answer_text: str
    category: str
    score: Optional[int] = None
    feedback: Optional[str] = None
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    follow_up_question: Optional[str] = None
    rubric_scores: dict[str, int] = Field(default_factory=dict)


class InterviewReportOut(BaseModel):
    id: str
    session_id: str
    overall_score: Optional[int] = None
    answered_count: int
    question_count: int
    rubric_averages: dict[str, int] = Field(default_factory=dict)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    practice_topics: list[str] = Field(default_factory=list)
    question_reviews: list[InterviewQuestionReviewOut] = Field(default_factory=list)
    summary: str
    created_at: datetime
    updated_at: datetime
