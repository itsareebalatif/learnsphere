import uuid

import pytest

from app.courses import service
from app.models import Course, CourseFile, CourseVersion, Lesson, Question, Rubric
from app.models.enums import FileStatus, Role


@pytest.fixture()
def teacher(make_user):
    return make_user("t@x.com", Role.teacher)


@pytest.fixture()
def api(client_as, teacher):
    return client_as(teacher)


@pytest.fixture()
def course(db, teacher):
    c = Course(teacher_id=teacher.user_id, title="Bio")
    db.add(c)
    db.commit()
    return c


def add_file(db, course, status=FileStatus.ready):
    f = CourseFile(course_id=course.course_id, file_name="a.pdf", file_type="pdf", file_url="p", status=status)
    db.add(f)
    db.commit()
    return f


def add_lesson(db, course, week=1, approved=False, with_questions=True):
    lesson = Lesson(course_id=course.course_id, week_no=week, title=f"Week {week}", content="body", approved=approved)
    if with_questions:
        lesson.questions = [
            Question(position=0, type="mcq", question_text="2+2?", options=["3", "4"], correct_answer="4"),
            Question(position=1, type="essay", question_text="Discuss", correct_answer=""),
        ]
    db.add(lesson)
    db.commit()
    return lesson


def url(course, *parts):
    return "/".join(["/api/courses", str(course.course_id), *map(str, parts)])


# ------------------------------------------------------------------ build: step 1 (plan)

def test_plan_requires_processed_files(api, db, course):
    assert api.post(url(course, "plan")).status_code == 400  # no files
    add_file(db, course, FileStatus.processing)
    assert api.post(url(course, "plan")).status_code == 400  # still processing
    db.query(CourseFile).delete()
    add_file(db, course, FileStatus.failed)
    assert api.post(url(course, "plan")).status_code == 400  # nothing usable


def test_plan_starts_once_and_queues_a_job(api, db, course, queued):
    add_file(db, course)
    res = api.post(url(course, "plan"))
    assert res.status_code == 202 and res.json()["build_status"] == "building"
    assert queued == [("plan", course.course_id)]
    assert api.post(url(course, "plan")).status_code == 409  # already running
    assert len(queued) == 1


def test_teacher_edits_then_approves_the_plan(api, db, course):
    assert api.get(url(course, "plan")).json() == {"weeks": [], "approved": False}
    body = {"weeks": [{"title": "  Cells ", "summary": "basics"}, {"title": "Plants"}]}
    res = api.put(url(course, "plan"), json=body)
    assert res.status_code == 200 and res.json()["approved"] is False
    assert [(w["week_no"], w["title"]) for w in res.json()["weeks"]] == [(1, "Cells"), (2, "Plants")]
    assert api.get(url(course, "plan")).json()["weeks"][1] == {"week_no": 2, "title": "Plants", "summary": ""}

    res = api.put(url(course, "plan"), json={**body, "approved": True})
    assert res.json()["approved"] is True
    assert api.get(url(course)).json()["plan_approved"] is True and api.get(url(course)).json()["plan_weeks"] == 2


def test_plan_validation(api, course):
    assert api.put(url(course, "plan"), json={"weeks": []}).status_code == 422
    assert api.put(url(course, "plan"), json={"weeks": [{"title": "   "}]}).status_code == 422
    assert api.put(url(course, "plan"), json={"weeks": [{"title": f"W{i}"} for i in range(13)]}).status_code == 422


def test_cannot_edit_plan_while_building(api, db, course):
    course.build_status = "building"
    db.commit()
    assert api.put(url(course, "plan"), json={"weeks": [{"title": "A"}]}).status_code == 409


# ------------------------------------------------------------------ build: step 2 (lessons)

def test_lessons_need_an_approved_plan(api, db, course, queued):
    add_file(db, course)
    assert api.post(url(course, "build")).status_code == 400  # no plan at all
    api.put(url(course, "plan"), json={"weeks": [{"title": "A"}]})
    assert api.post(url(course, "build")).status_code == 400  # plan not approved
    assert queued == []


def test_lessons_start_once_and_queue_a_job(api, db, course, queued):
    add_file(db, course)
    api.put(url(course, "plan"), json={"weeks": [{"title": "A"}], "approved": True})
    res = api.post(url(course, "build"))
    assert res.status_code == 202 and res.json()["build_status"] == "building"
    assert queued == [("lessons", course.course_id)]
    assert api.post(url(course, "build")).status_code == 409  # already running


