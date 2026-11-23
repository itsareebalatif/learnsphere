import json
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import sessionmaker

from app.ai.builder import generate_lessons, generate_plan, lessons as lessons_mod, llm, plan as plan_mod, regenerate_lesson
from app.ai.gateway import AIUnavailableError
from app.ai.retrieval import context
from app.models import ContentChunk, Course, CourseFile, Lesson, Question, Rubric
from app.models.enums import FileStatus, Role

PLAN = {"weeks": [{"title": "Cells", "summary": "cell basics"}, {"title": "Plants", "summary": "photosynthesis"}]}
SAVED_PLAN = [
    {"week_no": 1, "title": "Cells", "summary": "cell basics"},
    {"week_no": 2, "title": "Plants", "summary": "photosynthesis"},
]


def lesson_json(title="L", questions=None):
    return json.dumps({"title": title, "content": "# Lesson\nbody", "questions": questions if questions is not None else [
        {"type": "mcq", "question_text": "2+2?", "options": ["3", "4"], "correct_answer": "4", "difficulty": 0.2},
        {"type": "short_answer", "question_text": "Define cell", "correct_answer": "unit of life", "difficulty": 0.5},
    ]})


@pytest.fixture()
def env(db, make_user, monkeypatch):
    teacher = make_user("t@x.com", Role.teacher)
    course = Course(teacher_id=teacher.user_id, title="Bio")
    db.add(course)
    db.flush()
    file = CourseFile(course_id=course.course_id, file_name="a.pdf", file_type="pdf", file_url="x", status=FileStatus.ready)
    db.add(file)
    db.flush()
    chunks = [ContentChunk(file_id=file.file_id, position=i, chunk_text=f"text {i}", source_ref=f"page {i}") for i in range(3)]
    db.add_all(chunks)
    db.commit()
    maker = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    monkeypatch.setattr(plan_mod, "SessionLocal", maker)
    monkeypatch.setattr(lessons_mod, "SessionLocal", maker)
    monkeypatch.setattr(context, "embed", lambda texts: [[0.0] * 384])
    monkeypatch.setattr(context, "search_chunks", lambda session, course_id, vec, k: chunks)
    return SimpleNamespace(course=course, chunks=chunks)


def script_ai(monkeypatch, replies):
    """Make the AI return the given replies in order (an Exception instance is raised instead)."""
    it = iter(replies)
    seen = []

    def fake_chat(messages, **kwargs):
        seen.append(messages)
        reply = next(it)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(llm, "chat", fake_chat)
    return seen


def reload(db, env):
    db.expire_all()
    return db.get(Course, env.course.course_id)


def approve_plan(db, env, plan=SAVED_PLAN):
    course = reload(db, env)
    course.plan, course.plan_approved = plan, True
    db.commit()


def test_parse_json_handles_fences_and_chatter():
    assert llm.parse_json('Sure!\n```json\n{"a": 1}\n```\nDone') == {"a": 1}
    with pytest.raises(ValueError):
        llm.parse_json("no json here")


# ------------------------------------------------------------------ step 1: plan

def test_plan_is_saved_unapproved_and_writes_no_lessons(db, env, monkeypatch):
    seen = script_ai(monkeypatch, [json.dumps(PLAN)])
    generate_plan(env.course.course_id)
    course = reload(db, env)
    assert (course.build_status, course.build_error, course.plan_approved) == ("ready", None, False)
    assert course.plan == SAVED_PLAN
    assert course.lessons == [] and len(seen) == 1  # exactly one AI call, no lessons yet
    assert "4 to 6 weeks" in seen[0][0]["content"]


def test_plan_is_capped_at_six_weeks(db, env, monkeypatch):
    many = {"weeks": [{"title": f"W{i}", "summary": ""} for i in range(10)]}
    script_ai(monkeypatch, [json.dumps(many)])
    generate_plan(env.course.course_id)
    assert [w["week_no"] for w in reload(db, env).plan] == [1, 2, 3, 4, 5, 6]


def test_new_plan_resets_approval(db, env, monkeypatch):
    approve_plan(db, env)
    script_ai(monkeypatch, [json.dumps(PLAN)])
    generate_plan(env.course.course_id)
    assert reload(db, env).plan_approved is False


def test_plan_invalid_json_is_retried_once_then_fails_cleanly(db, env, monkeypatch):
    script_ai(monkeypatch, ["not json", "still not json"])
    generate_plan(env.course.course_id)
    course = reload(db, env)
    assert course.build_status == "failed" and "unusable" in course.build_error


def test_plan_unexpected_error_hides_internals(db, env, monkeypatch):
    script_ai(monkeypatch, [RuntimeError("api key sk-secret leaked")])
    generate_plan(env.course.course_id)
    course = reload(db, env)
    assert course.build_status == "failed" and "secret" not in course.build_error


def test_plan_without_material_fails_with_message(db, env, monkeypatch):
    for c in env.chunks:
        db.delete(c)
    db.commit()
    generate_plan(env.course.course_id)
    assert "No processed material" in reload(db, env).build_error


# ------------------------------------------------------------------ step 2: lessons

def test_lessons_need_an_approved_plan(db, env, monkeypatch):
    seen = script_ai(monkeypatch, [])
    generate_lessons(env.course.course_id)
    assert "Approve the course plan" in reload(db, env).build_error and seen == []


