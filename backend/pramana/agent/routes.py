"""HTTP routes for the voice agent (all roles) and for users, mounted by `pramana.api`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from .. import config, llm
from ..db import get_db
from ..speech import assess as SA
from ..voice import gnani, live, persona as VP
from ..voice.verbalize import verbalize
from . import brain, messages as MSG, onboard, tools, users
from ..uploads import LIMITS, read_limited
from .. import auth

router = APIRouter(prefix="/api/agent", tags=["agent"])
db = get_db()
users.ensure(db)


class UserIn(BaseModel):
    name: str
    role: str
    language: str = "en"
    children: list[str] | None = None


class UserPatch(BaseModel):
    name: str | None = None
    language: str | None = None
    children: list[str] | None = None


class TurnIn(BaseModel):
    role: str
    user_id: str
    text: str
    alternatives: list[str] | None = None       # e.g. the digits pass of Prisma, or the browser's alternatives
    detected_language: str | None = None
    view: str | None = None                     # the screen the user is looking at
    child_id: str | None = None                 # parents: which child they are asking about
    features: dict | None = None                # acoustic features of the utterance (pace, pauses, intonation)
    screen_actions: list[dict] | None = None    # what can be done on the current screen: [{id, label, keywords}]
    page: dict | None = None                    # what is open on the screen (an assignment, a passage, a mode)


def _guard(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except KeyError as e:
        raise HTTPException(404, f"not found: {e}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/status")
def status():
    return {"brain": {"spec": llm.spec_for("agent"), "ready": llm.available("agent"), "last_error": llm.LAST_ERROR.get("agent")},
            "voice": live.provider(), "fallback": live.fallback(),
            "live": {"ready": live.provider() == "live", "available": live.available(), "model": config.GEMINI_LIVE_MODEL},
            "gnani": {"ready": gnani.available() and live.provider() == "gnani", "configured": gnani.available(), "streaming": gnani.available() and config.GNANI_STREAMING, "stt_model": config.GNANI_STT_MODEL, "tts_model": config.GNANI_TTS_MODEL,
                      "voice": config.GNANI_TTS_VOICE}}


_HEALTH: dict = {}


@router.get("/brain-health")
def brain_health(refresh: bool = False):
    """Is every spoken turn understood by the AI model, or by the basic keyword rules? (checked with one tiny call,
    cached for five minutes). Shown in the voice dock so a wrong model id or a missing key is visible at once."""
    import time as _t

    if not refresh and _HEALTH and _t.time() - _HEALTH["at"] < 300:
        return _HEALTH["result"]
    t0 = _t.time()
    if not llm.available("agent"):
        res = {"ai": False, "spec": llm.spec_for("agent"), "reason": "No API key configured: using basic rules (set GEMINI_API_KEY or ANTHROPIC_API_KEY in .env to understand any phrasing)"}
    else:
        try:
            llm.ask("agent", "Reply with JSON only.", "Say ok.", llm.obj(ok=llm.BOOL), max_tokens=20)
            res = {"ai": True, "spec": llm.spec_for("agent"), "ms": round((_t.time() - t0) * 1000), "note": llm.LAST_ERROR.get("agent")}
        except Exception as e:
            res = {"ai": False, "spec": llm.spec_for("agent"), "reason": f"AI model failed ({str(e)[:160]}): using basic rules"}
    _HEALTH.update(at=_t.time(), result=res)
    return res


@router.get("/users")
def list_users(role: str, request: Request):
    """The profile picker. Without a teacher session, only names: never which children a parent is linked to."""
    if role not in users.ROLES:
        raise HTTPException(400, "role must be student, teacher or parent")
    rows = users.list_users(db, role)
    s = auth.session_of(request)
    if auth.enforced() and not (s and s["role"] == "teacher"):
        rows = [{k: v for k, v in r.items() if k in ("id", "name", "role", "language")} for r in rows]
    return rows


@router.post("/users")
def create_user(body: UserIn):
    """A new teacher or parent profile. A parent's children are not linked from here (anyone could claim any child):
    each becomes a link request the class teacher approves, or the parent links instantly with the child's school code."""
    if not body.name.strip():
        raise HTTPException(400, "name required")
    wanted = list(body.children or []) if body.role == "parent" else []
    u = _guard(users.create, db, body.name, body.role, body.language, None if (auth.enforced() and wanted) else body.children)
    if auth.enforced() and wanted:
        from ..core import family as F
        for sid in wanted:
            st = db.one("SELECT name FROM students WHERE id=?", (sid,))
            if st:
                F.request_link(db, u["id"], st["name"])
        u = {**u, "link_requests": len(wanted)}
    return u


