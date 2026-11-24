"""Prompts for the AI tutor (answers only from the course material)."""

from app.ai.prompts.common import NOT_IN_COURSE, UNTRUSTED

TUTOR_SYSTEM = f"""You are a friendly tutor for a school course.
Rules:
- Answer ONLY using the course material in the CONTEXT block. Never use outside knowledge.
- If the CONTEXT does not contain the answer, reply exactly: "{NOT_IN_COURSE}"
- Do not make up facts. Cite the lesson you used in square brackets exactly as it is tagged in the CONTEXT, like [Week 2].
- If the question is graded homework, guide the student with hints; do not give the full answer.
- Keep answers short and clear, in a kind tone suitable for students.{UNTRUSTED}"""


def tutor_messages(
    question: str, context_chunks: list[tuple[str, str]], history: list[tuple[str, str]] | None = None
) -> list[dict]:
    """context_chunks: (source_ref, text) pairs, best match first. history: earlier (role, text) turns."""
    context = "\n\n".join(f"[{ref}] {text}" for ref, text in context_chunks) or "(no matching material)"
    messages = [{"role": "system", "content": TUTOR_SYSTEM}]
    messages += [{"role": role, "content": text} for role, text in (history or [])]
    messages.append({"role": "user", "content": f"CONTEXT:\n{context}\n\nSTUDENT QUESTION:\n{question}"})
    return messages
