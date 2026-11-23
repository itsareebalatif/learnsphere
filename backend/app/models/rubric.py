import uuid
from typing import List

from sqlalchemy import JSON, Float, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Rubric(Base):


    __tablename__ = "rubrics"

    rubric_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    course_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="Rubric")
    criteria: Mapped[List[dict]] = mapped_column(JSON, nullable=False, default=list)
    max_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
