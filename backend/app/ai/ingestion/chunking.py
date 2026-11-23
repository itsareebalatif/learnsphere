"""Split extracted sections into overlapping chunks small enough for the embedding model."""

CHUNK_WORDS = 350  # roughly 450 tokens, under bge-small's 512-token limit
OVERLAP_WORDS = 40


def chunk(sections: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Return (source_ref, text) chunks. Chunks never span two sections, so citations stay exact."""
    step = CHUNK_WORDS - OVERLAP_WORDS
    chunks: list[tuple[str, str]] = []
    for ref, text in sections:
        words = text.split()
        for start in range(0, len(words), step):
            piece = words[start:start + CHUNK_WORDS]
            if piece:
                chunks.append((ref, " ".join(piece)))
            if start + CHUNK_WORDS >= len(words):
                break
    return chunks
