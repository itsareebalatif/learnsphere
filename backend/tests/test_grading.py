import pytest

from app.models import Lesson, Question, Rubric
from app.models.enums import Role
from tests.test_student import make_course, org, student, teacher  # noqa: F401


@pytest.fixture()
def graded_setup(client_as, db, teacher, student):
    """Student has submitted a lesson with an mcq (right), a code and a short answer question."""
    course = make_course(db, teacher)
    lesson = db.query(Lesson).filter_by(course_id=course.course_id).one()
    essay = Question(
        position=2, type="essay", question_text="Discuss cells", correct_answer="model essay", points=4,
        rubric=Rubric(course_id=course.course_id, title="r", max_score=4,
                      criteria=[{"name": "Accuracy", "description": "facts", "max_points": 4}]),
    )
    lesson.questions.append(essay)
    db.commit()
    qs = {q.type: q for q in lesson.questions}
    s = client_as(student)
    s.post(f"/api/student/courses/{course.course_id}/enroll")
    res = s.post(f"/api/student/lessons/{lesson.lesson_id}/submit", json={"answers": [
        {"question_id": str(qs["mcq"].question_id), "answer": "4"},
        {"question_id": str(qs["code"].question_id), "answer": "print(3)"},
        {"question_id": str(qs["essay"].question_id), "answer": "cells are the unit of life"},
    ]})
    assert res.status_code == 201
    return course, lesson, client_as(teacher), client_as, student, teacher


def queue(api, course, status=None):
    url = f"/api/courses/{course.course_id}/grading" + (f"?status={status}" if status else "")
    return api.get(url).json()


def test_queue_lists_only_text_answers_with_teacher_context(graded_setup):
    course, _, api, *_ = graded_setup
    data = queue(api, course)
    assert data["pending_count"] == 2
    kinds = {i["question_type"] for i in data["items"]}
    assert kinds == {"code", "essay"}  # the mcq is auto-graded, so it is not in the queue
    essay = next(i for i in data["items"] if i["question_type"] == "essay")
    assert essay["student_email"] == "s@x.com" and essay["answer_text"] == "cells are the unit of life"
    assert essay["reference_answer"] == "model essay" and essay["rubric"][0]["name"] == "Accuracy"
    assert essay["max_points"] == 4 and essay["week_no"] == 1


def test_grading_updates_answer_and_student_totals(graded_setup, db):
    course, _, api, client_as, student, teacher = graded_setup
    items = {i["question_type"]: i for i in queue(api, course)["items"]}

    res = api.put(f"/api/courses/grading/answers/{items['essay']['answer_id']}", json={"points": 3, "feedback": " Good "})
    assert res.status_code == 200 and res.json()["status"] == "graded" and res.json()["feedback"] == "Good"
    assert queue(api, course)["pending_count"] == 1

    s = client_as(student).get(f"/api/student/courses/{course.course_id}/submissions").json()[0]
    assert s["status"] == "pending" and s["score"] == 4  # 1 (mcq) + 3

    api = client_as(teacher)  # client_as swaps the logged-in user for every client, so re-select
    api.put(f"/api/courses/grading/answers/{items['code']['answer_id']}", json={"points": 0.5})
    s = client_as(student).get(f"/api/student/courses/{course.course_id}/submissions").json()[0]
    assert s["status"] == "graded" and s["score"] == 4.5 and s["max_score"] == 6  # 1 + 1 + 4
    essay = next(a for a in s["answers"] if a["question_type"] == "essay")
    assert essay["points_awarded"] == 3 and essay["feedback"] == "Good"


def test_can_change_a_mark_later_and_filter_by_status(graded_setup):
    course, _, api, *_ = graded_setup
    answer_id = queue(api, course)["items"][0]["answer_id"]
    api.put(f"/api/courses/grading/answers/{answer_id}", json={"points": 0})
    api.put(f"/api/courses/grading/answers/{answer_id}", json={"points": 1})
    assert [i["points_awarded"] for i in queue(api, course, "graded")["items"]] == [1]
    assert len(queue(api, course, "all")["items"]) == 2
    assert queue(api, course)["pending_count"] == 1


def test_points_must_be_within_range(graded_setup):
    course, _, api, *_ = graded_setup
    item = next(i for i in queue(api, course)["items"] if i["question_type"] == "essay")
    url = f"/api/courses/grading/answers/{item['answer_id']}"
    assert api.put(url, json={"points": 4.5}).status_code == 400
    assert api.put(url, json={"points": -1}).status_code == 422
    assert queue(api, course)["pending_count"] == 2


def test_other_teachers_and_students_are_locked_out(graded_setup, make_user, org):
    course, _, api, client_as, student, _ = graded_setup
    answer_id = queue(api, course)["items"][0]["answer_id"]
    rival = make_user("rival@x.com", Role.teacher, org_id=org.org_id)
    other = client_as(rival)
    assert other.get(f"/api/courses/{course.course_id}/grading").status_code == 404
    assert other.put(f"/api/courses/grading/answers/{answer_id}", json={"points": 1}).status_code == 404
    pupil = client_as(student)
    assert pupil.get(f"/api/courses/{course.course_id}/grading").status_code == 403
    assert pupil.put(f"/api/courses/grading/answers/{answer_id}", json={"points": 1}).status_code == 403


def test_mcq_answers_cannot_be_graded_by_hand(graded_setup, db):
    from app.models import SubmissionAnswer

    _, _, api, *_ = graded_setup
    mcq = db.query(SubmissionAnswer).filter_by(question_type="mcq").one()
    assert api.put(f"/api/courses/grading/answers/{mcq.answer_id}", json={"points": 0}).status_code == 404
