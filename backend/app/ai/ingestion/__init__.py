"""Reading uploaded files into searchable chunks: extract text, split, embed, store."""

from app.ai.ingestion.pipeline import ingest_file

__all__ = ["ingest_file"]