def test_stale_build_can_be_restarted(api, db, course, queued):
    from datetime import datetime, timedelta, timezone

    add_file(db, course)
    course.build_status = "building"
    course.build_started_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    assert api.post(url(course, "plan")).status_code == 202


def test_cannot_rebuild_published_course(api, db, course):
    add_file(db, course)
    add_lesson(db, course, approved=True)
    assert api.post(url(course, "publish")).status_code == 200
    assert api.post(url(course, "plan")).status_code == 409
    assert api.post(url(course, "build")).status_code == 409


# ------------------------------------------------------------------ review

def test_list_and_edit_lessons(api, db, course):
    lesson = add_lesson(db, course)
    listed = api.get(url(course, "lessons")).json()
    assert [(l["title"], l["approved"], len(l["questions"])) for l in listed] == [("Week 1", False, 2)]

    res = api.patch(url(course, "lessons", lesson.lesson_id), json={"title": "  Cells  ", "approved": True})
    assert res.status_code == 200 and res.json()["title"] == "Cells" and res.json()["approved"] is True
    assert api.patch(url(course, "lessons", lesson.lesson_id), json={"title": "   "}).status_code == 422
    assert api.patch(url(course, "lessons", lesson.lesson_id), json={"content": "x" * 30_001}).status_code == 422


def test_cannot_edit_while_building(api, db, course):
    lesson = add_lesson(db, course)
    course.build_status = "building"
    db.commit()
    assert api.patch(url(course, "lessons", lesson.lesson_id), json={"approved": True}).status_code == 409
    assert api.delete(url(course, "lessons", lesson.lesson_id)).status_code == 409


def test_delete_lesson_and_question(api, db, course):
    lesson = add_lesson(db, course)
    q = lesson.questions[0]
    assert api.delete(url(course, "lessons", lesson.lesson_id, "questions", q.question_id)).status_code == 204
    db.expire_all()  # tests share one session with the API; real requests each get their own
    assert len(api.get(url(course, "lessons")).json()[0]["questions"]) == 1
    assert api.delete(url(course, "lessons", lesson.lesson_id)).status_code == 204
    assert api.get(url(course, "lessons")).json() == []


def test_mcq_edits_must_stay_answerable(api, db, course):
    lesson = add_lesson(db, course)
    mcq, essay = lesson.questions
    path = url(course, "lessons", lesson.lesson_id, "questions", mcq.question_id)
    assert api.patch(path, json={"correct_answer": "nope"}).status_code == 400
    assert api.patch(path, json={"options": ["only one"]}).status_code == 400
    ok = api.patch(path, json={"options": ["3", "4", "5"], "correct_answer": "5", "question_text": " 2+3? "})
    assert ok.status_code == 200 and ok.json()["correct_answer"] == "5" and ok.json()["question_text"] == "2+3?"
    essay_path = url(course, "lessons", lesson.lesson_id, "questions", essay.question_id)
    assert api.patch(essay_path, json={"options": ["a", "b"]}).status_code == 400
    assert api.patch(path, json={"difficulty": 5}).status_code == 422


def test_regenerate_uses_ai_and_maps_failures(api, db, course, monkeypatch):
    lesson = add_lesson(db, course, approved=True)

    def fake(session, course_, lesson_):
        lesson_.approved = False
        session.commit()
        return lesson_

    monkeypatch.setattr(service, "regenerate_lesson", fake)
    res = api.post(url(course, "lessons", lesson.lesson_id, "regenerate"))
    assert res.status_code == 200 and res.json()["approved"] is False

    from app.ai.gateway import AIUnavailableError

    monkeypatch.setattr(service, "regenerate_lesson", lambda *a: (_ for _ in ()).throw(AIUnavailableError("sk-secret")))
    res = api.post(url(course, "lessons", lesson.lesson_id, "regenerate"))
    assert res.status_code == 503 and "secret" not in res.text


# ------------------------------------------------------------------ rubrics and code questions

def add_code_question(db, lesson):
    q = Question(position=5, type="code", question_text="Add", correct_answer="", language="python",
                 test_cases=[{"input": "1 2", "expected_output": "3", "hidden": False}])
    lesson.questions.append(q)
    db.commit()
    return q


