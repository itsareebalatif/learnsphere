import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.security import require_role
from app.courses import grading, service
from app.courses.schemas import (
    CourseCreate,
    CourseOut,
    FileOut,
    LessonOut,
    LessonUpdate,
    PlanOut,
    PlanUpdate,
    QuestionOut,
    QuestionUpdate,
)
from app.models import User
from app.models.enums import Role

router = APIRouter(prefix="/api/courses", tags=["courses"])

# Every route is teacher-only, and every service call re-checks that the course belongs to this teacher.
teacher_only = require_role(Role.teacher)


@router.post("", response_model=CourseOut)
def create_course(
    data: CourseCreate, teacher: User = Depends(teacher_only), session: Session = Depends(get_session)
):
    return service.create_course(session, teacher, data)


@router.get("", response_model=list[CourseOut])
def list_courses(teacher: User = Depends(teacher_only), session: Session = Depends(get_session)):
    return service.list_courses(session, teacher)


@router.get("/{course_id}", response_model=CourseOut)
def get_course(
    course_id: uuid.UUID, teacher: User = Depends(teacher_only), session: Session = Depends(get_session)
):
    return service.get_course(session, teacher, course_id)


# ---- files

@router.get("/{course_id}/files", response_model=list[FileOut])
def list_files(
    course_id: uuid.UUID, teacher: User = Depends(teacher_only), session: Session = Depends(get_session)
):
    return service.list_files(session, teacher, course_id)


@router.post("/{course_id}/files", response_model=FileOut)
def upload_file(
    course_id: uuid.UUID,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return service.upload_file(session, teacher, course_id, file, background)


@router.post("/{course_id}/files/{file_id}/reprocess", response_model=FileOut)
def reprocess_file(
    course_id: uuid.UUID,
    file_id: uuid.UUID,
    background: BackgroundTasks,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return service.reprocess_file(session, teacher, course_id, file_id, background)


@router.delete("/{course_id}/files/{file_id}", status_code=204)
def delete_file(
    course_id: uuid.UUID,
    file_id: uuid.UUID,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    service.delete_file(session, teacher, course_id, file_id)
    return Response(status_code=204)


# ---- AI course builder: 1) outline -> teacher reviews it -> 2) lessons, one week at a time

@router.post("/{course_id}/plan", response_model=CourseOut, status_code=202)
def generate_plan(
    course_id: uuid.UUID,
    background: BackgroundTasks,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return service.start_plan(session, teacher, course_id, background)


@router.get("/{course_id}/plan", response_model=PlanOut)
def get_plan(course_id: uuid.UUID, teacher: User = Depends(teacher_only), session: Session = Depends(get_session)):
    return service.get_plan(session, teacher, course_id)


@router.put("/{course_id}/plan", response_model=PlanOut)
def save_plan(
    course_id: uuid.UUID,
    data: PlanUpdate,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return service.save_plan(session, teacher, course_id, data)


@router.post("/{course_id}/build", response_model=CourseOut, status_code=202)
def build_course(
    course_id: uuid.UUID,
    background: BackgroundTasks,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return service.start_build(session, teacher, course_id, background)


@router.get("/{course_id}/lessons", response_model=list[LessonOut])
def list_lessons(
    course_id: uuid.UUID, teacher: User = Depends(teacher_only), session: Session = Depends(get_session)
):
    return service.list_lessons(session, teacher, course_id)


@router.patch("/{course_id}/lessons/{lesson_id}", response_model=LessonOut)
def update_lesson(
    course_id: uuid.UUID,
    lesson_id: uuid.UUID,
    data: LessonUpdate,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return service.update_lesson(session, teacher, course_id, lesson_id, data)


@router.delete("/{course_id}/lessons/{lesson_id}", status_code=204)
def delete_lesson(
    course_id: uuid.UUID,
    lesson_id: uuid.UUID,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    service.delete_lesson(session, teacher, course_id, lesson_id)
    return Response(status_code=204)


@router.post("/{course_id}/lessons/{lesson_id}/regenerate", response_model=LessonOut)
def regenerate_lesson(
    course_id: uuid.UUID,
    lesson_id: uuid.UUID,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return service.regenerate(session, teacher, course_id, lesson_id)


@router.patch("/{course_id}/lessons/{lesson_id}/questions/{question_id}", response_model=QuestionOut)
def update_question(
    course_id: uuid.UUID,
    lesson_id: uuid.UUID,
    question_id: uuid.UUID,
    data: QuestionUpdate,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return service.update_question(session, teacher, course_id, lesson_id, question_id, data)


@router.delete("/{course_id}/lessons/{lesson_id}/questions/{question_id}", status_code=204)
def delete_question(
    course_id: uuid.UUID,
    lesson_id: uuid.UUID,
    question_id: uuid.UUID,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    service.delete_question(session, teacher, course_id, lesson_id, question_id)
    return Response(status_code=204)


# ---- publish

@router.post("/{course_id}/publish", response_model=CourseOut)
def publish_course(
    course_id: uuid.UUID, teacher: User = Depends(teacher_only), session: Session = Depends(get_session)
):
    return service.publish(session, teacher, course_id)


@router.post("/{course_id}/unpublish", response_model=CourseOut)
def unpublish_course(
    course_id: uuid.UUID, teacher: User = Depends(teacher_only), session: Session = Depends(get_session)
):
    return service.unpublish(session, teacher, course_id)


@router.get("/{course_id}/grading", response_model=grading.GradingQueue)
def grading_queue(
    course_id: uuid.UUID,
    status: Literal["pending", "graded", "all"] = "pending",
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return grading.queue(session, teacher, course_id, status)


@router.put("/grading/answers/{answer_id}", response_model=grading.GradingItem)
def grade_answer(
    answer_id: uuid.UUID, data: grading.GradeIn,
    teacher: User = Depends(teacher_only), session: Session = Depends(get_session),
):
    return grading.grade_answer(session, teacher, answer_id, data)
