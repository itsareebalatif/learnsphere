import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.classes import invites, service
from app.classes.schemas import AddStudentIn, ClassCourseIn, ClassCreate, ClassOut, StudentOut
from app.core.db import get_session
from app.core.security import require_role
from app.models import User
from app.models.enums import Role

router = APIRouter(prefix="/api/classes", tags=["classes"])

teacher_only = require_role(Role.teacher)


@router.post("", response_model=ClassOut)
def create_class(
    data: ClassCreate, teacher: User = Depends(teacher_only), session: Session = Depends(get_session)
):
    return service.create_class(session, teacher, data)


@router.get("", response_model=list[ClassOut])
def list_my_classes(
    user: User = Depends(require_role(Role.teacher, Role.student)),
    session: Session = Depends(get_session),
):
    return service.list_my_classes(session, user)


@router.get("/{class_id}", response_model=ClassOut)
def get_class(
    class_id: uuid.UUID, teacher: User = Depends(teacher_only), session: Session = Depends(get_session)
):
    return service.get_class_out(session, teacher, class_id)


@router.get("/{class_id}/students", response_model=list[StudentOut])
def list_students(
    class_id: uuid.UUID, teacher: User = Depends(teacher_only), session: Session = Depends(get_session)
):
    return service.list_students(session, teacher, class_id)


@router.post("/{class_id}/students", response_model=StudentOut)
def add_student(
    class_id: uuid.UUID,
    data: AddStudentIn,
    background: BackgroundTasks,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    student = service.add_student(session, teacher, class_id, data)
    if not student.joined:  # hasn't logged in yet -> email them an invite
        invites.invite_single(session, teacher, class_id, student.email, background)
    return student


@router.post("/{class_id}/invite-csv", response_model=invites.InviteResult)
def invite_csv(
    class_id: uuid.UUID,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return invites.invite_from_csv(session, teacher, class_id, file, background)


@router.delete("/{class_id}/students/{student_id}", status_code=204)
def remove_student(
    class_id: uuid.UUID,
    student_id: uuid.UUID,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    service.remove_student(session, teacher, class_id, student_id)


@router.put("/{class_id}/course", response_model=ClassOut)
def set_course(
    class_id: uuid.UUID,
    data: ClassCourseIn,
    teacher: User = Depends(teacher_only),
    session: Session = Depends(get_session),
):
    return service.set_class_course(session, teacher, class_id, data)