def test_lessons_are_generated_one_week_at_a_time(db, env, monkeypatch):
    approve_plan(db, env)
    seen = script_ai(monkeypatch, [lesson_json("Cells"), "```json\n" + lesson_json("Plants") + "\n```"])
    generate_lessons(env.course.course_id)
    course = reload(db, env)
    assert (course.build_status, course.build_error) == ("ready", None)
    assert [(l.week_no, l.title, l.approved) for l in course.lessons] == [(1, "Cells", False), (2, "Plants", False)]
    assert [q.type for q in course.lessons[0].questions] == ["mcq", "short_answer"]
    assert len(seen) == 2  # one AI call per week
    assert "WEEK 1: Cells" in seen[0][1]["content"] and "WEEK 2: Plants" in seen[1][1]["content"]


def test_lessons_replace_old_ones_only_on_success(db, env, monkeypatch):
    approve_plan(db, env)
    script_ai(monkeypatch, [lesson_json("Cells"), lesson_json("Plants")])
    generate_lessons(env.course.course_id)

    # second run fails half-way: the old lessons must survive
    script_ai(monkeypatch, [lesson_json("New1"), AIUnavailableError("down")])
    generate_lessons(env.course.course_id)
    course = reload(db, env)
    assert course.build_status == "failed"
    assert [l.title for l in course.lessons] == ["Cells", "Plants"]

    # a later successful run swaps them (and the unique week constraint is not violated)
    script_ai(monkeypatch, [lesson_json("New1"), lesson_json("New2")])
    generate_lessons(env.course.course_id)
    assert [l.title for l in reload(db, env).lessons] == ["New1", "New2"]


def test_lesson_invalid_json_then_valid_succeeds(db, env, monkeypatch):
    approve_plan(db, env)
    script_ai(monkeypatch, ["oops", lesson_json("A"), lesson_json("B")])
    generate_lessons(env.course.course_id)
    assert reload(db, env).build_status == "ready"


def test_bad_questions_are_dropped_not_fatal(db, env, monkeypatch):
    approve_plan(db, env, SAVED_PLAN[:1])
    bad = [
        {"type": "mcq", "question_text": "no options", "correct_answer": "x"},
        {"type": "mcq", "question_text": "answer not in options", "options": ["a", "b"], "correct_answer": "c"},
        {"type": "weird", "question_text": "bad type"},
        {"type": "code", "question_text": "code without tests", "language": "python"},
        {"type": "essay", "question_text": "Discuss", "correct_answer": "", "difficulty": 7},
    ]
    script_ai(monkeypatch, [lesson_json("Cells", bad)])
    generate_lessons(env.course.course_id)
    questions = reload(db, env).lessons[0].questions
    assert [q.type for q in questions] == ["essay"] and questions[0].difficulty == 1.0


# ------------------------------------------------------------------ rubrics and code questions

PROJECT_QUESTIONS = [
    {"type": "essay", "question_text": "Write about cells", "rubric": {"criteria": [
        {"name": "Accuracy", "description": "facts", "max_points": 6}, {"name": "Clarity", "max_points": 4}]}},
    {"type": "code", "question_text": "Add two numbers", "language": "Python", "correct_answer": "print(1)",
     "test_cases": [{"input": "1 2", "expected_output": "3"}, {"input": "5 5", "expected_output": "10", "hidden": True}],
     "rubric": {"criteria": [{"name": "Correct", "max_points": 10}]}},
    {"type": "short_answer", "question_text": "Define cell", "language": "python",
     "rubric": {"criteria": [{"name": "x", "max_points": 1}]}},
]


def test_essay_and_code_questions_get_rubrics_and_tests(db, env, monkeypatch):
    approve_plan(db, env, SAVED_PLAN[:1])
    script_ai(monkeypatch, [lesson_json("Cells", PROJECT_QUESTIONS)])
    generate_lessons(env.course.course_id)
    essay, code, short = reload(db, env).lessons[0].questions
    assert essay.rubric.max_score == 10 and [c["name"] for c in essay.rubric.criteria] == ["Accuracy", "Clarity"]
    assert essay.rubric.course_id == env.course.course_id and essay.language is None
    assert code.language == "python" and code.test_cases[1] == {"input": "5 5", "expected_output": "10", "hidden": True}
    assert code.rubric.max_score == 10
    assert short.rubric is None and short.language is None and short.test_cases is None  # not essay/code: stripped


def test_rebuild_and_regenerate_leave_no_orphan_rubrics(db, env, monkeypatch):
    approve_plan(db, env, SAVED_PLAN[:1])
    script_ai(monkeypatch, [lesson_json("Cells", PROJECT_QUESTIONS)])
    generate_lessons(env.course.course_id)
    assert db.query(Rubric).count() == 2

    script_ai(monkeypatch, [lesson_json("Cells", PROJECT_QUESTIONS)])
    generate_lessons(env.course.course_id)
    assert db.query(Rubric).count() == 2  # old ones removed, new ones added

    course = reload(db, env)
    script_ai(monkeypatch, [lesson_json("Cells v2", [{"type": "short_answer", "question_text": "Why?"}])])
    regenerate_lesson(db, course, course.lessons[0])
    lesson_id = course.lessons[0].lesson_id
    assert db.query(Rubric).count() == 0
    assert db.query(Question).filter_by(lesson_id=lesson_id).count() == 1


def test_regenerate_resets_approval_and_replaces_questions(db, env, monkeypatch):
    approve_plan(db, env, SAVED_PLAN[:1])
    script_ai(monkeypatch, [lesson_json("Cells")])
    generate_lessons(env.course.course_id)
    course = reload(db, env)
    lesson = course.lessons[0]
    lesson.approved = True
    db.commit()
    script_ai(monkeypatch, [lesson_json("Cells v2", [{"type": "essay", "question_text": "Why?"}])])
    regenerate_lesson(db, course, lesson)
    db.expire_all()
    fresh = db.get(Lesson, lesson.lesson_id)
    assert (fresh.title, fresh.approved, [q.type for q in fresh.questions]) == ("Cells v2", False, ["essay"])
