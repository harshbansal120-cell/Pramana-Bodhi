"""Access rules (backend/pramana/auth.py), with enforcement ON, through the real FastAPI app.

These are the audit's authorization-boundary tests: who may call what, and that a parent can never reach another
family's child. Identity itself is not authenticated (Pramāṇa has no passwords by design); see docs/SECURITY_AUDIT.md.
"""
import pytest
from fastapi.testclient import TestClient

from pramana.agent import users
from pramana.db import get_db
from pramana.school import ivr


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("PRAMANA_AUTH", "enforce")
    from pramana import auth
    from pramana.api import app
    auth._hits.clear()
    db = get_db()
    users.ensure(db)
    for sid, name in (("a1", "Aarav"), ("r1", "Riya")):
        db.x("INSERT OR IGNORE INTO students(id, name, level, language, created_at) VALUES(?,?,?,?,0)", (sid, name, "beginner", "en"))
    t = users.create(db, "Sunita", "teacher", "en")
    p = users.create(db, "Meena", "parent", "en", ["a1"])
    q = users.create(db, "Ravi", "parent", "en", ["r1"])
    return TestClient(app), db, t, p, q


def login(c, role, uid):
    r = c.post("/api/auth/session", json={"role": role, "user_id": uid})
    assert r.status_code == 200, r.text
    return {"X-Pramana-Session": r.json()["token"]}


def test_public_routes_work_without_a_session(env):
    c, *_ = env
    for path in ("/api/status", "/api/agent/status", "/api/guru/curriculum", "/api/agent/users?role=student"):
        assert c.get(path).status_code == 200, path


def test_everything_else_needs_a_session(env):
    c, *_ = env
    assert c.post("/api/agent/turn", json={"role": "student", "user_id": "a1", "text": "hi"}).status_code == 401
    assert c.get("/api/core/students/a1/state").status_code == 401
    assert c.get("/api/agent/messages/teacher").status_code == 401


def test_a_session_is_only_for_an_existing_user(env):
    c, *_ = env
    assert c.post("/api/auth/session", json={"role": "teacher", "user_id": "nobody"}).status_code == 404
    assert c.post("/api/auth/session", json={"role": "admin", "user_id": "a1"}).status_code == 400


def test_a_student_sees_only_their_own_records(env):
    c, *_ = env
    h = login(c, "student", "a1")
    assert c.get("/api/core/students/a1/state", headers=h).status_code == 200
    assert c.get("/api/core/students/r1/state", headers=h).status_code == 403
    assert c.get("/api/guru/students/r1/lab", headers=h).status_code == 403


def test_the_voice_turn_acts_only_as_the_signed_in_user(env):
    c, *_ = env
    h = login(c, "student", "a1")
    assert c.post("/api/agent/turn", json={"role": "student", "user_id": "r1", "text": "hi"}, headers=h).status_code == 403
    assert c.post("/api/agent/turn", json={"role": "teacher", "user_id": "a1", "text": "hi"}, headers=h).status_code == 403


def test_students_and_parents_cannot_call_teacher_routes(env):
    c, db, t, p, q = env
    for h in (login(c, "student", "a1"), login(c, "parent", p["id"])):
        assert c.get("/api/guru/teacher/overview", headers=h).status_code == 403
        assert c.get("/api/agent/messages/teacher", headers=h).status_code == 403
        assert c.delete("/api/guru/teacher/demo-class", headers=h).status_code == 403
        assert c.post("/api/core/parent-drafts/send", json={"drafts": [], "teacher_id": t["id"]}, headers=h).status_code == 403
    assert c.get("/api/guru/teacher/overview", headers=login(c, "teacher", t["id"])).status_code == 200


def test_a_parent_reaches_only_their_own_child_and_page(env):
    c, db, t, p, q = env
    h = login(c, "parent", p["id"])
    assert c.get(f"/api/family/{p['id']}/child/a1/overview", headers=h).status_code == 200
    assert c.get(f"/api/family/{p['id']}/child/r1/overview", headers=h).status_code == 403       # not their child
    assert c.get(f"/api/family/{q['id']}/status", headers=h).status_code == 403                  # another parent's page
    assert c.get("/api/core/students/r1/journey", headers=h).status_code == 403
    assert c.get("/api/core/students/a1/journey", headers=h).status_code == 200


