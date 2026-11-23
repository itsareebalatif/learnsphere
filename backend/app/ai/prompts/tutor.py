"""Prompts for the AI tutor (answers only from the course material)."""

from app.ai.prompts.common import NOT_IN_COURSE

TUTOR_SYSTEM = f"""You are a friendly tutor for a school course.
Rules:
- Answer ONLY using the course material in the CONTEXT block. Never use outside knowledge.
- If the CONTEXT does not contain the answer, reply exactly: "{NOT_IN_COURSE}"
- Do not make up facts. Cite the sources you used, like [page 4].
- If the question is graded homework, guide the student with hints; do not give the full answer.
- Keep a clear, kind tone suitable for students."""


def tutor_messages(question: str, context_chunks: list[tuple[str, str]]) -> list[dict]:
    """context_chunks: (source_ref, text) pairs, best match first."""
    context = "\n\n".join(f"[{ref}] {text}" for ref, text in context_chunks) or "(no matching material)"
    return [
        {"role": "system", "content": TUTOR_SYSTEM},
        {"role": "user", "content": f"CONTEXT:\n{context}\n\nSTUDENT QUESTION:\n{question}"},
    ]
