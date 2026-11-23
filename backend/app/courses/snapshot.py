"""One frozen JSON copy of a course, written when it is published (FR-8)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.courses.schemas import LessonOut
from app.models import Course, CourseVersion, Lesson


def save_snapshot(session: Session, course: Course) -> CourseVersion:
    """Store what students will see for course.version: the approved lessons, questions and rubrics.

    Added to the session but not committed, so it succeeds or fails together with the publish itself.
    """
    lessons = session.scalars(
        select(Lesson).where(Lesson.course_id == course.course_id, Lesson.approved.is_(True)).order_by(Lesson.week_no)
    )
    row = CourseVersion(
        course_id=course.course_id,
        version=course.version,
        snapshot={
            "title": course.title,
            "subject": course.subject,
            "plan": course.plan,
            "lessons": [LessonOut.model_validate(lesson).model_dump(mode="json") for lesson in lessons],
        },
    )
    session.add(row)
    return row
