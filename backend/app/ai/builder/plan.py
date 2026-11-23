"""Builder step 1: uploaded material -> a short outline for the teacher to review and approve."""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import prompts
from app.ai.builder.llm import ask
from app.ai.builder.schemas import AI_MAX_WEEKS, BuildError, Plan
from app.ai.retrieval import format_chunks
from app.core.db import SessionLocal
from app.models import ContentChunk, Course, CourseFile
from app.models.enums import FileStatus

logger = logging.getLogger(__name__)

MAX_PLAN_CHARS = 30_000


def set_build_state(session: Session, course_id: uuid.UUID, status: str, error: str | None = None) -> None:
    course = session.get(Course, course_id)
    if course is not None:
        course.build_status, course.build_error = status, error
        session.commit()


def fail_build(session: Session, course_id: uuid.UUID, exc: Exception, what: str) -> None:
    """Store a teacher-safe failure message. Unexpected errors are logged, never shown."""
    session.rollback()
    if isinstance(exc, BuildError):
        message = str(exc)
    else:
        logger.exception("%s failed for %s", what, course_id)
        message = "The AI service had a problem, please try again"
    set_build_state(session, course_id, "failed", message[:500])


def _ordered_chunks(session: Session, course_id: uuid.UUID) -> list[ContentChunk]:
    return list(session.scalars(
        select(ContentChunk)
        .join(CourseFile, CourseFile.file_id == ContentChunk.file_id)
        .where(CourseFile.course_id == course_id, CourseFile.status == FileStatus.ready)
        .order_by(CourseFile.uploaded_at, CourseFile.file_id, ContentChunk.position)
    ))


def _plan_material(chunks: list[ContentChunk]) -> str:
    """All the material in order; if too long, keep evenly spaced chunks so the whole range is covered."""
    total = sum(len(c.chunk_text) for c in chunks)
    if total > MAX_PLAN_CHARS:
        keep = max(1, int(len(chunks) * MAX_PLAN_CHARS / total))
        chunks = [chunks[int(i * len(chunks) / keep)] for i in range(keep)]
    return format_chunks(chunks)[:MAX_PLAN_CHARS * 2]


def generate_plan(course_id: uuid.UUID) -> None:
    """Background job. Never raises; the outcome is stored on the course (build_status / build_error).

    The new plan starts unapproved: the teacher edits it, then approves it before lessons are written.
    """
    with SessionLocal() as session:
        try:
            course = session.get(Course, course_id)
            if course is None:
                return
            chunks = _ordered_chunks(session, course_id)
            if not chunks:
                raise BuildError("No processed material found. Upload files and wait until they are ready.")
            plan = ask(
                Plan, prompts.course_plan_messages(_plan_material(chunks)),
                feature="course_builder", org_id=course.org_id, user_id=course.teacher_id,
            )
            course.plan = [
                {"week_no": i, "title": w.title.strip(), "summary": w.summary.strip()}
                for i, w in enumerate(plan.weeks[:AI_MAX_WEEKS], start=1)
            ]
            course.plan_approved = False
            course.build_status, course.build_error = "ready", None
            session.commit()
        except Exception as exc:
            fail_build(session, course_id, exc, "Course plan")
