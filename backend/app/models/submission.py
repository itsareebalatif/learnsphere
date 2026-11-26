import uuid
from datetime import datetime
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Submission(Base):
    """A student's answers to one lesson's questions. One per student per lesson (no re-submitting)."""

    __tablename__ = "submissions"
    __table_args__ = (UniqueConstraint("student_id", "lesson_id", name="uq_submission_student_lesson"),)

    submission_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    course_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False, index=True
    )
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("lessons.lesson_id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False)  # "graded" | "pending" (some answers await grading)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0)  # points awarded so far
    max_score: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    answers: Mapped[List["SubmissionAnswer"]] = relationship(cascade="all, delete-orphan", order_by="SubmissionAnswer.position")


class SubmissionAnswer(Base):
    """One answer. points_awarded / max_points are stored here, so later edits to the question never change a score."""

    __tablename__ = "submission_answers"

    answer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    submission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("submissions.submission_id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Kept (as null) if the teacher later deletes the question, so the student's history survives.
    question_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("questions.question_id", ondelete="SET NULL"), index=True
    )
    position: Mapped[int] = mapped_column(nullable=False, default=0)
    question_type: Mapped[str] = mapped_column(String(20), nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(10), nullable=False)  # "graded" | "pending"
    points_awarded: Mapped[Optional[float]] = mapped_column(Float)  # null while pending
    max_points: Mapped[float] = mapped_column(Float, nullable=False, default=1)
    is_correct: Mapped[Optional[bool]] = mapped_column(Boolean)  # set for auto-graded answers only
    feedback: Mapped[Optional[str]] = mapped_column(Text)
    graded_by: Mapped[Optional[str]] = mapped_column(String(10))  # "auto" now; "ai" / "teacher" later
