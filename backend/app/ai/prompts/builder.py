"""Prompts for the AI course builder: outline first, then one lesson per week."""

from app.ai.prompts.common import UNTRUSTED

PLAN_MIN_WEEKS, PLAN_MAX_WEEKS = 4, 6  

COURSE_PLAN_SYSTEM = f"""You design courses from teaching material.
Reply with ONLY a JSON object, no other text, in this shape:
{{"weeks": [{{"title": "...", "summary": "..."}}]}}
Create a plan of {PLAN_MIN_WEEKS} to {PLAN_MAX_WEEKS} weeks (fewer only if the material is too short).
Use only topics found in the material. Keep each summary to one or two sentences.""" + UNTRUSTED

LESSON_SYSTEM = """You write one weekly lesson for a course, using only the given material.
Reply with ONLY a JSON object, no other text, in this shape:
{"title": "...", "content": "lesson text in Markdown",
 "questions": [{"type": "mcq|short_answer|essay|code", "question_text": "...",
                "options": ["..."], "correct_answer": "...", "difficulty": 0.5,
                "rubric": {"criteria": [{"name": "...", "description": "...", "max_points": 5}]},
                "language": "python",
                "test_cases": [{"input": "...", "expected_output": "...", "hidden": false}]}]}
Rules:
- Write 3 to 5 questions. Every question must be answerable from the material.
- "options" only for mcq (2 to 6 options, correct_answer must be one of them).
- Include exactly one essay or code question as a small project, with a "rubric" of 2 to 5 criteria.
- Use "code" only when the material is about programming. Then give "language" and 2 to 4 "test_cases",
  at least one with "hidden": true. correct_answer is a reference solution.
- Leave out the fields that do not apply to a questions type.""" + UNTRUSTED


def course_plan_messages(material: str) -> list[dict]:
    return [
        {"role": "system", "content": COURSE_PLAN_SYSTEM},
        {"role": "user", "content": f"<material>\n{material}\n</material>"},
    ]


def lesson_messages(week_no: int, week_title: str, material: str, summary: str = "") -> list[dict]:
    focus = f"WEEK {week_no}: {week_title}" + (f"\nFOCUS: {summary}" if summary else "")
    return [
        {"role": "system", "content": LESSON_SYSTEM},
        {"role": "user", "content": f"{focus}\n\n<material>\n{material}\n</material>"},
    ]
