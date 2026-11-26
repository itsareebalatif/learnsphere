"""Students submit answers to a lesson's questions. Multiple choice is graded at once; the rest waits."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.models import Course, Lesson, Submission, SubmissionAnswer, User
from app.models.enums import CourseStatus
from app.student.schemas import SubmitIn
from app.student.service import _enrolled_ids


def _grade(question, answer: str) -> SubmissionAnswer:
    """One answer row. Only MCQ is graded here; short_answer / essay / code stay pending (no AI or sandbox yet)."""
    row = SubmissionAnswer(
        question_id=question.question_id, position=question.position, question_type=question.type,
        answer_text=answer, max_points=question.points, status="pending",
    )
    if question.type == "mcq":
        row.is_correct = answer.strip() == (question.correct_answer or "").strip()
        row.points_awarded = question.points if row.is_correct else 0.0
        row.status, row.graded_by = "graded", "auto"
    elif not answer.strip():  # nothing to grade: an empty answer is simply worth 0
        row.points_awarded, row.status, row.graded_by = 0.0, "graded", "auto"
    return row


def submit(session: Session, student: User, lesson_id: uuid.UUID, data: SubmitIn) -> Submission:
    lesson = session.get(Lesson, lesson_id)
    course = session.get(Course, lesson.course_id) if lesson else None
    # Same answer for missing / draft / unapproved / not enrolled: never reveal what exists.
    if (
        lesson is None or not lesson.approved or course.status != CourseStatus.published
        or course.course_id not in _enrolled_ids(session, student)
    ):
        raise NotFoundError("Lesson not found")
    questions = lesson.questions
    if not questions:
        raise BadRequestError("This lesson has no questions")

    given: dict[uuid.UUID, str] = {}
    for item in data.answers:
        if item.question_id in given:
            raise BadRequestError("Each question can be answered only once")
        given[item.question_id] = item.answer
    if not set(given) <= {q.question_id for q in questions}:
        raise BadRequestError("Some questions are not part of this lesson. Reload the page and try again.")
    for q in questions:
        if q.type == "mcq" and given.get(q.question_id, "").strip() not in ([""] + list(q.options or [])):
            raise BadRequestError("Choose one of the listed options")

    if session.scalar(select(Submission.submission_id).where(
        Submission.student_id == student.user_id, Submission.lesson_id == lesson_id
    )):
        raise ConflictError("You have already submitted this lesson")

    rows = [_grade(q, given.get(q.question_id, "")) for q in questions]
    submission = Submission(
        student_id=student.user_id, course_id=course.course_id, lesson_id=lesson_id,
        status="pending" if any(r.status == "pending" for r in rows) else "graded",
        score=sum(r.points_awarded or 0 for r in rows), max_score=sum(r.max_points for r in rows),
        answers=rows,
    )
    session.add(submission)
    session.commit()
    return submission


def list_submissions(session: Session, student: User, course_id: uuid.UUID) -> list[Submission]:
    """The student's own submissions for a course they can access."""
    course = session.get(Course, course_id)
    if course is None or course.status != CourseStatus.published or course_id not in _enrolled_ids(session, student):
        raise NotFoundError("Course not found")
    return list(session.scalars(
        select(Submission).where(Submission.student_id == student.user_id, Submission.course_id == course_id)
        .order_by(Submission.submitted_at)
    ))
