import uuid

import pytest

from app.courses.snapshot import save_snapshot
from app.models import Course, CourseVersion, Enrolment, Lesson, Organisation, Question, SchoolClass
from app.models.enums import CourseStatus, OrgType, Region, Role


@pytest.fixture()
def org(db):
    o = Organisation(name="School", type=OrgType.school, region=Region.eu)
    db.add(o)
    db.commit()
    return o


@pytest.fixture()
def teacher(make_user, org):
    return make_user("t@x.com", Role.teacher, org_id=org.org_id, name="Mr T")


@pytest.fixture()
def student(make_user, org):
    return make_user("s@x.com", Role.student, org_id=org.org_id)


def make_course(db, teacher, published=True):
    course = Course(teacher_id=teacher.user_id, org_id=teacher.org_id, title="Bio", subject="Science")
    db.add(course)
    db.flush()
    lesson = Lesson(course_id=course.course_id, week_no=1, title="Cells", content="Cells are small", approved=True)
    lesson.questions = [
        Question(position=0, type="mcq", question_text="2+2?", options=["3", "4"], correct_answer="4"),
        Question(
            position=1, type="code", question_text="Add", correct_answer="SECRET", language="python",
            test_cases=[{"input": "1 2", "expected_output": "3", "hidden": False},
                        {"input": "5 5", "expected_output": "10", "hidden": True}],
        ),
    ]
    db.add(lesson)
    db.flush()
    if published:
        course.status = CourseStatus.published
        course.version += 1
        save_snapshot(db, course)
    db.commit()
    return course


def test_list_enroll_and_read(client_as, db, teacher, student):
    course = make_course(db, teacher)
    api = client_as(student)
    assert api.get("/api/student/courses").json() == []
    assert [c["course_id"] for c in api.get("/api/student/courses/available").json()] == [str(course.course_id)]

    res = api.post(f"/api/student/courses/{course.course_id}/enroll")
    assert res.status_code == 201 and res.json()["teacher_name"] == "Mr T"
    assert api.post(f"/api/student/courses/{course.course_id}/enroll").status_code == 409
    assert api.get("/api/student/courses/available").json() == []
    assert len(api.get("/api/student/courses").json()) == 1

    view = api.get(f"/api/student/courses/{course.course_id}").json()
    assert view["lessons"][0]["title"] == "Cells"


def test_students_never_see_answers_or_hidden_tests(client_as, db, teacher, student):
    course = make_course(db, teacher)
    api = client_as(student)
    api.post(f"/api/student/courses/{course.course_id}/enroll")
    text = api.get(f"/api/student/courses/{course.course_id}").text
    assert "SECRET" not in text and "correct_answer" not in text and "10" not in text.replace("1 2", "")
    questions = api.get(f"/api/student/courses/{course.course_id}").json()["lessons"][0]["questions"]
    assert questions[1]["sample_tests"] == [{"input": "1 2", "expected_output": "3"}]


def test_reads_the_snapshot_not_later_draft_edits(client_as, db, teacher, student):
    course = make_course(db, teacher)
    api = client_as(student)
    api.post(f"/api/student/courses/{course.course_id}/enroll")
    lesson = db.query(Lesson).filter_by(course_id=course.course_id).one()
    lesson.title = "Edited draft"
    db.commit()
    assert api.get(f"/api/student/courses/{course.course_id}").json()["lessons"][0]["title"] == "Cells"


def test_latest_version_is_served(client_as, db, teacher, student):
    course = make_course(db, teacher)
    api = client_as(student)
    api.post(f"/api/student/courses/{course.course_id}/enroll")
    course.version += 1
    save_snapshot(db, course)
    db.commit()
    assert api.get(f"/api/student/courses/{course.course_id}").json()["version"] == course.version


def test_drafts_and_unpublished_are_hidden(client_as, db, teacher, student):
    draft = make_course(db, teacher, published=False)
    api = client_as(student)
    assert api.get("/api/student/courses/available").json() == []
    assert api.post(f"/api/student/courses/{draft.course_id}/enroll").status_code == 404
    assert api.get(f"/api/student/courses/{draft.course_id}").status_code == 404

    course = make_course(db, teacher)
    api.post(f"/api/student/courses/{course.course_id}/enroll")
    course.status = CourseStatus.draft  # teacher unpublishes
    db.commit()
    assert api.get("/api/student/courses").json() == []
    assert api.get(f"/api/student/courses/{course.course_id}").status_code == 404


def test_other_school_cannot_enroll_or_read(client_as, db, make_user, teacher):
    course = make_course(db, teacher)
    other = Organisation(name="Other", type=OrgType.school, region=Region.eu)
    db.add(other)
    db.commit()
    outsider = make_user("o@x.com", Role.student, org_id=other.org_id)
    api = client_as(outsider)
    assert api.get("/api/student/courses/available").json() == []
    assert api.post(f"/api/student/courses/{course.course_id}/enroll").status_code == 404
    assert api.get(f"/api/student/courses/{course.course_id}").status_code == 404


def test_class_membership_also_gives_access(client_as, db, teacher, student):
    course = make_course(db, teacher)
    cls = SchoolClass(teacher_id=teacher.user_id, org_id=teacher.org_id, name="9A", course_id=course.course_id)
    db.add(cls)
    db.flush()
    db.add(Enrolment(class_id=cls.class_id, student_id=student.user_id))
    db.commit()
    api = client_as(student)
    assert len(api.get("/api/student/courses").json()) == 1
    assert api.get(f"/api/student/courses/{course.course_id}").status_code == 200
    assert api.post(f"/api/student/courses/{course.course_id}/enroll").status_code == 409


def test_only_students(client_as, teacher):
    assert client_as(teacher).get("/api/student/courses").status_code == 403
    assert client_as(None).get("/api/student/courses").status_code in (401, 403)


def test_unknown_course(client_as, student):
    assert client_as(student).get(f"/api/student/courses/{uuid.uuid4()}").status_code == 404
