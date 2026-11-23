import uuid
from datetime import datetime

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.ai.builder.schemas import MAX_WEEKS, CodeTest, Criterion
from app.models.enums import CourseStatus, FileStatus


class CourseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    subject: str | None = Field(default=None, max_length=80)


class CourseOut(BaseModel):
    course_id: uuid.UUID
    title: str
    subject: str | None
    status: CourseStatus
    version: int
    file_count: int
    lesson_count: int = 0
    approved_count: int = 0
    build_status: Literal["idle", "building", "ready", "failed"] = "idle"
    build_error: str | None = None
    plan_weeks: int = 0
    plan_approved: bool = False
    created_at: datetime


class FileOut(BaseModel):
    file_id: uuid.UUID
    file_name: str
    file_type: str
    status: FileStatus
    error_message: str | None
    uploaded_at: datetime

    model_config = {"from_attributes": True}


class RubricOut(BaseModel):
    rubric_id: uuid.UUID
    title: str
    criteria: list[Criterion]
    max_score: float

    model_config = {"from_attributes": True}


class QuestionOut(BaseModel):
    question_id: uuid.UUID
    type: Literal["mcq", "short_answer", "essay", "code"]
    question_text: str
    options: list[str] | None
    correct_answer: str
    difficulty: float
    points: float
    language: str | None = None
    test_cases: list[CodeTest] | None = None
    rubric: RubricOut | None = None

    model_config = {"from_attributes": True}


class LessonOut(BaseModel):
    lesson_id: uuid.UUID
    week_no: int
    title: str
    content: str
    approved: bool
    questions: list[QuestionOut]

    model_config = {"from_attributes": True}


class LessonUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1, max_length=30_000)
    approved: bool | None = None

    @field_validator("title")
    @classmethod
    def _strip_title(cls, v: str | None) -> str | None:
        v = v.strip() if v is not None else v
        if v is not None and not v:
            raise ValueError("Title cannot be empty")
        return v


class QuestionUpdate(BaseModel):
    question_text: str | None = Field(default=None, min_length=1, max_length=2000)
    options: list[str] | None = Field(default=None, max_length=6)
    correct_answer: str | None = Field(default=None, max_length=4000)
    difficulty: float | None = Field(default=None, ge=0, le=1)
    points: float | None = Field(default=None, ge=0, le=100)
    language: str | None = Field(default=None, min_length=1, max_length=30)  # code questions only
    test_cases: list[CodeTest] | None = Field(default=None, min_length=1, max_length=20)  # code questions only
    rubric: list[Criterion] | None = Field(default=None, min_length=1, max_length=10)  # essay / code only (criteria)


class PlanWeek(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(default="", max_length=2000)

    @field_validator("title")
    @classmethod
    def _strip_title(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Title cannot be empty")
        return v


class PlanUpdate(BaseModel):
    """The teacher's edited outline (replaces the old one). Send approved=true when it is final."""

    weeks: list[PlanWeek] = Field(min_length=1, max_length=MAX_WEEKS)
    approved: bool = False


class PlanWeekOut(PlanWeek):
    week_no: int


class PlanOut(BaseModel):
    weeks: list[PlanWeekOut]
    approved: bool
