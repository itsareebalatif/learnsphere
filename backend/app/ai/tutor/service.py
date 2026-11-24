"""The AI tutor: answers a student's question using only the lessons of the course they are enrolled in.

It reads the published snapshot (what students see), so drafts and answer keys can never reach it.
"""

import re
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.gateway import AIUnavailableError, chat
from app.ai.prompts import NOT_IN_COURSE, tutor_messages
from app.core.config import settings
from app.core.errors import ServiceUnavailableError, TooManyRequestsError
from app.models import TutorChat, TutorMessage, User
from app.student import service as student_service
from app.student.schemas import StudentCourseView, StudentLesson

CURRENT_LESSON_CHARS = 6000
OTHER_LESSON_CHARS = 2500
OTHER_LESSONS = 2
HISTORY_TURNS = 6
MAX_ANSWER_TOKENS = 600


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", text.lower())}


def pick_context(view: StudentCourseView, question: str, lesson_id: uuid.UUID | None) -> list[tuple[str, str, str]]:
    """(tag, title, text) for the lesson the student is on, plus the lessons that best match the question."""
    chosen: list[tuple[StudentLesson, int]] = []
    current = next((lesson for lesson in view.lessons if lesson.lesson_id == lesson_id), None)
    if current:
        chosen.append((current, CURRENT_LESSON_CHARS))
    asked = _words(question)
    others = sorted(
        (lesson for lesson in view.lessons if lesson is not current),
        key=lambda lesson: len(asked & _words(f"{lesson.title} {lesson.content}")),
        reverse=True,
    )
    for lesson in others[: OTHER_LESSONS if current else OTHER_LESSONS + 1]:
        if asked & _words(f"{lesson.title} {lesson.content}"):  # skip lessons with no word in common
            chosen.append((lesson, OTHER_LESSON_CHARS))
    return [(f"Week {l.week_no}", l.title, l.content[:cap]) for l, cap in chosen]


def _get_chat(session: Session, student: User, course_id: uuid.UUID, create: bool) -> TutorChat | None:
    chat_row = session.scalar(
        select(TutorChat).where(TutorChat.student_id == student.user_id, TutorChat.course_id == course_id)
    )
    if chat_row is None and create:
        chat_row = TutorChat(student_id=student.user_id, course_id=course_id)
        session.add(chat_row)
        session.flush()
    return chat_row


def get_history(session: Session, student: User, course_id: uuid.UUID) -> list[TutorMessage]:
    student_service.get_course_view(session, student, course_id)  # same access rules as reading the course
    chat_row = _get_chat(session, student, course_id, create=False)
    return list(chat_row.messages) if chat_row else []


def _check_daily_limit(session: Session, student: User) -> None:
    since = datetime.now(timezone.utc) - timedelta(days=1)
    used = session.scalar(
        select(func.count()).select_from(TutorMessage)
        .join(TutorChat, TutorChat.chat_id == TutorMessage.chat_id)
        .where(TutorChat.student_id == student.user_id, TutorMessage.role == "user", TutorMessage.created_at >= since)
    )
    if used >= settings.tutor_daily_message_limit:
        raise TooManyRequestsError("You have reached today's tutor limit. Please try again tomorrow.")


def ask_tutor(
    session: Session, student: User, course_id: uuid.UUID, question: str, lesson_id: uuid.UUID | None
) -> TutorMessage:
    view = student_service.get_course_view(session, student, course_id)
    _check_daily_limit(session, student)
    chat_row = _get_chat(session, student, course_id, create=True)

    context = pick_context(view, question, lesson_id)
    history = [(m.role, m.content) for m in chat_row.messages[-HISTORY_TURNS:]]
    prompt = tutor_messages(question, [(tag, f"{title}\n{text}") for tag, title, text in context], history)
    try:
        reply = chat(
            prompt, feature="tutor", org_id=student.org_id, user_id=student.user_id,
            temperature=0.2, max_tokens=MAX_ANSWER_TOKENS,
        ).strip()
    except AIUnavailableError as exc:
        session.rollback()
        raise ServiceUnavailableError("The tutor is not available right now, please try again later") from exc

    cited = [] if reply == NOT_IN_COURSE else [
        {"label": tag, "title": title} for tag, title, _ in context if f"[{tag}]" in reply
    ]
    # Explicit times: both rows are written in one transaction, where now() would be identical.
    asked_at = datetime.now(timezone.utc)
    session.add(TutorMessage(chat_id=chat_row.chat_id, role="user", content=question, created_at=asked_at))
    answer = TutorMessage(
        chat_id=chat_row.chat_id, role="assistant", content=reply, sources=cited,
        created_at=asked_at + timedelta(milliseconds=1),
    )
    session.add(answer)
    session.commit()
    return answer
