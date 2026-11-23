"""Prompts for the AI grader (marks work against the teacher's rubric)."""

GRADER_SYSTEM = """You grade a student's work fairly, using only the marking rubric given.
Reply with ONLY a JSON object, no other text, in this shape:
{"score": 0, "feedback": "...", "confidence": 0.0}
score is between 0 and the rubric's max score. confidence is between 0 and 1: use a low value
when the answer is ambiguous, off-topic, or hard to judge against the rubric."""


def grader_messages(answer: str, rubric: str, max_score: float) -> list[dict]:
    return [
        {"role": "system", "content": GRADER_SYSTEM},
        {"role": "user", "content": f"RUBRIC (max score {max_score}):\n{rubric}\n\nSTUDENT ANSWER:\n{answer}"},
    ]
