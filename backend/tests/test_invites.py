import pytest
import resend
from app.classes import invites
from app.models.enums import Role


def test_invite_csv_sends_and_skips(client_as, make_user, monkeypatch):
    sent = []
    monkeypatch.setattr(resend.Emails, "send", lambda p: sent.append(p))
    c = client_as(make_user("t@x.com", Role.teacher, name="Tina"))
    class_id = c.post("/api/classes", json={"name": "Math"}).json()["class_id"]

    csv = b"email\na@x.com\nA@x.com\nbad\nb@x.com\n"
    r = c.post(f"/api/classes/{class_id}/invite-csv", files={"file": ("s.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["invited"] == 2
    assert {s["reason"] for s in body["skipped"]} == {"duplicate in file", "invalid"}
    assert sorted(p["to"][0] for p in sent) == ["a@x.com", "b@x.com"]

    again = c.post(f"/api/classes/{class_id}/invite-csv", files={"file": ("s.csv", b"email\na@x.com\n", "text/csv")})
    assert again.json()["skipped"][0]["reason"] == "already invited"


def test_add_single_student_sends_invite(client_as, make_user, monkeypatch):
    sent = []
    monkeypatch.setattr(resend.Emails, "send", lambda p: sent.append(p))
    c = client_as(make_user("t3@x.com", Role.teacher, name="Tina"))
    class_id = c.post("/api/classes", json={"name": "Math"}).json()["class_id"]
    assert c.post(f"/api/classes/{class_id}/students", json={"email": "Solo@x.com"}).status_code == 200
    assert [p["to"][0] for p in sent] == ["solo@x.com"]


# ------------------------------------------------------------------ accepting an invite

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import ClassInvite, Enrolment, User


@pytest.fixture()
def invite(db, make_user):
    from app.models import SchoolClass

    teacher = make_user("tt@x.com", Role.teacher, name="Tina")
    cls = SchoolClass(teacher_id=teacher.user_id, name="Math")
    db.add(cls)
    db.flush()
    row = ClassInvite(
        class_id=cls.class_id, email="kid@x.com", token_hash=hashlib.sha256(b"tok").hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=1),
    )
    db.add(row)
    db.commit()
    return row


def test_accept_creates_student_login_and_class_seat(client_as, db, invite, monkeypatch):
    made = []
    monkeypatch.setattr(invites, "create_confirmed_user", lambda *a: made.append(a) or True)
    c = client_as(None)
    info = c.get("/api/invites/tok")
    assert info.json() == {"email": "kid@x.com", "class_name": "Math", "teacher_name": "Tina"}

    res = c.post("/api/invites/tok/accept", json={"password": "longenough1"})
    assert res.status_code == 200 and res.json() == {"email": "kid@x.com", "existing_account": False}
    assert made[0][:2] == ("kid@x.com", "longenough1")
    student = db.scalar(select(User).where(User.email == "kid@x.com"))
    assert student.role == Role.student
    assert db.scalar(select(Enrolment).where(Enrolment.student_id == student.user_id)) is not None
    # single use
    assert c.post("/api/invites/tok/accept", json={"password": "longenough1"}).status_code == 400
    assert c.get("/api/invites/tok").status_code == 400


def test_accept_rejects_bad_expired_and_short_password(client_as, db, invite, monkeypatch):
    monkeypatch.setattr(invites, "create_confirmed_user", lambda *a: True)
    c = client_as(None)
    assert c.get("/api/invites/nope").status_code == 400
    assert c.post("/api/invites/tok/accept", json={"password": "short"}).status_code == 422
    invite.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    assert c.post("/api/invites/tok/accept", json={"password": "longenough1"}).status_code == 400


def test_accept_when_login_already_exists_still_joins_class(client_as, db, invite, monkeypatch):
    monkeypatch.setattr(invites, "create_confirmed_user", lambda *a: False)
    res = client_as(None).post("/api/invites/tok/accept", json={"password": "longenough1"})
    assert res.json()["existing_account"] is True
    assert db.scalar(select(Enrolment)) is not None


def test_accept_refuses_non_student_email(client_as, db, invite, make_user, monkeypatch):
    monkeypatch.setattr(invites, "create_confirmed_user", lambda *a: True)
    make_user("kid@x.com", Role.teacher)
    assert client_as(None).post("/api/invites/tok/accept", json={"password": "longenough1"}).status_code == 400