def test_questions_expose_code_fields_and_rubric(api, db, course):
    lesson = add_lesson(db, course)
    code = add_code_question(db, lesson)
    out = api.get(url(course, "lessons")).json()[0]["questions"][-1]
    assert (out["type"], out["language"], out["rubric"]) == ("code", "python", None)
    assert out["test_cases"] == [{"input": "1 2", "expected_output": "3", "hidden": False}]

    path = url(course, "lessons", lesson.lesson_id, "questions", code.question_id)
    tests = [{"input": "2 2", "expected_output": "4", "hidden": True}]
    res = api.patch(path, json={"language": " Java ", "test_cases": tests,
                                "rubric": [{"name": "Correct", "max_points": 7}, {"name": "Style", "max_points": 3}]})
    assert res.status_code == 200
    body = res.json()
    assert body["language"] == "java" and body["test_cases"] == tests
    assert body["rubric"]["max_score"] == 10 and len(body["rubric"]["criteria"]) == 2

    res = api.patch(path, json={"rubric": [{"name": "Only", "max_points": 5}]})  # edits the same rubric
    assert res.json()["rubric"]["max_score"] == 5 and db.query(Rubric).count() == 1
    assert api.delete(path).status_code == 204 and db.query(Rubric).count() == 0  # rubric goes with its question


def test_code_and_rubric_fields_only_on_matching_types(api, db, course):
    lesson = add_lesson(db, course)
    mcq, essay = lesson.questions
    base = lambda q: url(course, "lessons", lesson.lesson_id, "questions", q.question_id)
    assert api.patch(base(mcq), json={"language": "python"}).status_code == 400
    assert api.patch(base(essay), json={"test_cases": [{"expected_output": "x"}]}).status_code == 400
    assert api.patch(base(mcq), json={"rubric": [{"name": "A", "max_points": 1}]}).status_code == 400
    assert api.patch(base(essay), json={"rubric": [{"name": "A", "max_points": 1}]}).status_code == 200
    assert api.patch(base(essay), json={"rubric": []}).status_code == 422
    assert api.patch(base(essay), json={"rubric": [{"name": "A", "max_points": 0}]}).status_code == 422


# ------------------------------------------------------------------ publish

def test_publish_needs_an_approved_lesson_and_bumps_version(api, db, course):
    add_lesson(db, course)
    assert api.post(url(course, "publish")).status_code == 400
    db.query(Lesson).update({"approved": True})
    db.commit()
    res = api.post(url(course, "publish"))
    assert res.status_code == 200 and res.json()["status"] == "published" and res.json()["version"] == 2
    assert res.json()["lesson_count"] == 1 and res.json()["approved_count"] == 1
    assert api.post(url(course, "publish")).status_code == 409
    assert api.post(url(course, "unpublish")).json()["status"] == "draft"
    assert api.post(url(course, "unpublish")).status_code == 409


def test_publish_stores_one_frozen_snapshot_per_version(api, db, course):
    approved = add_lesson(db, course, week=1, approved=True)
    add_lesson(db, course, week=2, approved=False)
    essay = approved.questions[1]
    api.patch(url(course, "lessons", approved.lesson_id, "questions", essay.question_id),
              json={"rubric": [{"name": "Depth", "max_points": 4}]})
    assert api.post(url(course, "publish")).status_code == 200

    v2 = db.query(CourseVersion).one()
    assert v2.version == 2 and v2.snapshot["title"] == "Bio"
    assert [l["title"] for l in v2.snapshot["lessons"]] == ["Week 1"]  # approved lessons only
    assert v2.snapshot["lessons"][0]["questions"][1]["rubric"]["max_score"] == 4

    # later edits must not change the frozen copy
    api.post(url(course, "unpublish"))
    api.patch(url(course, "lessons", approved.lesson_id), json={"title": "Changed"})
    db.expire_all()
    assert db.get(CourseVersion, v2.version_id).snapshot["lessons"][0]["title"] == "Week 1"

    # publishing again adds version 3 and keeps version 2
    assert api.post(url(course, "publish")).json()["version"] == 3
    versions = db.query(CourseVersion).order_by(CourseVersion.version).all()
    assert [v.version for v in versions] == [2, 3]
    assert versions[1].snapshot["lessons"][0]["title"] == "Changed" and versions[0].snapshot["lessons"][0]["title"] == "Week 1"


def test_failed_publish_stores_no_snapshot(api, db, course):
    add_lesson(db, course)  # nothing approved
    assert api.post(url(course, "publish")).status_code == 400
    assert db.query(CourseVersion).count() == 0


