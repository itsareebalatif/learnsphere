import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.lesson import Lesson
    from app.models.rubric import Rubric


class Question(Base):
    """A question attached to a lesson (mcq, short_answer, essay or code).

    Essay / code questions can carry a rubric. Code questions also have a language and test cases:
    [{"input": str, "expected_output": str, "hidden": bool}, ...].
    """

    __tablename__ = "questions"

    question_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("lessons.lesson_id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[Optional[list]] = mapped_column(JSON)  # only for mcq
    correct_answer: Mapped[str] = mapped_column(Text, nullable=False, default="")
    difficulty: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    points: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    language: Mapped[Optional[str]] = mapped_column(String(30))  # code questions only
    test_cases: Mapped[Optional[list]] = mapped_column(JSON)  # code questions only
    rubric_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rubrics.rubric_id", ondelete="SET NULL"), index=True
    )

    lesson: Mapped["Lesson"] = relationship(back_populates="questions")
    # The rubric belongs to this question: deleting or replacing the question removes it too.
    rubric: Mapped[Optional["Rubric"]] = relationship(cascade="all, delete-orphan", single_parent=True)
