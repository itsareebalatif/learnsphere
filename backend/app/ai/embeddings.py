"""Text -> 384-number vectors, on CPU, for searching course content."""

from functools import lru_cache

from fastembed import TextEmbedding

from app.models.content_chunk import EMBEDDING_DIM

MODEL_NAME = "BAAI/bge-small-en-v1.5"


@lru_cache(maxsize=1)
def _model() -> TextEmbedding:
    # Loaded on first use, then reused. The first call downloads the model (~130 MB).
    return TextEmbedding(MODEL_NAME)


def embed(texts: list[str]) -> list[list[float]]:
    """Return one vector per input text, each EMBEDDING_DIM long (matches ContentChunk.embedding)."""
    if not texts:
        return []
    vectors = [vec.tolist() for vec in _model().embed(texts)]
    if any(len(v) != EMBEDDING_DIM for v in vectors):
        raise RuntimeError(f"Embedding model returned wrong size; expected {EMBEDDING_DIM}")
    return vectors
