"""Builder step 2: the approved outline -> one lesson (with questions) per week, generated one at a time."""

import logging
import uuid

from pydantic import ValidationError
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ai import prompts
from app.ai.builder.llm import ask
from app.ai.builder.plan import fail_build
from app.ai.builder.schemas import BuildError, GeneratedLesson, GeneratedQuestion
from app.ai.retrieval import retrieve_context
from app.core.db import SessionLocal
from app.models import Course, Lesson, Question, Rubric

logger = logging.getLogger(__name__)

MAX_LESSON_CHARS = 12_000
LESSON_CHUNKS = 8
MAX_QUESTIONS = 8
LESSON_MAX_TOKENS = 8000  # room for models that think before answering; still a hard stop


def clean_questions(raw_questions: list[dict]) -> list[GeneratedQuestion]:
    """Keep well-formed questions, drop broken ones (a bad question should not fail the lesson)."""
    good: list[GeneratedQuestion] = []
    for raw in raw_questions[:MAX_QUESTIONS]:
        try:
            q = GeneratedQuestion.model_validate(raw)
        except ValidationError:
            continue
        q.difficulty = min(1.0, max(0.0, q.difficulty))
        if q.type == "mcq":
            options = [o.strip() for o in (q.options or []) if isinstance(o, str) and o.strip()][:6]
            if len(options) < 2 or q.correct_answer.strip() not in options:
                continue
            q.options, q.correct_answer = options, q.correct_answer.strip()
        else:
            q.options = None
        if q.type == "code":
            if not q.test_cases:
                continue  # a code question without tests cannot be graded
            q.language = (q.language or "python").strip().lower()
        else:
            q.language, q.test_cases = None, None
        if q.type not in ("essay", "code"):
            q.rubric = None
        good.append(q)
    return good


def _question_rows(course_id: uuid.UUID, lesson: GeneratedLesson) -> list[Question]:
    rows = []
    for i, q in enumerate(clean_questions(lesson.questions)):
        rubric = None
        if q.rubric:
            criteria = [c.model_dump() for c in q.rubric.criteria]
            rubric = Rubric(
                course_id=course_id, title=q.question_text[:200], criteria=criteria,
                max_score=sum(c["max_points"] for c in criteria),
            )
        rows.append(Question(
            position=i, type=q.type, question_text=q.question_text.strip(), options=q.options,
            correct_answer=q.correct_answer, difficulty=q.difficulty, points=1.0,
            language=q.language, test_cases=[t.model_dump() for t in q.test_cases] if q.test_cases else None,
            rubric=rubric,
        ))
    return rows


def _generate_lesson(session: Session, course: Course, week_no: int, title: str, summary: str) -> GeneratedLesson:
    material = retrieve_context(session, course.course_id, f"{title}. {summary}", LESSON_CHUNKS, MAX_LESSON_CHARS)
    if not material:
        raise BuildError("No processed material found for this course")
    lesson = ask(
        GeneratedLesson, prompts.lesson_messages(week_no, title, material, summary),
        feature="course_builder", org_id=course.org_id, user_id=course.teacher_id,
        max_tokens=LESSON_MAX_TOKENS,
    )
    lesson.title = lesson.title.strip()
    return lesson


def _to_row(course_id: uuid.UUID, week_no: int, lesson: GeneratedLesson) -> Lesson:
    row = Lesson(week_no=week_no, title=lesson.title, content=lesson.content.strip(), approved=False)
    row.questions = _question_rows(course_id, lesson)
    return row


def generate_lessons(course_id: uuid.UUID) -> None:
    """Background job. Never raises; the outcome is stored on the course (build_status / build_error).

    Writes one lesson per approved plan week, one AI call at a time. Everything is generated in memory
    first and saved in one transaction, so a failure never leaves a half-written course.
    """
    with SessionLocal() as session:
        try:
            course = session.get(Course, course_id)
            if course is None:
                return
            if not course.plan or not course.plan_approved:
                raise BuildError("Approve the course plan before generating lessons")

            lessons = [
                _to_row(course_id, i, _generate_lesson(session, course, i, w["title"], w.get("summary", "")))
                for i, w in enumerate(course.plan, start=1)
            ]

            # Replace the old draft only now that everything was generated successfully.
            session.execute(delete(Lesson).where(Lesson.course_id == course_id))
            session.execute(delete(Rubric).where(Rubric.course_id == course_id))
            session.flush()
            session.expire(course, ["lessons"])
            course.lessons.extend(lessons)
            course.build_status, course.build_error = "ready", None
            session.commit()
        except Exception as exc:
            fail_build(session, course_id, exc, "Lesson generation")


def regenerate_lesson(session: Session, course: Course, lesson: Lesson) -> Lesson:
    """Rewrite one lesson (and its questions) from the course material. It goes back to draft."""
    summary = next((w.get("summary", "") for w in (course.plan or []) if w.get("week_no") == lesson.week_no), "")
    generated = _generate_lesson(session, course, lesson.week_no, lesson.title, summary)
    lesson.title, lesson.content, lesson.approved = generated.title, generated.content.strip(), False
    lesson.questions = _question_rows(course.course_id, generated)  # old questions and their rubrics are removed
    session.commit()
    return lesson
