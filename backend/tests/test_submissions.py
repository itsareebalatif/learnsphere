import pytest

from app.models import Lesson, Question, Submission, SubmissionAnswer
from app.models.enums import CourseStatus, Role
from tests.test_student import make_course, org, student, teacher  # noqa: F401


@pytest.fixture()
def setup(client_as, db, teacher, student):
    """Published course with lesson questions: mcq (2+2), code (Add). Student is enrolled."""
    course = make_course(db, teacher)
    lesson = db.query(Lesson).filter_by(course_id=course.course_id).one()
    lesson.questions.append(Question(position=2, type="short_answer", question_text="Define a cell", correct_answer="unit of life"))
    db.commit()
    api = client_as(student)
    api.post(f"/api/student/courses/{course.course_id}/enroll")
    qs = {q.type: q for q in lesson.questions}
    return api, course, lesson, qs


def submit(api, lesson, answers):
    return api.post(f"/api/student/lessons/{lesson.lesson_id}/submit", json={"answers": answers})


def ans(q, text):
    return {"question_id": str(q.question_id), "answer": text}


def test_mcq_is_graded_now_and_the_rest_wait(setup):
    api, _, lesson, qs = setup
    res = submit(api, lesson, [ans(qs["mcq"], "4"), ans(qs["code"], "print(3)"), ans(qs["short_answer"], "a cell")])
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["status"] == "pending" and body["score"] == 1 and body["max_score"] == 3
    by_type = {a["question_type"]: a for a in body["answers"]}
    assert by_type["mcq"]["status"] == "graded" and by_type["mcq"]["is_correct"] is True and by_type["mcq"]["points_awarded"] == 1
    for kind in ("code", "short_answer"):
        assert by_type[kind]["status"] == "pending" and by_type[kind]["points_awarded"] is None


def test_wrong_mcq_scores_zero(setup):
    api, _, lesson, qs = setup
    body = submit(api, lesson, [ans(qs["mcq"], "3")]).json()
    mcq = next(a for a in body["answers"] if a["question_type"] == "mcq")
    assert mcq["is_correct"] is False and mcq["points_awarded"] == 0 and body["score"] == 0


def test_blank_text_answers_are_graded_zero_so_nothing_waits_for_nothing(setup):
    api, _, lesson, qs = setup
    body = submit(api, lesson, [ans(qs["mcq"], "4")]).json()
    assert body["status"] == "graded" and body["score"] == 1
    assert all(a["status"] == "graded" for a in body["answers"])


def test_correct_answers_never_appear_in_the_response(setup):
    api, _, lesson, qs = setup
    text = submit(api, lesson, [ans(qs["mcq"], "3")]).text
    assert "correct_answer" not in text and "unit of life" not in text


def test_cannot_submit_twice(setup, db):
    api, _, lesson, qs = setup
    assert submit(api, lesson, [ans(qs["mcq"], "3")]).status_code == 201
    assert submit(api, lesson, [ans(qs["mcq"], "4")]).status_code == 409
    assert db.query(Submission).count() == 1


def test_validation(setup, db):
    api, _, lesson, qs = setup
    assert submit(api, lesson, [ans(qs["mcq"], "banana")]).status_code == 400  # not an option
    assert submit(api, lesson, [ans(qs["mcq"], "4"), ans(qs["mcq"], "3")]).status_code == 400  # duplicate
    assert submit(api, lesson, [{"question_id": "00000000-0000-0000-0000-000000000000", "answer": "x"}]).status_code == 400
    assert db.query(Submission).count() == 0


def test_score_survives_later_question_edits_and_deletion(setup, db):
    api, course, lesson, qs = setup
    submit(api, lesson, [ans(qs["mcq"], "4")])
    qs["mcq"].correct_answer, qs["mcq"].points = "3", 5
    db.delete(qs["short_answer"])
    db.commit()
    body = api.get(f"/api/student/courses/{course.course_id}/submissions").json()[0]
    assert body["score"] == 1 and body["max_score"] == 3
    # The answer row is kept. (Postgres also sets its question_id to null; SQLite tests do not enforce that.)
    assert any(a["question_type"] == "short_answer" for a in body["answers"])


def test_unavailable_lessons_are_hidden(client_as, db, setup, make_user, org, student):
    api, course, lesson, qs = setup
    outsider = make_user("o@x.com", Role.student, org_id=org.org_id)  # not enrolled
    assert submit(client_as(outsider), lesson, [ans(qs["mcq"], "4")]).status_code == 404
    assert client_as(outsider).get(f"/api/student/courses/{course.course_id}/submissions").status_code == 404

    student_api = client_as(student)  # client_as swaps the logged-in user for every client, so re-select
    lesson.approved = False  # teacher un-approves
    db.commit()
    assert submit(student_api, lesson, [ans(qs["mcq"], "4")]).status_code == 404
    lesson.approved = True
    course.status = CourseStatus.draft  # unpublished
    db.commit()
    assert submit(student_api, lesson, [ans(qs["mcq"], "4")]).status_code == 404


def test_students_only_see_their_own_submissions(client_as, db, setup, make_user, org):
    api, course, lesson, qs = setup
    submit(api, lesson, [ans(qs["mcq"], "4")])
    other = make_user("o@x.com", Role.student, org_id=org.org_id)
    api2 = client_as(other)
    api2.post(f"/api/student/courses/{course.course_id}/enroll")
    assert api2.get(f"/api/student/courses/{course.course_id}/submissions").json() == []
    assert submit(api2, lesson, [ans(qs["mcq"], "3")]).status_code == 201  # own, separate submission
    assert db.query(Submission).count() == 2


def test_teachers_cannot_submit(client_as, teacher, setup):
    _, _, lesson, qs = setup
    assert submit(client_as(teacher), lesson, [ans(qs["mcq"], "4")]).status_code == 403
