import logging
import uuid

from sqlalchemy import delete

from app.ai.ingestion.chunking import chunk
from app.ai.embeddings import embed
from app.ai.ingestion.extract import ExtractError, extract
from app.core import storage
from app.core.db import SessionLocal
from app.models import ContentChunk, CourseFile
from app.models.enums import FileStatus

logger = logging.getLogger(__name__)

EMBED_BATCH = 32


def ingest_file(file_id: uuid.UUID) -> None:

    with SessionLocal() as session:
        record = session.get(CourseFile, file_id)
        if record is None or not record.file_url:
            return
        record.status = FileStatus.processing
        record.error_message = None
        session.commit()

        try:
            data = storage.download(record.file_url)
            chunks = chunk(extract(record.file_type, data))
            if not chunks:
                raise ExtractError("No readable text found (is this a scanned file?)")

            vectors: list[list[float]] = []
            for i in range(0, len(chunks), EMBED_BATCH):
                vectors.extend(embed([text for _, text in chunks[i:i + EMBED_BATCH]]))

            session.execute(delete(ContentChunk).where(ContentChunk.file_id == record.file_id))
            session.add_all(
                ContentChunk(file_id=record.file_id, position=i, chunk_text=text, source_ref=ref, embedding=vec)
                for i, ((ref, text), vec) in enumerate(zip(chunks, vectors))
            )
            record.status = FileStatus.ready
            session.commit()
        except Exception as exc:
            session.rollback()
            if isinstance(exc, ExtractError):
                message = str(exc)
            else:
                logger.exception("Ingest failed for file %s", file_id)
                message = "Could not process this file, please try again"
            record = session.get(CourseFile, file_id)  # file may have been deleted meanwhile
            if record is not None:
                record.status = FileStatus.failed
                record.error_message = message[:500]
                session.commit()
