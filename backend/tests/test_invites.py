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
