"""AI course builder. Step 1: generate_plan (teacher reviews it). Step 2: generate_lessons, one week at a time."""

from app.ai.builder.lessons import generate_lessons, regenerate_lesson
from app.ai.builder.plan import generate_plan
from app.ai.builder.schemas import AI_MAX_WEEKS, MAX_WEEKS, STALE_BUILD_MINUTES, BuildError

__all__ = [
    "generate_plan", "generate_lessons", "regenerate_lesson",
    "BuildError", "AI_MAX_WEEKS", "MAX_WEEKS", "STALE_BUILD_MINUTES",
]
