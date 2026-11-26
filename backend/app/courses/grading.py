"""Teacher grading: see the answers that need a human mark (short answer, essay, code) and give them one."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.builder.schemas import Criterion
from app.core.errors import BadRequestError, NotFoundError
from app.courses.service import get_owned_course
from app.models import Lesson, Question, Rubric, Submission, SubmissionAnswer, User


class GradingItem(BaseModel):
    answer_id: uuid.UUID
    student_name: str
    student_email: str
    week_no: int
    lesson_title: str
    question_type: str
    question_text: str
    reference_answer: str  # the teacher's own model answer, shown only to the teacher
    rubric: list[Criterion] = []
    language: str | None = None
    answer_text: str
    status: Literal["graded", "pending"]
    points_awarded: float | None
    max_points: float
    feedback: str | None
    submitted_at: datetime


class GradeIn(BaseModel):
    points: float = Field(ge=0)
    feedback: str | None = Field(default=None, max_length=2000)


class GradingQueue(BaseModel):
    pending_count: int
    items: list[GradingItem]


def _items(session: Session, course_id: uuid.UUID, status: str) -> list[GradingItem]:
    query = (
        select(SubmissionAnswer, Submission, User, Lesson, Question, Rubric)
        .join(Submission, Submission.submission_id == SubmissionAnswer.submission_id)
        .join(User, User.user_id == Submission.student_id)
        .join(Lesson, Lesson.lesson_id == Submission.lesson_id)
        .outerjoin(Question, Question.question_id == SubmissionAnswer.question_id)
        .outerjoin(Rubric, Rubric.rubric_id == Question.rubric_id)
        .where(Submission.course_id == course_id, SubmissionAnswer.question_type != "mcq")
        .order_by(Submission.submitted_at, Lesson.week_no, SubmissionAnswer.position)
    )
    if status != "all":
        query = query.where(SubmissionAnswer.status == status)
    return [
        GradingItem(
            answer_id=a.answer_id, student_name=u.full_name, student_email=u.email,
            week_no=lesson.week_no, lesson_title=lesson.title, question_type=a.question_type,
            question_text=q.question_text if q else "(this question was deleted)",
            reference_answer=q.correct_answer if q else "",
            rubric=[Criterion.model_validate(c) for c in (rubric.criteria if rubric else [])],
            language=q.language if q else None, answer_text=a.answer_text, status=a.status,
            points_awarded=a.points_awarded, max_points=a.max_points, feedback=a.feedback,
            submitted_at=s.submitted_at,
        )
        for a, s, u, lesson, q, rubric in session.execute(query)
    ]


def queue(session: Session, teacher: User, course_id: uuid.UUID, status: str) -> GradingQueue:
    course = get_owned_course(session, teacher, course_id)
    pending = _items(session, course.course_id, "pending")
    return GradingQueue(pending_count=len(pending), items=pending if status == "pending" else _items(session, course.course_id, status))


def grade_answer(session: Session, teacher: User, answer_id: uuid.UUID, data: GradeIn) -> GradingItem:
    """Save a mark (or change an earlier one), then recompute the student's submission total."""
    answer = session.get(SubmissionAnswer, answer_id)
    submission = session.get(Submission, answer.submission_id) if answer else None
    if answer is None or answer.question_type == "mcq":
        raise NotFoundError("Answer not found")
    course = get_owned_course(session, teacher, submission.course_id)  # 404 for other teachers' courses
    if data.points > answer.max_points:
        raise BadRequestError(f"The maximum for this question is {answer.max_points:g}")

    answer.points_awarded = data.points
    answer.feedback = (data.feedback or "").strip() or None
    answer.status, answer.graded_by = "graded", "teacher"
    session.flush()
    answers = session.scalars(select(SubmissionAnswer).where(SubmissionAnswer.submission_id == submission.submission_id)).all()
    submission.score = sum(a.points_awarded or 0 for a in answers)
    submission.status = "pending" if any(a.status == "pending" for a in answers) else "graded"
    session.commit()
    return next(item for item in _items(session, course.course_id, "all") if item.answer_id == answer_id)
