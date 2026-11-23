"""Turn matching chunks into a text block with [source] tags. Shared by the course builder and the tutor."""

import uuid
from typing import Iterable

from sqlalchemy.orm import Session

from app.ai.embeddings import embed
from app.ai.retrieval.search import search_chunks
from app.models import ContentChunk


def format_chunks(chunks: Iterable[ContentChunk]) -> str:
    return "\n\n".join(f"[{c.source_ref}] {c.chunk_text}" for c in chunks)


def retrieve_context(session: Session, course_id: uuid.UUID, topic: str, k: int, max_chars: int) -> str:
    """The k chunks of this course closest to `topic`, formatted and capped at max_chars."""
    found = search_chunks(session, course_id, embed([topic])[0], k)
    return format_chunks(found)[:max_chars]
