from datetime import datetime, timezone
import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base


def get_utc_now():
    return datetime.now(timezone.utc)


class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    # A session is sourced from either a resume or a set of knowledge bases.
    resume_id = Column(String(36), ForeignKey("resumes.id", ondelete="CASCADE"), nullable=True)
    knowledge_base_ids = Column(JSON, nullable=True)
    # Snapshot of the source names at creation, so records stay readable after a knowledge base is deleted.
    source_title = Column(String(255), nullable=True)
    target_role = Column(String(120), nullable=False)
    difficulty = Column(String(50), nullable=False)
    # Number of main questions; each is followed by follow_up_count follow-up questions.
    question_count = Column(Integer, nullable=False, default=3)
    follow_up_count = Column(Integer, nullable=False, default=0)
    status = Column(String(50), nullable=False, default="created")
    current_question_index = Column(Integer, nullable=False, default=0)
    overall_score = Column(Integer, nullable=True)
    summary = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=get_utc_now)
    updated_at = Column(DateTime(timezone=True), default=get_utc_now, onupdate=get_utc_now)

    questions = relationship(
        "InterviewQuestion",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="InterviewQuestion.sort_order",
    )
    answers = relationship(
        "InterviewAnswer",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="InterviewAnswer.created_at",
    )
    report = relationship(
        "InterviewReport",
        back_populates="session",
        cascade="all, delete-orphan",
        uselist=False,
    )


class InterviewQuestion(Base):
    __tablename__ = "interview_questions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String(36), ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False)
    # Set on follow-up questions: the main question they dig into.
    parent_question_id = Column(String(36), ForeignKey("interview_questions.id", ondelete="CASCADE"), nullable=True)
    question = Column(Text, nullable=False)
    category = Column(String(80), nullable=False, default="resume")
    difficulty = Column(String(50), nullable=False)
    reference_points_json = Column(JSON, nullable=True)
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), default=get_utc_now)

    session = relationship("InterviewSession", back_populates="questions")
    answers = relationship(
        "InterviewAnswer",
        back_populates="question",
        cascade="all, delete-orphan",
        order_by="InterviewAnswer.created_at",
    )


class InterviewAnswer(Base):
    __tablename__ = "interview_answers"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String(36), ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False)
    question_id = Column(String(36), ForeignKey("interview_questions.id", ondelete="CASCADE"), nullable=False)
    answer_text = Column(Text, nullable=False)
    score = Column(Integer, nullable=True)
    feedback = Column(Text, nullable=True)
    rubric_scores_json = Column(JSON, nullable=True)
    strengths_json = Column(JSON, nullable=True)
    weaknesses_json = Column(JSON, nullable=True)
    follow_up_question = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=get_utc_now)

    session = relationship("InterviewSession", back_populates="answers")
    question = relationship("InterviewQuestion", back_populates="answers")


class InterviewReport(Base):
    __tablename__ = "interview_reports"
    __table_args__ = (UniqueConstraint("session_id", name="uq_interview_reports_session_id"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String(36), ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False)
    overall_score = Column(Integer, nullable=True)
    report_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=get_utc_now)
    updated_at = Column(DateTime(timezone=True), default=get_utc_now, onupdate=get_utc_now)

    session = relationship("InterviewSession", back_populates="report")
