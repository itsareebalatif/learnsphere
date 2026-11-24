import csv
import hashlib
import io
import logging
import secrets
from datetime import datetime, timedelta, timezone

from email_validator import EmailNotValidError, validate_email
from fastapi import BackgroundTasks, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.classes.service import get_owned_class
from app.classes.tasks import send_invite_task
from app.core.email import send_invite_email
from app.core.config import settings
from app.auth.service import create_confirmed_user
from app.core.errors import BadRequestError, ConflictError, PayloadTooLargeError
from app.models import Enrolment, SchoolClass, User
from app.models.class_invite import ClassInvite
from app.models.enums import Role

logger = logging.getLogger(__name__)

MAX_CSV_BYTES = 1_000_000
MAX_ROWS = 500


class SkippedEmail(BaseModel):
    email: str
    reason: str


class InviteResult(BaseModel):
    invited: int
    skipped: list[SkippedEmail]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _parse_emails(raw: bytes) -> list[str]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BadRequestError("CSV must be UTF-8 encoded")
    reader = csv.DictReader(io.StringIO(text))
    key = next((f for f in (reader.fieldnames or []) if f.strip().lower() == "email"), None)
    if key is None:
        raise BadRequestError("CSV must contain an 'email' column")
    emails = [(row.get(key) or "").strip() for row in reader]
    if len(emails) > MAX_ROWS:
        raise BadRequestError(f"Maximum {MAX_ROWS} rows per upload")
    return emails


def _send_invite(email: str, class_name: str, teacher_name: str, token: str) -> None:
    """BackgroundTasks fallback (no Redis configured): log instead of raising."""
    try:
        send_invite_email(email, class_name, teacher_name, token)
    except Exception:
        logger.exception("Failed to send invite to %s", email)


def _dispatch(background: BackgroundTasks, email: str, class_name: str, teacher_name: str, token: str) -> None:
    if settings.redis_url:
        try:
            send_invite_task.delay(email, class_name, teacher_name, token)
            return
        except Exception:
            logger.exception("Queue unavailable; sending the invite to %s directly", email)
    background.add_task(_send_invite, email, class_name, teacher_name, token)


def invite_from_csv(
    session: Session, teacher: User, class_id, file: UploadFile, background: BackgroundTasks
) -> InviteResult:
    cls: SchoolClass = get_owned_class(session, teacher, class_id)
    raw = file.file.read(MAX_CSV_BYTES + 1)
    if len(raw) > MAX_CSV_BYTES:
        raise PayloadTooLargeError("CSV too large (max 1 MB)")

    enrolled = set(session.scalars(
        select(User.email).join(Enrolment, Enrolment.student_id == User.user_id).where(Enrolment.class_id == cls.class_id)
    ))
    now = datetime.now(timezone.utc)
    pending = set(session.scalars(
        select(ClassInvite.email).where(
            ClassInvite.class_id == cls.class_id, ClassInvite.used_at.is_(None), ClassInvite.expires_at > now
        )
    ))
    for stale in session.scalars(select(ClassInvite).where(
        ClassInvite.class_id == cls.class_id,
        (ClassInvite.used_at.is_not(None)) | (ClassInvite.expires_at <= now),
    )):
        session.delete(stale)
    session.flush()

    seen: set[str] = set()
    skipped: list[SkippedEmail] = []
    outbox: list[tuple[str, str]] = []
    expires = now + timedelta(days=settings.invite_ttl_days)

    for original in _parse_emails(raw):
        try:
            email = validate_email(original, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            skipped.append(SkippedEmail(email=original, reason="invalid"))
            continue
        if email in seen:
            skipped.append(SkippedEmail(email=email, reason="duplicate in file"))
        elif email in enrolled:
            skipped.append(SkippedEmail(email=email, reason="already in class"))
        elif email in pending:
            skipped.append(SkippedEmail(email=email, reason="already invited"))
        else:
            token = secrets.token_urlsafe(32)
            session.add(ClassInvite(class_id=cls.class_id, email=email, token_hash=_hash(token), expires_at=expires))
            outbox.append((email, token))
        seen.add(email)

    session.commit()
    for email, token in outbox:
        _dispatch(background, email, cls.name, teacher.full_name, token)
    return InviteResult(invited=len(outbox), skipped=skipped)


def invite_single(
    session: Session, teacher: User, class_id, email: str, background: BackgroundTasks
) -> None:
    """Create a single-use invite for one email and queue the mail (replaces any old invite)."""
    cls = get_owned_class(session, teacher, class_id)
    email = email.lower()
    for old in session.scalars(
        select(ClassInvite).where(ClassInvite.class_id == cls.class_id, ClassInvite.email == email)
    ):
        session.delete(old)
    session.flush()
    token = secrets.token_urlsafe(32)
    session.add(ClassInvite(
        class_id=cls.class_id, email=email, token_hash=_hash(token),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.invite_ttl_days),
    ))
    session.commit()
    _dispatch(background, email, cls.name, teacher.full_name, token)



class InviteInfo(BaseModel):
    email: str
    class_name: str
    teacher_name: str


class AcceptIn(BaseModel):
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)


class AcceptOut(BaseModel):
    email: str
    existing_account: bool  # True: they already had a login, so they just need to log in


def _open_invite(session: Session, token: str) -> ClassInvite:
    """The unused, unexpired invite for this link, or the same vague error for every failure."""
    invite = session.scalar(select(ClassInvite).where(ClassInvite.token_hash == _hash(token)))
    expires = invite.expires_at if invite else None
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if invite is None or invite.used_at is not None or expires <= datetime.now(timezone.utc):
        raise BadRequestError("This invite link is invalid or has expired. Ask your teacher to send a new one.")
    return invite


def invite_info(session: Session, token: str) -> InviteInfo:
    invite = _open_invite(session, token)
    cls = session.get(SchoolClass, invite.class_id)
    return InviteInfo(email=invite.email, class_name=cls.name, teacher_name=cls.teacher.full_name)


def accept_invite(session: Session, token: str, data: AcceptIn) -> AcceptOut:
    """Student sets a password: we create their confirmed login, the student row and the class seat."""
    invite = _open_invite(session, token)
    cls = session.get(SchoolClass, invite.class_id)
    student = session.scalar(select(User).where(User.email == invite.email))
    if student is not None and student.role != Role.student:
        raise BadRequestError("That email belongs to a non-student account")
    if student is None:
        student = User(
            email=invite.email, full_name=(data.full_name or invite.email.split("@")[0]).strip(),
            role=Role.student, org_id=cls.org_id,
        )
        session.add(student)
        session.flush()
    elif student.auth_id is not None:
        raise ConflictError("You already have an account. Log in instead.")

    created = create_confirmed_user(invite.email, data.password, student.full_name)
    if session.scalar(select(Enrolment).where(Enrolment.class_id == cls.class_id, Enrolment.student_id == student.user_id)) is None:
        session.add(Enrolment(class_id=cls.class_id, student_id=student.user_id))
    invite.used_at = datetime.now(timezone.utc)
    session.commit()
    return AcceptOut(email=invite.email, existing_account=not created)