def test_a_parent_cannot_link_themselves_to_any_child(env):
    c, db, t, p, q = env
    h = login(c, "parent", p["id"])
    r = c.patch(f"/api/agent/users/parent/{p['id']}", json={"children": ["a1", "r1"]}, headers=h)
    assert r.status_code == 200
    assert not users.is_child(db, p["id"], "r1") and users.is_child(db, p["id"], "a1")          # became a request instead
    assert db.one("SELECT 1 FROM family_link_requests WHERE parent_id=? AND child_name='Riya'", (p["id"],))
    r = c.post("/api/agent/users", json={"name": "Mallory", "role": "parent", "children": ["r1"]})
    assert not users.is_child(db, r.json()["id"], "r1")
    other = c.patch(f"/api/agent/users/parent/{q['id']}", json={"name": "x"}, headers=h)
    assert other.status_code == 403                                                             # nor edit another profile


def test_only_teachers_approve_link_requests(env):
    c, db, t, p, q = env
    from pramana.core import family as F
    F.request_link(db, p["id"], "Riya")
    rid = db.one("SELECT id FROM family_link_requests WHERE parent_id=?", (p["id"],))["id"]
    hp = login(c, "parent", p["id"])
    assert c.post(f"/api/family/link-requests/{rid}", json={"approve": True, "student_id": "r1"}, headers=hp).status_code == 403
    assert not users.is_child(db, p["id"], "r1")


def test_link_codes_cannot_be_guessed_quickly(env):
    c, db, t, p, q = env
    ivr.ensure(db)
    h = login(c, "parent", p["id"])
    codes = [c.post(f"/api/family/{p['id']}/link", json={"child_name": "", "code": f"{i:04d}"}, headers=h).status_code for i in range(10)]
    assert 429 in codes


def test_profile_picker_never_reveals_which_child_a_parent_has(env):
    c, *_ = env
    rows = c.get("/api/agent/users?role=parent").json()
    assert rows and all("children" not in r for r in rows)


def test_messages_belong_to_their_parent(env):
    c, db, t, p, q = env
    from pramana.agent import messages as MSG
    m = MSG.send(db, student_id="a1", parent_id=p["id"], direction="to_teacher", text="hello")
    assert c.post(f"/api/agent/messages/{m['id']}/read", headers=login(c, "parent", q["id"])).status_code == 403
    assert c.post(f"/api/agent/messages/{m['id']}/read", headers=login(c, "parent", p["id"])).status_code == 200


def test_a_teacher_voice_only_speaks_guru_replies(env):
    c, db, t, p, q = env
    from pramana.voice import persona as VP
    vp = VP.create(db, t["id"], "maths")
    h = login(c, "student", "a1")
    r = c.post("/api/voice/tts", json={"text": "Anything I like, in my teacher's voice", "lang": "en", "persona_id": vp["id"]}, headers=h)
    assert r.status_code == 403
    from pramana import auth
    auth.remember_speech("Well done, that is right.")
    r = c.post("/api/voice/tts", json={"text": "Well done, that is right.", "lang": "en", "persona_id": vp["id"]}, headers=h)
    assert r.status_code != 403                                                                 # no Gnani key here: 503, not refused


def test_another_teachers_voice_is_off_limits(env):
    c, db, t, p, q = env
    from pramana.voice import persona as VP
    vp = VP.create(db, t["id"], "maths")
    t2 = users.create(db, "Other", "teacher", "en")
    assert c.delete(f"/api/voice/personas/{vp['id']}", headers=login(c, "teacher", t2["id"])).status_code == 403
    assert VP.get(db, vp["id"])


def test_live_token_needs_a_session_except_for_sign_in(env):
    c, *_ = env
    assert c.post("/api/voice/live/token", json={"purpose": "agent"}).status_code == 401
    assert c.post("/api/voice/live/token", json={"purpose": "signin"}).status_code == 503      # allowed through; no Gemini key here


def test_stt_websocket_needs_a_matching_session(env):
    c, *_ = env
    with c.websocket_connect("/api/voice/stt/stream?role=student&user_id=a1") as ws:
        assert "sign in" in ws.receive_text()


def test_logout_ends_the_session(env):
    c, *_ = env
    h = login(c, "student", "a1")
    assert c.get("/api/auth/me", headers=h).status_code == 200
    c.post("/api/auth/logout", headers=h)
    assert c.get("/api/core/students/a1/state", headers=h).status_code == 401
