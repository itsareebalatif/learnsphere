"""Shapes the AI must return, and the limits teachers' edits must respect. Shared with the courses API."""

from typing import Literal

from pydantic import BaseModel, Field

AI_MAX_WEEKS = 6    # the AI never proposes more than this (token budget)
MAX_WEEKS = 12      # a teacher may add weeks up to this
STALE_BUILD_MINUTES = 15  # a "building" course older than this is treated as a crashed build


class BuildError(Exception):
    """Building failed. The message is safe to show to the teacher."""


class WeekPlan(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(default="", max_length=2000)


class Plan(BaseModel):
    weeks: list[WeekPlan] = Field(min_length=1)


class Criterion(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    max_points: float = Field(gt=0, le=100)


class RubricData(BaseModel):
    criteria: list[Criterion] = Field(min_length=1, max_length=10)


class CodeTest(BaseModel):
    input: str = Field(default="", max_length=2000)
    expected_output: str = Field(max_length=2000)
    hidden: bool = False  # hidden tests are never shown to students (FR-21)


class GeneratedQuestion(BaseModel):
    type: Literal["mcq", "short_answer", "essay", "code"]
    question_text: str = Field(min_length=1, max_length=2000)
    options: list[str] | None = None
    correct_answer: str = Field(default="", max_length=4000)
    difficulty: float = 0.5
    rubric: RubricData | None = None
    language: str | None = Field(default=None, max_length=30)
    test_cases: list[CodeTest] | None = None


class GeneratedLesson(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=30_000)
    questions: list[dict] = Field(default_factory=list)
