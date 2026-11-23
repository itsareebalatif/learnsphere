"""All prompt templates, one module per feature. Import from here: `from app.ai import prompts`."""

from app.ai.prompts.builder import course_plan_messages, lesson_messages
from app.ai.prompts.common import NOT_IN_COURSE, UNTRUSTED
from app.ai.prompts.grader import grader_messages
from app.ai.prompts.tutor import tutor_messages

__all__ = [
    "NOT_IN_COURSE", "UNTRUSTED",
    "course_plan_messages", "lesson_messages", "tutor_messages", "grader_messages",
]