@router.patch("/users/{role}/{user_id}")
def patch_user(role: str, user_id: str, body: UserPatch, request: Request):
    auth.require_self(request, role, user_id)
    if not users.get(db, role, user_id):
        raise HTTPException(404, "user not found")
    if body.children is not None and role == "parent":
        if not auth.enforced():
            users.set_children(db, user_id, body.children)
        else:
            # unlinking is always allowed; linking a new child goes through the teacher (or the child's school code)
            current = {k["id"] for k in users.children_of(db, user_id)}
            keep = [c for c in body.children if c in current]
            users.set_children(db, user_id, keep)
            from ..core import family as F
            for sid in set(body.children) - current:
                st = db.one("SELECT name FROM students WHERE id=?", (sid,))
                if st:
                    F.request_link(db, user_id, st["name"])
    return users.update(db, role, user_id, body.name, body.language)


@router.post("/turn")
def turn(body: TurnIn, request: Request):
    auth.require_self(request, body.role, body.user_id)       # the voice turn acts as the signed-in user only
    res = _guard(brain.handle, db, body.role, body.user_id, body.text, alternatives=body.alternatives,
                 detected_language=body.detected_language, view=body.view, child_id=body.child_id, features=body.features,
                 screen_actions=(body.screen_actions or [])[:60], page=body.page)
    if res.get("persona_id"):
        auth.remember_speech(res.get("say"), res.get("speak"), res.get("speak_deva"))
    return res


@router.get("/greet")
def greet(role: str, user_id: str, request: Request):
    auth.require_self(request, role, user_id)
    res = _guard(brain.greet, db, role, user_id)
    if res.get("persona_id"):
        auth.remember_speech(res.get("say"), res.get("speak"), res.get("speak_deva"))
    return res


@router.get("/parent/{parent_id}/children")
def parent_children(parent_id: str):
    if not users.get(db, "parent", parent_id):
        raise HTTPException(404, "parent not found")
    return tools.parent_children(db, parent_id)


@router.get("/parent/{parent_id}/children/{student_id}")
def parent_child(parent_id: str, student_id: str):
    if not users.is_child(db, parent_id, student_id):
        raise HTTPException(403, "not your child")
    from ..guru import teacher as TS

    detail = TS.student_detail(db, student_id)
    return {"snapshot": tools.child_snapshot(db, student_id), "mastery": detail["mastery"], "profile": detail["profile"],
            "turns": detail["turns"][-20:]}


class InterruptedIn(BaseModel):
    role: str
    user_id: str
    say: str
    spoken_chars: int = 0


@router.post("/interrupted")
def interrupted(body: InterruptedIn, request: Request):
    """The browser reports that Guru was cut off mid-reply, so "okay, continue" can resume from there."""
    auth.require_self(request, body.role, body.user_id)
    brain.interrupted(db, body.role, body.user_id, body.say, max(0, body.spoken_chars))
    return {"ok": True}


# --------------------------------------------------------------------------- sign in by voice

class IdentifyIn(BaseModel):
    text: str = ""
    state: dict | None = None
    lang: str | None = None                     # the screen's language, for the first greeting


@router.post("/identify")
def identify(body: IdentifyIn):
    """One spoken turn of signing in: "Main Sunita, teacher hoon" -> confirm -> signed in (or a new profile)."""
    return onboard.identify(db, body.text, body.state, body.lang)


# --------------------------------------------------------------------------- teacher voice recording, driven by voice

