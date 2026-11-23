import uuid
from pathlib import PurePosixPath

from datetime import datetime, timedelta, timezone

from fastapi import BackgroundTasks, UploadFile
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.ai import jobs
from app.ai.builder import STALE_BUILD_MINUTES, BuildError, regenerate_lesson
from app.ai.gateway import AIUnavailableError
from app.core import storage
from app.core.config import settings
from app.core.errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    PayloadTooLargeError,
    ServiceUnavailableError,
)
from app.courses.schemas import (
    CourseCreate,
    CourseOut,
    FileOut,
    LessonUpdate,
    PlanOut,
    PlanUpdate,
    QuestionUpdate,
)
from app.courses.snapshot import save_snapshot
from app.models import Course, CourseFile, Lesson, Question, Rubric, User
from app.models.enums import CourseStatus, FileStatus

# extension -> (file_type stored in the database, content type sent to Storage)
ALLOWED_TYPES = {
    "pdf": ("pdf", "application/pdf"),
    "pptx": ("pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    "docx": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
   # ,"mp4": ("video", "video/mp4"),
   # "mov": ("video", "video/quicktime"),
   #     "webm": ("video", "video/webm"),
}


def _to_out(course: Course, file_count: int, lesson_count: int = 0, approved_count: int = 0) -> CourseOut:
    return CourseOut(
        course_id=course.course_id, title=course.title, subject=course.subject,
        status=course.status, version=course.version, file_count=file_count,
        lesson_count=lesson_count, approved_count=approved_count,
        build_status=course.build_status, build_error=course.build_error,
        plan_weeks=len(course.plan or []), plan_approved=course.plan_approved,
        created_at=course.created_at,
    )


def _lesson_counts(session: Session, course_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    """course_id -> (lessons, approved lessons)."""
    if not course_ids:
        return {}
    rows = session.execute(
        select(Lesson.course_id, func.count(), func.count().filter(Lesson.approved.is_(True)))
        .where(Lesson.course_id.in_(course_ids))
        .group_by(Lesson.course_id)
    )
    return {course_id: (total, approved) for course_id, total, approved in rows}


def _out(session: Session, course: Course) -> CourseOut:
    files = _file_counts(session, [course.course_id]).get(course.course_id, 0)
    total, approved = _lesson_counts(session, [course.course_id]).get(course.course_id, (0, 0))
    return _to_out(course, files, total, approved)


def _file_counts(session: Session, course_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not course_ids:
        return {}
    rows = session.execute(
        select(CourseFile.course_id, func.count())
        .where(CourseFile.course_id.in_(course_ids))
        .group_by(CourseFile.course_id)
    )
    return {course_id: count for course_id, count in rows}


def get_owned_course(session: Session, teacher: User, course_id: uuid.UUID) -> Course:
    """404 (not 403) for other teachers' courses, so ids can't be probed."""
    course = session.get(Course, course_id)
    if course is None or course.teacher_id != teacher.user_id:
        raise NotFoundError("Course not found")
    return course


def create_course(session: Session, teacher: User, data: CourseCreate) -> CourseOut:
    course = Course(
        org_id=teacher.org_id, teacher_id=teacher.user_id,
        title=data.title.strip(), subject=(data.subject or "").strip() or None,
    )
    session.add(course)
    session.commit()
    return _to_out(course, 0)


def list_courses(session: Session, teacher: User) -> list[CourseOut]:
    courses = session.scalars(
        select(Course).where(Course.teacher_id == teacher.user_id).order_by(Course.created_at.desc())
    ).all()
    ids = [c.course_id for c in courses]
    files, lessons = _file_counts(session, ids), _lesson_counts(session, ids)
    return [_to_out(c, files.get(c.course_id, 0), *lessons.get(c.course_id, (0, 0))) for c in courses]


def get_course(session: Session, teacher: User, course_id: uuid.UUID) -> CourseOut:
    return _out(session, get_owned_course(session, teacher, course_id))


def list_files(session: Session, teacher: User, course_id: uuid.UUID) -> list[CourseFile]:
    course = get_owned_course(session, teacher, course_id)
    return list(
        session.scalars(
            select(CourseFile).where(CourseFile.course_id == course.course_id).order_by(CourseFile.uploaded_at.desc())
        )
    )


def upload_file(
    session: Session, teacher: User, course_id: uuid.UUID, upload: UploadFile, background: BackgroundTasks
) -> FileOut:
    course = get_owned_course(session, teacher, course_id)

    original_name = PurePosixPath((upload.filename or "").replace("\\", "/")).name
    extension = original_name.rsplit(".", 1)[-1].lower() if "." in original_name else ""
    if extension not in ALLOWED_TYPES:
        allowed = ", ".join(sorted(ALLOWED_TYPES))
        raise BadRequestError(f"Unsupported file type. Allowed: {allowed}")
    file_type, content_type = ALLOWED_TYPES[extension]

    limit = settings.max_upload_mb * 1024 * 1024
    data = upload.file.read(limit + 1)  # read one byte past the limit to detect oversize files
    if len(data) > limit:
        raise PayloadTooLargeError(f"File is larger than {settings.max_upload_mb} MB")
    if not data:
        raise BadRequestError("The file is empty")

    session.commit()  # end the read-only transaction: the storage upload below can take a while

    # Storage key uses ids only, so odd characters in the original name can never break it.
    file_id = uuid.uuid4()
    path = f"{course.course_id}/{file_id}.{extension}"
    try:
        storage.upload(path, data, content_type)
    except Exception as exc:
        raise ServiceUnavailableError("Could not store the file, please try again") from exc

    record = CourseFile(
        file_id=file_id, course_id=course.course_id, file_name=original_name[:255],
        file_type=file_type, file_url=path,
    )
    session.add(record)
    try:
        session.commit()
    except Exception:
        session.rollback()
        _remove_quietly(path)  # don't leave an orphan object behind
        raise
    jobs.enqueue_ingest(background, record.file_id)  # extract + embed in the background
    return FileOut.model_validate(record)


def delete_file(session: Session, teacher: User, course_id: uuid.UUID, file_id: uuid.UUID) -> None:
    course = get_owned_course(session, teacher, course_id)
    record = session.get(CourseFile, file_id)
    if record is None or record.course_id != course.course_id:
        raise NotFoundError("File not found")
    path = record.file_url
    session.delete(record)  # chunks go with it (cascade)
    session.commit()
    if path:
        _remove_quietly(path)


def _remove_quietly(path: str) -> None:
    try:
        storage.remove(path)
    except Exception:
        pass  # the database is the source of truth; a leftover object is harmless


def _get_file(session: Session, course: Course, file_id: uuid.UUID) -> CourseFile:
    record = session.get(CourseFile, file_id)
    if record is None or record.course_id != course.course_id:
        raise NotFoundError("File not found")
    return record


def reprocess_file(
    session: Session, teacher: User, course_id: uuid.UUID, file_id: uuid.UUID, background: BackgroundTasks
) -> FileOut:
    course = get_owned_course(session, teacher, course_id)
    record = _get_file(session, course, file_id)
    if record.status not in (FileStatus.failed, FileStatus.uploaded):
        raise ConflictError("This file is already processed or still processing")
    record.status, record.error_message = FileStatus.uploaded, None
    session.commit()
    jobs.enqueue_ingest(background, record.file_id)
    return FileOut.model_validate(record)


# ---------------------------------------------------------------- AI course builder

def _check_ready_to_build(session: Session, course: Course) -> None:
    if course.status == CourseStatus.published:
        raise ConflictError("Unpublish the course before rebuilding it")
    statuses = set(session.scalars(select(CourseFile.status).where(CourseFile.course_id == course.course_id)))
    if statuses & {FileStatus.uploaded, FileStatus.processing}:
        raise BadRequestError("Wait until all files have finished processing")
    if FileStatus.ready not in statuses:
        raise BadRequestError("Upload at least one file that processes successfully first")


def _claim_build(session: Session, course: Course) -> None:
    """Atomic claim: only one AI job per course at a time, unless the previous one looks crashed."""
    now = datetime.now(timezone.utc)
    claimed = session.execute(
        update(Course)
        .where(
            Course.course_id == course.course_id,
            or_(Course.build_status != "building",
                Course.build_started_at < now - timedelta(minutes=STALE_BUILD_MINUTES)),
        )
        .values(build_status="building", build_error=None, build_started_at=now)
        .execution_options(synchronize_session=False)  # decided in the database only; refreshed below
    )
    session.commit()
    if claimed.rowcount == 0:
        raise ConflictError("A build is already running for this course")
    session.refresh(course)


def start_plan(session: Session, teacher: User, course_id: uuid.UUID, background: BackgroundTasks) -> CourseOut:
    """Builder step 1: ask the AI for an outline. The teacher reviews it before lessons are written."""
    course = get_owned_course(session, teacher, course_id)
    _check_ready_to_build(session, course)
    _claim_build(session, course)
    jobs.enqueue_plan(background, course.course_id)
    return _out(session, course)


def start_build(session: Session, teacher: User, course_id: uuid.UUID, background: BackgroundTasks) -> CourseOut:
    """Builder step 2: write one lesson per week of the approved outline."""
    course = get_owned_course(session, teacher, course_id)
    _check_ready_to_build(session, course)
    if not course.plan or not course.plan_approved:
        raise BadRequestError("Approve the course plan before generating lessons")
    _claim_build(session, course)
    jobs.enqueue_lessons(background, course.course_id)
    return _out(session, course)


def _plan_out(course: Course) -> PlanOut:
    return PlanOut(weeks=course.plan or [], approved=course.plan_approved)


def get_plan(session: Session, teacher: User, course_id: uuid.UUID) -> PlanOut:
    return _plan_out(get_owned_course(session, teacher, course_id))


def save_plan(session: Session, teacher: User, course_id: uuid.UUID, data: PlanUpdate) -> PlanOut:
    """Replace the outline with the teacher's edited version (they can also write one from scratch)."""
    course = get_owned_course(session, teacher, course_id)
    _require_not_building(course)
    course.plan = [
        {"week_no": i, "title": w.title, "summary": w.summary.strip()} for i, w in enumerate(data.weeks, start=1)
    ]
    course.plan_approved = data.approved
    session.commit()
    return _plan_out(course)


def _require_not_building(course: Course) -> None:
    if course.build_status == "building":
        raise ConflictError("The course is being built, please wait")


def list_lessons(session: Session, teacher: User, course_id: uuid.UUID) -> list[Lesson]:
    course = get_owned_course(session, teacher, course_id)
    return list(session.scalars(select(Lesson).where(Lesson.course_id == course.course_id).order_by(Lesson.week_no)))


def _get_lesson(session: Session, course: Course, lesson_id: uuid.UUID) -> Lesson:
    lesson = session.get(Lesson, lesson_id)
    if lesson is None or lesson.course_id != course.course_id:
        raise NotFoundError("Lesson not found")
    return lesson


def update_lesson(
    session: Session, teacher: User, course_id: uuid.UUID, lesson_id: uuid.UUID, data: LessonUpdate
) -> Lesson:
    course = get_owned_course(session, teacher, course_id)
    _require_not_building(course)
    lesson = _get_lesson(session, course, lesson_id)
    if data.title is not None:
        lesson.title = data.title
    if data.content is not None:
        lesson.content = data.content
    if data.approved is not None:
        lesson.approved = data.approved
    session.commit()
    return lesson


def delete_lesson(session: Session, teacher: User, course_id: uuid.UUID, lesson_id: uuid.UUID) -> None:
    course = get_owned_course(session, teacher, course_id)
    _require_not_building(course)
    session.delete(_get_lesson(session, course, lesson_id))
    session.commit()


def regenerate(session: Session, teacher: User, course_id: uuid.UUID, lesson_id: uuid.UUID) -> Lesson:
    course = get_owned_course(session, teacher, course_id)
    _require_not_building(course)
    lesson = _get_lesson(session, course, lesson_id)
    try:
        return regenerate_lesson(session, course, lesson)
    except (BuildError, AIUnavailableError) as exc:
        session.rollback()
        raise ServiceUnavailableError("The AI could not rewrite this lesson, please try again") from exc


def _get_question(session: Session, lesson: Lesson, question_id: uuid.UUID) -> Question:
    question = session.get(Question, question_id)
    if question is None or question.lesson_id != lesson.lesson_id:
        raise NotFoundError("Question not found")
    return question


def update_question(
    session: Session, teacher: User, course_id: uuid.UUID, lesson_id: uuid.UUID,
    question_id: uuid.UUID, data: QuestionUpdate,
) -> Question:
    course = get_owned_course(session, teacher, course_id)
    _require_not_building(course)
    question = _get_question(session, _get_lesson(session, course, lesson_id), question_id)
    if data.question_text is not None:
        question.question_text = data.question_text.strip()
    if data.difficulty is not None:
        question.difficulty = data.difficulty
    if data.points is not None:
        question.points = data.points
    if data.correct_answer is not None:
        question.correct_answer = data.correct_answer.strip()
    if data.options is not None:
        if question.type != "mcq":
            raise BadRequestError("Only multiple-choice questions have options")
        question.options = [o.strip() for o in data.options if o.strip()]
    if data.language is not None or data.test_cases is not None:
        if question.type != "code":
            raise BadRequestError("Only code questions have a language and test cases")
        if data.language is not None:
            question.language = data.language.strip().lower()
        if data.test_cases is not None:
            question.test_cases = [t.model_dump() for t in data.test_cases]
    if data.rubric is not None:
        if question.type not in ("essay", "code"):
            raise BadRequestError("Only essay and code questions have a rubric")
        criteria = [c.model_dump() for c in data.rubric]
        if question.rubric is None:
            question.rubric = Rubric(course_id=course.course_id, title=question.question_text[:200])
        question.rubric.criteria = criteria
        question.rubric.max_score = sum(c["max_points"] for c in criteria)
    if question.type == "mcq":  # an mcq must always stay answerable
        options = question.options or []
        if len(options) < 2 or question.correct_answer not in options:
            session.rollback()
            raise BadRequestError("A multiple-choice question needs 2+ options and the answer must be one of them")
    session.commit()
    return question


def delete_question(
    session: Session, teacher: User, course_id: uuid.UUID, lesson_id: uuid.UUID, question_id: uuid.UUID
) -> None:
    course = get_owned_course(session, teacher, course_id)
    _require_not_building(course)
    session.delete(_get_question(session, _get_lesson(session, course, lesson_id), question_id))
    session.commit()


def publish(session: Session, teacher: User, course_id: uuid.UUID) -> CourseOut:
    course = get_owned_course(session, teacher, course_id)
    _require_not_building(course)
    if course.status == CourseStatus.published:
        raise ConflictError("The course is already published")
    approved = session.scalar(
        select(func.count()).select_from(Lesson).where(Lesson.course_id == course.course_id, Lesson.approved.is_(True))
    )
    if not approved:
        raise BadRequestError("Approve at least one lesson before publishing")
    course.status = CourseStatus.published
    course.version += 1
    save_snapshot(session, course)  # same transaction: no published version without its snapshot
    session.commit()
    return _out(session, course)


def unpublish(session: Session, teacher: User, course_id: uuid.UUID) -> CourseOut:
    course = get_owned_course(session, teacher, course_id)
    if course.status != CourseStatus.published:
        raise ConflictError("The course is not published")
    course.status = CourseStatus.draft
    session.commit()
    return _out(session, course)
