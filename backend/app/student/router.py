import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.security import require_role
from app.models import User
from app.models.enums import Role
from app.student import service, submissions
from app.ai import tutor
from app.student.schemas import StudentCourseOut, StudentCourseView, SubmissionOut, SubmitIn, TutorAsk, TutorMessageOut

router = APIRouter(prefix="/api/student", tags=["student"])
student_only = require_role(Role.student)


@router.get("/courses", response_model=list[StudentCourseOut])
def my_courses(student: User = Depends(student_only), session: Session = Depends(get_session)):
    return service.list_my_courses(session, student)


@router.get("/courses/available", response_model=list[StudentCourseOut])
def available(student: User = Depends(student_only), session: Session = Depends(get_session)):
    return service.list_available(session, student)


@router.post("/courses/{course_id}/enroll", response_model=StudentCourseOut, status_code=201)
def enroll(course_id: uuid.UUID, student: User = Depends(student_only), session: Session = Depends(get_session)):
    return service.enroll(session, student, course_id)


@router.get("/courses/{course_id}", response_model=StudentCourseView)
def read_course(course_id: uuid.UUID, student: User = Depends(student_only), session: Session = Depends(get_session)):
    return service.get_course_view(session, student, course_id)


@router.get("/courses/{course_id}/tutor", response_model=list[TutorMessageOut])
def tutor_history(course_id: uuid.UUID, student: User = Depends(student_only), session: Session = Depends(get_session)):
    return tutor.get_history(session, student, course_id)


@router.post("/courses/{course_id}/tutor", response_model=TutorMessageOut)
def tutor_ask(
    course_id: uuid.UUID, data: TutorAsk,
    student: User = Depends(student_only), session: Session = Depends(get_session),
):
    return tutor.ask_tutor(session, student, course_id, data.message.strip(), data.lesson_id)


@router.post("/lessons/{lesson_id}/submit", response_model=SubmissionOut, status_code=201)
def submit_lesson(
    lesson_id: uuid.UUID, data: SubmitIn,
    student: User = Depends(student_only), session: Session = Depends(get_session),
):
    return submissions.submit(session, student, lesson_id, data)


@router.get("/courses/{course_id}/submissions", response_model=list[SubmissionOut])
def my_submissions(course_id: uuid.UUID, student: User = Depends(student_only), session: Session = Depends(get_session)):
    return submissions.list_submissions(session, student, course_id)