@router.post("/take")
async def voice_take(teacher_id: str = Form(...), persona_id: str = Form(...), line: int = Form(...),
                     audio: UploadFile = File(...)):
    """One line of the voice-recording script, read aloud by the teacher. Replies like a turn: what to say next,
    and either the next line to capture or the finished voice. With Gnani, what was read is transcribed too, so a
    spoken command in the middle ("ruko", "baad mein") is understood instead of being stored as a recording."""
    p = VP.get(db, persona_id)
    if not p or p["teacher_id"] != teacher_id:
        raise HTTPException(404, "voice not found")
    t = users.get(db, "teacher", teacher_id) or {}
    hi = t.get("language") != "en"
    lang = "hinglish" if hi else "en"
    lines = VP.consent_script(t.get("name", ""), p["subject"], lang)
    wav = await read_limited(audio, LIMITS["audio"])
    heard = None
    if gnani.available():
        try:
            heard = gnani.transcribe(wav, keyterms=[t.get("name", "")], dual=False)["text"]
        except gnani.GnaniError:
            heard = None
        if heard is not None and line < len(lines):
            al = SA.align(lines[line], heard)
            if al["total"] and al["matched"] / al["total"] < 0.3 and len(heard.split()) <= 8:
                res = brain.handle(db, "teacher", teacher_id, heard)       # not a reading: treat it as speech to the app
                return {**res, "capture": None, "heard": heard}
    try:
        r = VP.add_take(db, persona_id, line, wav)
    except ValueError as e:
        raise HTTPException(400, str(e))

    def reply(say, capture=None, data=None):
        return {"role": "teacher", "say": say, "speak": verbalize(say, lang), "lang": lang, "capture": capture,
                "data": {**(data or {}), "take": r, "voices_changed": True}, "navigate": {"view": "voices"}, "heard": heard}

    if not r["ok"]:
        say = VP.QUALITY_SAY[r["quality"]["reason"]][hi] + " " + lines[line]
        return reply(say, {"kind": "voice_take", "persona_id": persona_id, "line": line, "lines": lines})
    nxt = next((i for i in range(len(lines)) if i not in r["takes"]), None)
    if nxt is not None:
        say = ("Bahut accha. Agli line: " if hi else "Lovely. Next line: ") + lines[nxt]
        return reply(say, {"kind": "voice_take", "persona_id": persona_id, "line": nxt, "lines": lines})
    try:
        done = VP.clone(db, persona_id)
    except (ValueError, gnani.GnaniError) as e:
        return reply(("Recording ho gayi, par awaaz abhi ban nahi payi: " if hi else "Recorded, but I couldn't build the voice yet: ")
                     + str(e)[:160])
    if done.get("cloned_now"):
        say = ("Ho gaya! Aapki awaaz taiyaar hai. Ab bachche Guru ko aapki awaaz mein sunenge. Sunna ho toh boliye: meri awaaz mein kuch bolo."
               if hi else "Done! Your voice is ready, and students will now hear Guru in it. To hear it, say: speak in my voice.")
    else:
        say = ("Recording save ho gayi. Asli awaaz banane ke liye Gnani key chahiye; tab tak ek milti-julti awaaz aapke phrases ke saath bolegi."
               if hi else "Your recording is saved. Building the real voice needs a Gnani key; until then a stand-in voice uses your phrases.")
    return {**reply(say), "voice": VP.public(VP.get(db, persona_id)), "persona_id": persona_id}


# --------------------------------------------------------------------------- messages and speaking skills (secondary screens)

class MessageIn(BaseModel):
    text: str
    student_id: str
    parent_id: str | None = None
    teacher_id: str | None = None
    reply_to: int | None = None


@router.get("/messages/teacher")
def teacher_messages():
    return MSG.for_teacher(db)


@router.get("/messages/parent/{parent_id}")
def parent_messages(parent_id: str, student_id: str | None = None):
    if not users.get(db, "parent", parent_id):
        raise HTTPException(404, "parent not found")
    return MSG.for_parent(db, parent_id, student_id)


def _own_message(request: Request, mid: int) -> dict:
    m = MSG.get(db, mid)
    if not m:
        raise HTTPException(404, "message not found")
    s = auth.session_of(request)
    if auth.enforced() and not (s and (s["role"] == "teacher" or (s["role"] == "parent" and s["user_id"] == m.get("parent_id")))):
        raise HTTPException(403, "not your message")
    return m


@router.post("/messages/{mid}/read")
def read_message(mid: int, request: Request):
    _own_message(request, mid)
    MSG.mark_read(db, [mid])
    return MSG.get(db, mid)


@router.post("/messages/{mid}/resolve")
def resolve_message(mid: int, request: Request):
    _own_message(request, mid)
    MSG.resolve(db, mid)
    return MSG.get(db, mid)


@router.get("/speech/{student_id}")
def speech_profile(student_id: str):
    if not db.one("SELECT 1 FROM students WHERE id=?", (student_id,)):
        raise HTTPException(404, "student not found")
    return {**SA.profile(db, student_id), "task": db.get_kv(f"speech:task:{student_id}")}


@router.get("/speech-class")
def speech_class():
    return SA.class_summary(db)
