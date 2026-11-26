import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class StudentCourseOut(BaseModel):
    course_id: uuid.UUID
    title: str
    subject: str | None
    teacher_name: str
    enrolled: bool = True


class StudentTest(BaseModel):
    input: str
    expected_output: str


class StudentQuestion(BaseModel):
    """A question as a student sees it: no answers, no hidden tests, no rubric."""

    question_id: uuid.UUID
    type: Literal["mcq", "short_answer", "essay", "code"]
    question_text: str
    options: list[str] | None = None
    points: float
    language: str | None = None
    sample_tests: list[StudentTest] = []


class StudentLesson(BaseModel):
    lesson_id: uuid.UUID
    week_no: int
    title: str
    content: str
    questions: list[StudentQuestion]


class StudentCourseView(BaseModel):
    course_id: uuid.UUID
    title: str
    subject: str | None
    teacher_name: str
    version: int
    lessons: list[StudentLesson]


class TutorAsk(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    lesson_id: uuid.UUID | None = None  # the lesson the student is reading, if any


class TutorSource(BaseModel):
    label: str
    title: str


class TutorMessageOut(BaseModel):
    message_id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    sources: list[TutorSource] = []
    created_at: datetime

    model_config = {"from_attributes": True}

    @field_validator("sources", mode="before")
    @classmethod
    def _none_is_empty(cls, v):
        return v or []


class AnswerIn(BaseModel):
    question_id: uuid.UUID
    answer: str = Field(default="", max_length=10_000)


class SubmitIn(BaseModel):
    answers: list[AnswerIn] = Field(max_length=100)


class AnswerOut(BaseModel):
    question_id: uuid.UUID | None
    question_type: str
    answer_text: str
    status: Literal["graded", "pending"]
    points_awarded: float | None
    max_points: float
    is_correct: bool | None
    feedback: str | None

    model_config = {"from_attributes": True}


class SubmissionOut(BaseModel):
    submission_id: uuid.UUID
    lesson_id: uuid.UUID
    status: Literal["graded", "pending"]
    score: float
    max_score: float
    submitted_at: datetime
    answers: list[AnswerOut]

    model_config = {"from_attributes": True}
