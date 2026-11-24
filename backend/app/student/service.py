"""What a student may see: published courses only, read from the frozen snapshot, never the drafts."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.models import Course, CourseEnrolment, CourseVersion, Enrolment, SchoolClass, User
from app.models.enums import CourseStatus
from app.student.schemas import StudentCourseOut, StudentCourseView, StudentLesson, StudentQuestion, StudentTest


def _out(course: Course, teacher_name: str, enrolled: bool) -> StudentCourseOut:
    return StudentCourseOut(
        course_id=course.course_id, title=course.title, subject=course.subject,
        teacher_name=teacher_name, enrolled=enrolled,
    )


def _enrolled_ids(session: Session, student: User) -> set[uuid.UUID]:
    """Courses reachable directly or through a class the student is in."""
    direct = session.scalars(select(CourseEnrolment.course_id).where(CourseEnrolment.student_id == student.user_id))
    via_class = session.scalars(
        select(SchoolClass.course_id)
        .join(Enrolment, Enrolment.class_id == SchoolClass.class_id)
        .where(Enrolment.student_id == student.user_id, SchoolClass.course_id.is_not(None))
    )
    return set(direct) | set(via_class)


def _published(session: Session, ids=None, org_id=None) -> list[tuple[Course, str]]:
    query = (
        select(Course, User.full_name)
        .join(User, User.user_id == Course.teacher_id)
        .where(Course.status == CourseStatus.published)
        .order_by(Course.title)
    )
    if ids is not None:
        query = query.where(Course.course_id.in_(ids))
    if org_id is not None:
        query = query.where(Course.org_id == org_id)
    return [(c, name) for c, name in session.execute(query)]


def list_my_courses(session: Session, student: User) -> list[StudentCourseOut]:
    ids = _enrolled_ids(session, student)
    if not ids:
        return []
    return [_out(c, name, True) for c, name in _published(session, ids=ids)]


def list_available(session: Session, student: User) -> list[StudentCourseOut]:
    if student.org_id is None:  # no school, nothing is open to them
        return []
    mine = _enrolled_ids(session, student)
    return [_out(c, name, False) for c, name in _published(session, org_id=student.org_id) if c.course_id not in mine]


def enroll(session: Session, student: User, course_id: uuid.UUID) -> StudentCourseOut:
    course = session.get(Course, course_id)
    # Same answer for "missing", "draft" and "another school": never reveal what exists.
    if (
        course is None or course.status != CourseStatus.published
        or student.org_id is None or course.org_id != student.org_id
    ):
        raise NotFoundError("Course not found")
    if course_id in _enrolled_ids(session, student):
        raise ConflictError("You are already enrolled in this course")
    session.add(CourseEnrolment(course_id=course_id, student_id=student.user_id))
    session.commit()
    return _out(course, session.get(User, course.teacher_id).full_name, True)


def _clean_question(q: dict) -> StudentQuestion:
    tests = [StudentTest(input=t.get("input", ""), expected_output=t["expected_output"])
             for t in (q.get("test_cases") or []) if not t.get("hidden")]
    return StudentQuestion(
        question_id=q["question_id"], type=q["type"], question_text=q["question_text"],
        options=q.get("options"), points=q["points"], language=q.get("language"), sample_tests=tests,
    )


def get_course_view(session: Session, student: User, course_id: uuid.UUID) -> StudentCourseView:
    course = session.get(Course, course_id)
    if course is None or course.status != CourseStatus.published or course_id not in _enrolled_ids(session, student):
        raise NotFoundError("Course not found")
    latest = session.scalar(
        select(CourseVersion).where(CourseVersion.course_id == course_id).order_by(CourseVersion.version.desc()).limit(1)
    )
    if latest is None:
        raise NotFoundError("Course not found")
    snap = latest.snapshot
    teacher = session.get(User, course.teacher_id)
    return StudentCourseView(
        course_id=course_id, title=snap["title"], subject=snap.get("subject"),
        teacher_name=teacher.full_name if teacher else "", version=latest.version,
        lessons=[
            StudentLesson(
                lesson_id=lesson["lesson_id"], week_no=lesson["week_no"], title=lesson["title"],
                content=lesson["content"], questions=[_clean_question(q) for q in lesson["questions"]],
            )
            for lesson in snap["lessons"]
        ],
    )
