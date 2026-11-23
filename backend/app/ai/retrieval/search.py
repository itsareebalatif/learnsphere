"""Find the course chunks most similar to a piece of text (vector search)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ContentChunk, CourseFile
from app.models.enums import FileStatus


def search_chunks(session: Session, course_id: uuid.UUID, vector: list[float], k: int = 8) -> list[ContentChunk]:
    """Top-k chunks of this course's processed files, closest first (cosine distance)."""
    return list(session.scalars(
        select(ContentChunk)
        .join(CourseFile, CourseFile.file_id == ContentChunk.file_id)
        .where(CourseFile.course_id == course_id, CourseFile.status == FileStatus.ready)
        .order_by(ContentChunk.embedding.cosine_distance(vector))
        .limit(k)
    ))
