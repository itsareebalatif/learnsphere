"""All prompt templates in one place. Each builder returns a chat `messages` list for gateway.chat()."""

NOT_IN_COURSE = "This is not in your course."

TUTOR_SYSTEM = f"""You are a friendly tutor for a school course.
Rules:
- Answer ONLY using the course material in the CONTEXT block. Never use outside knowledge.
- If the CONTEXT does not contain the answer, reply exactly: "{NOT_IN_COURSE}"
- Do not make up facts. Cite the sources you used, like [page 4].
- If the question is graded homework, guide the student with hints; do not give the full answer.
- Keep a clear, kind tone suitable for students."""

COURSE_PLAN_SYSTEM = """You design courses from teaching material.
Reply with ONLY a JSON object, no other text, in this shape:
{"weeks": [{"week_no": 1, "title": "...", "summary": "..."}]}
Create a 12-week plan (fewer weeks only if the material is too short). Use only topics found in the material."""

LESSON_SYSTEM = """You write one weekly lesson for a course, using only the given material.
Reply with ONLY a JSON object, no other text, in this shape:
{"title": "...", "content": "lesson text in Markdown",
 "questions": [{"type": "mcq|short_answer|essay", "question_text": "...",
                "options": ["..."], "correct_answer": "...", "difficulty": 0.5}]}
Write 3 to 5 questions. Every question must be answerable from the material."""

GRADER_SYSTEM = """You grade a student's work fairly, using only the marking rubric given.
Reply with ONLY a JSON object, no other text, in this shape:
{"score": 0, "feedback": "...", "confidence": 0.0}
score is between 0 and the rubric's max score. confidence is between 0 and 1: use a low value
when the answer is ambiguous, off-topic, or hard to judge against the rubric."""


def tutor_messages(question: str, context_chunks: list[tuple[str, str]]) -> list[dict]:
    """context_chunks: (source_ref, text) pairs, best match first."""
    context = "\n\n".join(f"[{ref}] {text}" for ref, text in context_chunks) or "(no matching material)"
    return [
        {"role": "system", "content": TUTOR_SYSTEM},
        {"role": "user", "content": f"CONTEXT:\n{context}\n\nSTUDENT QUESTION:\n{question}"},
    ]


def course_plan_messages(material: str) -> list[dict]:
    return [
        {"role": "system", "content": COURSE_PLAN_SYSTEM},
        {"role": "user", "content": f"MATERIAL:\n{material}"},
    ]


def lesson_messages(week_no: int, week_title: str, material: str) -> list[dict]:
    return [
        {"role": "system", "content": LESSON_SYSTEM},
        {"role": "user", "content": f"WEEK {week_no}: {week_title}\n\nMATERIAL:\n{material}"},
    ]


def grader_messages(answer: str, rubric: str, max_score: float) -> list[dict]:
    return [
        {"role": "system", "content": GRADER_SYSTEM},
        {"role": "user", "content": f"RUBRIC (max score {max_score}):\n{rubric}\n\nSTUDENT ANSWER:\n{answer}"},
    ]
