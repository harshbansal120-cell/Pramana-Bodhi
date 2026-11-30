"""Minimal sessions and access rules (engineering audit, decision D1: "minimal session tokens").

What this is
  * Signing in (voice sign-in, picking a profile, a shared-device switch, creating a profile) ends with POST
    /api/auth/session, which returns a random token bound to {role, user_id}. The browser sends it on every request in
    the `X-Pramana-Session` header (or `?session=` where a header is impossible: <audio src>, WebSocket).
  * One middleware enforces, for every /api route:
      - a valid session, except the public routes below (status, sign-in, phone webhooks, the profile picker);
      - teacher-only routes (class management, teacher studio, copilot, ingestion, voice personas, demo data, link
        approvals) need a teacher session;
      - a route about one student (/students/{id}/..., assignment answers, dashboards) is allowed for that student, a
        teacher, or a parent linked to that student;
      - a route about one parent (/api/family/{pid}/..., /api/agent/parent/{pid}/...) only for that parent.
  * Routes that take the user from the body (/api/agent/turn, /greet, /interrupted, chat, assessments) check that it
    matches the session (`require_self`, `require_student`).

What this is NOT
  Pramāṇa has no passwords or PINs: people sign in by saying their name, and anyone can pick any listed profile.
  A session therefore does not prove identity. It does stop raw API calls that skip sign-in, cross-role escalation
  (a student or parent calling teacher actions), a parent reading another family's child, and self-linking to a
  child. Real authentication (PIN or school login) is listed as remaining work in docs/SECURITY_AUDIT.md.

PRAMANA_AUTH=off disables enforcement (the existing functional test-suite runs that way; tests/test_auth.py enforces).
"""
from __future__ import annotations

import os
import re
import secrets
import time
from collections import defaultdict, deque
from contextvars import ContextVar

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from .db import DB, get_db

HEADER = "x-pramana-session"
_current: ContextVar[dict | None] = ContextVar("pramana_session", default=None)   # set per request by the middleware
TTL = 30 * 24 * 3600            # a shared classroom tablet stays signed in for a month
SCHEMA = """
CREATE TABLE IF NOT EXISTS auth_sessions(token TEXT PRIMARY KEY, role TEXT, user_id TEXT, created_at REAL, last_seen REAL);
CREATE INDEX IF NOT EXISTS auth_sessions_user ON auth_sessions(role, user_id);
"""


def enforced() -> bool:
    return os.getenv("PRAMANA_AUTH", "enforce").lower() not in ("off", "0", "false", "no")


def ensure(db: DB) -> None:
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()


def _exists(db: DB, role: str, user_id: str) -> bool:
    if role == "student":
        return bool(db.one("SELECT 1 FROM students WHERE id=?", (user_id,)))
    if role in ("teacher", "parent"):
        return bool(db.one("SELECT 1 FROM users WHERE id=? AND role=?", (user_id, role)))
    return False


def issue(db: DB, role: str, user_id: str) -> str:
    ensure(db)
    if not _exists(db, role, user_id):
        raise HTTPException(404, "no such user")
    token = secrets.token_urlsafe(32)
    now = time.time()
    db.x("INSERT INTO auth_sessions(token, role, user_id, created_at, last_seen) VALUES(?,?,?,?,?)", (token, role, user_id, now, now))
    return token


def lookup(db: DB, token: str | None) -> dict | None:
    if not token or len(token) > 100:
        return None
    ensure(db)
    s = db.one("SELECT role, user_id, last_seen FROM auth_sessions WHERE token=?", (token,))
    if not s or time.time() - s["last_seen"] > TTL:
        return None
    if time.time() - s["last_seen"] > 300:
        db.x("UPDATE auth_sessions SET last_seen=? WHERE token=?", (time.time(), token))
    return {"role": s["role"], "user_id": s["user_id"]}


def revoke(db: DB, token: str) -> None:
    ensure(db)
    db.x("DELETE FROM auth_sessions WHERE token=?", (token,))


def current() -> dict | None:
    """The session of the request being handled (for helpers deep inside a route)."""
    return _current.get()


