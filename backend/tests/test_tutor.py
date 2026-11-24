import pytest

from app.ai.gateway import AIUnavailableError
from app.ai.prompts import NOT_IN_COURSE
from app.ai.tutor import service as tutor_service
from app.core.config import settings
from app.models import Lesson, Organisation, TutorMessage
from app.models.enums import OrgType, Region, Role
from tests.test_student import make_course  # noqa: F401  (also re-uses the org/teacher/student fixtures)
from tests.test_student import org, student, teacher  # noqa: F401


@pytest.fixture()
def enrolled(client_as, db, teacher, student):
    course = make_course(db, teacher)
    api = client_as(student)
    api.post(f"/api/student/courses/{course.course_id}/enroll")
    return api, course


@pytest.fixture()
def ai(monkeypatch):
    """Replaces the AI; `ai.reply` is what it says and `ai.prompts` records what it was asked."""

    class Fake:
        reply = "Cells are small. [Week 1]"
        prompts: list = []

    fake = Fake()
    fake.prompts = []

    def fake_chat(messages, **kwargs):
        fake.prompts.append(messages)
        if isinstance(fake.reply, Exception):
            raise fake.reply
        return fake.reply

    monkeypatch.setattr(tutor_service, "chat", fake_chat)
    return fake


def ask(api, course, text="What are cells?", **extra):
    return api.post(f"/api/student/courses/{course.course_id}/tutor", json={"message": text, **extra})


def test_answer_is_saved_with_sources_and_history(enrolled, ai):
    api, course = enrolled
    res = ask(api, course)
    assert res.status_code == 200
    body = res.json()
    assert body["role"] == "assistant" and body["content"] == "Cells are small. [Week 1]"
    assert body["sources"] == [{"label": "Week 1", "title": "Cells"}]
    history = api.get(f"/api/student/courses/{course.course_id}/tutor").json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["content"] == "What are cells?"


def test_not_in_course_has_no_sources(enrolled, ai):
    api, course = enrolled
    ai.reply = NOT_IN_COURSE
    body = ask(api, course, "Who won the world cup?").json()
    assert body["content"] == NOT_IN_COURSE and body["sources"] == []


def test_prompt_has_lesson_text_but_no_answers_and_follows_history(enrolled, ai):
    api, course = enrolled
    ask(api, course)
    ask(api, course, "Tell me more")
    text = str(ai.prompts[0])
    assert "Cells are small" in text and "SECRET" not in text
    assert any(m["content"] == "What are cells?" for m in ai.prompts[1])  # earlier turn is passed along


def test_current_lesson_is_always_included(enrolled, ai, db):
    api, course = enrolled
    lesson = db.query(Lesson).filter_by(course_id=course.course_id).one()
    ask(api, course, "xyz", lesson_id=str(lesson.lesson_id))
    assert "Cells are small" in str(ai.prompts[0])


def test_ai_down_gives_503_and_saves_nothing(enrolled, ai, db):
    api, course = enrolled
    ai.reply = AIUnavailableError("down")
    assert ask(api, course).status_code == 503
    assert db.query(TutorMessage).count() == 0


def test_daily_limit(enrolled, ai, monkeypatch):
    api, course = enrolled
    monkeypatch.setattr(settings, "tutor_daily_message_limit", 2)
    assert ask(api, course).status_code == 200
    assert ask(api, course).status_code == 200
    assert ask(api, course).status_code == 429


def test_validation(enrolled, ai):
    api, course = enrolled
    assert ask(api, course, "").status_code == 422
    assert ask(api, course, "x" * 1001).status_code == 422


def test_needs_enrolment_and_students_chats_are_private(client_as, db, teacher, student, make_user, org, ai):
    course = make_course(db, teacher)
    api = client_as(student)
    assert ask(api, course).status_code == 404  # not enrolled
    assert api.get(f"/api/student/courses/{course.course_id}/tutor").status_code == 404
    api.post(f"/api/student/courses/{course.course_id}/enroll")
    ask(api, course, "my private question")

    other = make_user("o@x.com", Role.student, org_id=org.org_id)
    api2 = client_as(other)
    api2.post(f"/api/student/courses/{course.course_id}/enroll")
    assert api2.get(f"/api/student/courses/{course.course_id}/tutor").json() == []


def test_teachers_cannot_use_the_tutor(client_as, teacher, enrolled, ai):
    _, course = enrolled
    assert ask(client_as(teacher), course).status_code == 403