def test_cannot_publish_while_building(api, db, course):
    add_lesson(db, course, approved=True)
    course.build_status = "building"
    db.commit()
    assert api.post(url(course, "publish")).status_code == 409


# ------------------------------------------------------------------ files

def test_upload_queues_ingestion(api, course, fake_storage, queued):
    res = api.post(url(course, "files"), files={"file": ("n.pdf", b"%PDF-1.4 x", "application/pdf")})
    assert res.status_code == 200
    assert queued == [("ingest", uuid.UUID(res.json()["file_id"]))]


def test_reprocess_only_for_failed_files(api, db, course, queued):
    ready, failed = add_file(db, course), add_file(db, course, FileStatus.failed)
    failed.error_message = "boom"
    db.commit()
    assert api.post(url(course, "files", ready.file_id, "reprocess")).status_code == 409
    res = api.post(url(course, "files", failed.file_id, "reprocess"))
    assert res.status_code == 200 and res.json()["status"] == "uploaded" and res.json()["error_message"] is None
    assert queued == [("ingest", failed.file_id)]


# ------------------------------------------------------------------ security

def test_other_teachers_and_students_are_locked_out(client_as, make_user, db, course):
    lesson = add_lesson(db, course)
    q = lesson.questions[0]
    add_file(db, course, FileStatus.failed)
    file_id = db.query(CourseFile).one().file_id
    calls = [
        ("get", url(course, "lessons"), None),
        ("post", url(course, "plan"), None),
        ("get", url(course, "plan"), None),
        ("put", url(course, "plan"), {"weeks": [{"title": "A"}]}),
        ("post", url(course, "build"), None),
        ("post", url(course, "publish"), None),
        ("post", url(course, "unpublish"), None),
        ("patch", url(course, "lessons", lesson.lesson_id), {"approved": True}),
        ("delete", url(course, "lessons", lesson.lesson_id), None),
        ("post", url(course, "lessons", lesson.lesson_id, "regenerate"), None),
        ("patch", url(course, "lessons", lesson.lesson_id, "questions", q.question_id), {"points": 1}),
        ("delete", url(course, "lessons", lesson.lesson_id, "questions", q.question_id), None),
        ("post", url(course, "files", file_id, "reprocess"), None),
    ]
    other = client_as(make_user("o@x.com", Role.teacher))
    for method, path, body in calls:
        assert getattr(other, method)(path, **({"json": body} if body else {})).status_code == 404, (method, path)

    student = client_as(make_user("s@x.com", Role.student))
    for method, path, body in calls:
        assert getattr(student, method)(path, **({"json": body} if body else {})).status_code == 403, (method, path)

    assert db.get(Lesson, lesson.lesson_id) is not None and db.get(Question, q.question_id) is not None


def test_ids_from_another_course_are_rejected(api, db, teacher, course):
    other_course = Course(teacher_id=teacher.user_id, title="Other")
    db.add(other_course)
    db.commit()
    foreign = add_lesson(db, other_course)
    assert api.patch(url(course, "lessons", foreign.lesson_id), json={"approved": True}).status_code == 404
    mine = add_lesson(db, course)
    foreign_q = foreign.questions[0]
    assert api.delete(url(course, "lessons", mine.lesson_id, "questions", foreign_q.question_id)).status_code == 404


# ------------------------------------------------------------------ link course to class

def test_link_published_course_to_class(api, db, course):
    cls = api.post("/api/classes", json={"name": "Class A"}).json()
    link = f"/api/classes/{cls['class_id']}/course"
    assert api.put(link, json={"course_id": str(course.course_id)}).status_code == 400  # draft
    add_lesson(db, course, approved=True)
    api.post(url(course, "publish"))
    res = api.put(link, json={"course_id": str(course.course_id)})
    assert res.status_code == 200 and res.json()["course_title"] == "Bio"
    assert api.get("/api/classes").json()[0]["course_id"] == str(course.course_id)
    assert api.put(link, json={"course_id": None}).json()["course_id"] is None


def test_link_rejects_other_teachers_course(client_as, make_user, db, course):
    add_lesson(db, course, approved=True)
    course.status = "published"
    db.commit()
    other = client_as(make_user("o@x.com", Role.teacher))
    cls = other.post("/api/classes", json={"name": "Mine"}).json()
    res = other.put(f"/api/classes/{cls['class_id']}/course", json={"course_id": str(course.course_id)})
    assert res.status_code == 404