def session_of(request) -> dict | None:
    """The caller's session ({role, user_id}), or None. Set by the middleware; also works on WebSockets."""
    s = getattr(request.state, "session", None) if hasattr(request, "state") else None
    if s is not None:
        return s
    token = request.headers.get(HEADER) or request.query_params.get("session")
    return lookup(get_db(), token)


def is_parent_of(db: DB, parent_id: str, student_id: str) -> bool:
    return bool(db.one("SELECT 1 FROM guardianships WHERE parent_id=? AND student_id=?", (parent_id, student_id)))


def can_see_student(db: DB, s: dict | None, student_id: str) -> bool:
    if not s:
        return False
    if s["role"] == "teacher":
        return True
    if s["role"] == "student":
        return s["user_id"] == student_id
    return s["role"] == "parent" and is_parent_of(db, s["user_id"], student_id)


# ---- helpers for routes that take the user from the body ---------------------------------------------------------

def require_self(request: Request, role: str, user_id: str) -> None:
    if not enforced():
        return
    s = session_of(request)
    if not s:
        raise HTTPException(401, "sign in first")
    if s["role"] != role or s["user_id"] != user_id:
        raise HTTPException(403, "this session belongs to someone else")


def require_student(request: Request, student_id: str | None) -> None:
    if not enforced() or not student_id:
        return
    s = session_of(request)
    if not s:
        raise HTTPException(401, "sign in first")
    if not can_see_student(get_db(), s, student_id):
        raise HTTPException(403, "not your record")


def require_teacher(request: Request) -> dict | None:
    if not enforced():
        return None
    s = session_of(request)
    if not s:
        raise HTTPException(401, "sign in first")
    if s["role"] != "teacher":
        raise HTTPException(403, "teachers only")
    return s


# ---- a teacher's cloned voice only says what Guru itself produced --------------------------------------------------

_spoken: deque = deque(maxlen=5000)


def _norm_speech(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())[:2000]


def remember_speech(*texts: str | None) -> None:
    """Called with every reply the server produced in a teacher's voice (persona), so TTS can speak exactly those."""
    for t in texts:
        if t:
            _spoken.append(hash(_norm_speech(t)))


def produced_by_server(text: str) -> bool:
    return hash(_norm_speech(text)) in _spoken


# ---- simple per-key rate limits (in memory; enough for one server process) ---------------------------------------

_hits: dict[str, deque] = defaultdict(deque)


def anonymous_voice_quota(request) -> None:
    """Speech before sign-in (the sign-in conversation) is allowed, but capped per client so the voice quota is safe."""
    if enforced() and not session_of(request):
        rate_limit(f"anon-voice:{request.client.host if request.client else '?'}", 120, 3600)


def rate_limit(key: str, limit: int, window_s: float) -> None:
    q = _hits[key]
    now = time.time()
    while q and now - q[0] > window_s:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, "too many attempts; try again later")
    q.append(now)


# ---- the rules ---------------------------------------------------------------------------------------------------

PUBLIC = [
    (None, r"/api/status"), (None, r"/api/agent/status"), (None, r"/api/agent/brain-health"), (None, r"/api/voice/status"),
    ("POST", r"/api/auth/session"), ("POST", r"/api/auth/logout"), ("GET", r"/api/auth/me"),
    ("POST", r"/api/agent/identify"),                         # voice sign-in itself
    ("GET", r"/api/agent/users"), ("POST", r"/api/agent/users"), ("GET", r"/api/students"), ("POST", r"/api/students"),  # pick / create a profile
    ("GET", r"/api/school/devices/[^/]+"), ("POST", r"/api/school/devices/[^/]+/switch"),   # shared-tablet sign-in
    ("GET", r"/api/guru/curriculum"), ("GET", r"/api/guru/glossary"),
    ("POST", r"/api/ivr/(sim|twilio|parent/sim|parent/twilio)"),   # phone calls have no browser session
    ("GET", r"/api/offline/image"),                                # images inside a downloaded offline pack
    (None, r"/api/voice/stt/stream"),                              # WebSocket: checks ?session= itself
    ("POST", r"/api/voice/live/token"),                            # voice sign-in may use Live: the route checks purpose + rate
    ("POST", r"/api/voice/(stt|tts|tts/stream)"),                  # the sign-in screen talks before there is a session: rate-limited
]
TEACHER = [
    r"/api/guru/teacher/.*", r"/api/core/classes/.*", r"/api/core/(cohorts|compile|compile-source|lesson-plan|parent-drafts)(/.*)?",
    r"/api/core/(questions/grade|calibration|outcomes)(/.*)?", r"/api/agent/messages/teacher", r"/api/agent/speech-class", r"/api/agent/take",
    r"/api/family/link-requests(/.*)?", r"/api/ivr/codes/.*", r"/api/ivr/students/[^/]+/phone", r"/api/ingest/.*", r"/api/school/parents/link",
    r"/api/school/interventions(/.*)?", r"/api/school/students/[^/]+/notes", r"/api/school/students/[^/]+/profile",
    r"/api/school/assignments/[^/]+/(publish|review/[^/]+)", r"/api/school/classes/[^/]+/(roster|enrol|teachers|attendance|exams|assignments|content)",
]
# (starting a live session and registering a shared tablet stay open to any signed-in user: students run group practice
#  on a shared device and the setup is offered to every role)
TEACHER_METHODS = [("POST", r"/api/school/classes"), ("PATCH", r"/api/school/assignments/[^/]+"),
                   ("GET", r"/api/voice/personas(/.*)?"), ("POST", r"/api/voice/personas(/.*)?"), ("PATCH", r"/api/voice/personas/.*"),
                   ("DELETE", r"/api/voice/personas/.*")]
STUDENT_PATH = [re.compile(p) for p in (
    r"^/api/(?:guru|core|school)/students/([^/]+)", r"^/api/students/([^/]+)", r"^/api/agent/speech/([^/]+)",
    r"^/api/school/assignments/[^/]+/(?:student|explain)/([^/]+)",
)]
PARENT_PATH = [re.compile(p) for p in (
    r"^/api/family/(?!link-requests)([^/]+)/", r"^/api/agent/parent/([^/]+)", r"^/api/core/parent/([^/]+)/", r"^/api/agent/messages/parent/([^/]+)",
)]
_PUBLIC = [(m, re.compile(f"^{p}$")) for m, p in PUBLIC]
_TEACHER = [re.compile(f"^{p}$") for p in TEACHER]
_TEACHER_M = [(m, re.compile(f"^{p}$")) for m, p in TEACHER_METHODS]


def check(db: DB, method: str, path: str, s: dict | None, query: dict) -> tuple[int, str] | None:
    """None if allowed, else (status, message)."""
    if not path.startswith("/api/"):
        return None
    if any((m is None or m == method) and r.match(path) for m, r in _PUBLIC):
        return None
    if not s:
        return 401, "sign in first"
    if any(r.match(path) for r in _TEACHER) or any(m == method and r.match(path) for m, r in _TEACHER_M):
        if s["role"] != "teacher":
            return 403, "teachers only"
    for r in PARENT_PATH:
        m = r.match(path)
        if m and not (s["role"] == "parent" and s["user_id"] == m.group(1)):
            return 403, "this is another parent's page"
    for r in STUDENT_PATH:
        m = r.match(path)
        if m and not can_see_student(db, s, m.group(1)):
            return 403, "not your record"
    if s["role"] == "parent" and query.get("parent_id") and query["parent_id"] != s["user_id"]:
        return 403, "this is another parent's page"
    return None


def install(app) -> None:
    """Add the session middleware to the FastAPI app."""

    @app.middleware("http")
    async def _sessions(request: Request, call_next):
        db = get_db()
        token = request.headers.get(HEADER) or request.query_params.get("session")
        s = lookup(db, token) if token else None
        request.state.session = s
        _current.set(s)
        if enforced():
            denied = check(db, request.method, request.url.path, s, dict(request.query_params))
            if denied:
                return JSONResponse({"detail": denied[1]}, status_code=denied[0])
        return await call_next(request)
