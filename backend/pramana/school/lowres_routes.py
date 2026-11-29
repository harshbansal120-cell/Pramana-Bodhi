"""Low-Resource Learning Mode routes: Classroom Mode, Shared Device Mode, Offline Mode and Basic Phone (IVR) Mode."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..db import get_db
from . import devices, groups, ivr, live_class, offline, store

router = APIRouter(tags=["low-resource"])
db = get_db()
devices.ensure(db)
offline.ensure(db)
ivr.ensure(db)


def _g(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except KeyError as e:
        raise HTTPException(404, f"not found: {e}")
    except ValueError as e:
        raise HTTPException(400, str(e))


# --------------------------------------------------------------------------- Classroom Mode (and group practice)

class LiveStartIn(BaseModel):
    owner: str                       # a teacher id, or "device:<id>" for group practice on a shared tablet
    concept: str | None = None
    class_id: str | None = None
    student_ids: list[str] | None = None
    lang: str = "en"


class LiveSayIn(BaseModel):
    text: str
    lang: str = "en"
    class_id: str | None = None


class LiveAnswerIn(BaseModel):
    who: str
    answer: str


@router.post("/api/school/live/start")
def live_start(body: LiveStartIn):
    students = None
    if body.student_ids:
        students = db.q(f"SELECT id, name FROM students WHERE id IN ({','.join('?' * len(body.student_ids))})", body.student_ids)
    return _g(live_class.start, db, body.owner, body.concept, body.class_id, body.lang, students)


@router.get("/api/school/live/{owner}")
def live_get(owner: str):
    s = live_class.get(db, owner)
    return live_class._public(s) if s else None


@router.post("/api/school/live/{owner}/say")
def live_say(owner: str, body: LiveSayIn):
    """Any spoken classroom command: 'Aarav ne kaha 3 by 5', 'answers dikhao', 'agla sawaal', 'khatam'."""
    hint = {"id": body.class_id} if body.class_id else None
    return _g(live_class.handle_utterance, db, owner, body.text, body.lang, hint)


@router.post("/api/school/live/{owner}/answer")
def live_answer(owner: str, body: LiveAnswerIn):
    return _g(live_class.record, db, owner, body.who, body.answer)


@router.post("/api/school/live/{owner}/reveal")
def live_reveal(owner: str):
    return _g(live_class.reveal, db, owner)


@router.post("/api/school/live/{owner}/next")
def live_next(owner: str):
    return _g(live_class.next_question, db, owner)


@router.post("/api/school/live/{owner}/end")
def live_end(owner: str):
    return _g(live_class.end, db, owner)


@router.get("/api/school/live/join/{code}")
def live_join(code: str):
    """A group tablet joins the teacher's classroom session with the code on the projector."""
    return _g(live_class.join, db, code)


# --------------------------------------------------------------------------- group practice / short assessments on a tablet

class GroupStartIn(BaseModel):
    student_ids: list[str]
    concept: str | None = None
    mode: str = "practice"           # practice | assessment
    per_student: int = 3
    lang: str = "en"


class GroupSayIn(BaseModel):
    text: str
    lang: str = "en"
    device_id: str | None = None


@router.post("/api/school/groups/{owner}/start")
def group_start(owner: str, body: GroupStartIn):
    members = db.q(f"SELECT id, name FROM students WHERE id IN ({','.join('?' * len(body.student_ids))})", body.student_ids) if body.student_ids else []
    members.sort(key=lambda m: body.student_ids.index(m["id"]))
    return _g(groups.start, db, owner, members, body.concept, body.mode, max(1, min(body.per_student, 10)), body.lang)


@router.get("/api/school/groups/{owner}")
def group_get(owner: str):
    s = groups.get(db, owner)
    return groups._public(s) if s else None


@router.post("/api/school/groups/{owner}/say")
def group_say(owner: str, body: GroupSayIn):
    """Voice in a group session: names to start, then answers from whoever's turn it is, 'skip', 'hint', 'khatam'."""
    roster = devices.get(db, body.device_id)["roster"] if body.device_id else db.q("SELECT id, name FROM students ORDER BY name LIMIT 60")
    return _g(groups.handle_utterance, db, owner, body.text, roster, body.lang)


# --------------------------------------------------------------------------- Shared Device Mode

class DeviceIn(BaseModel):
    name: str = "Shared tablet"
    class_id: str | None = None
    mode: str = "shared"


class SwitchIn(BaseModel):
    student_id: str | None = None
    name: str | None = None
    text: str | None = None


@router.post("/api/school/devices")
def device_register(body: DeviceIn):
    return devices.register(db, body.name, body.class_id, body.mode)


@router.get("/api/school/devices/{device_id}")
def device_get(device_id: str):
    return _g(devices.get, db, device_id)


@router.post("/api/school/devices/{device_id}/switch")
def device_switch(device_id: str, body: SwitchIn):
    """'Main Diya hoon' / 'ab Kabir ki baari' / 'next student': close one student's session, open the next one's."""
    return _g(devices.switch, db, device_id, body.student_id, body.name, body.text)


# --------------------------------------------------------------------------- Offline Mode

class SyncIn(BaseModel):
    responses: list[dict]


@router.get("/api/offline/pack")
def offline_pack(student_id: str | None = None, class_id: str | None = None, concepts: str = "", per_concept: int = 12):
    if not student_id and not class_id:
        raise HTTPException(400, "give student_id or class_id")
    cids = [c for c in concepts.split(",") if c]
    return _g(offline.pack, db, student_id, class_id, cids or None, max(3, min(per_concept, 30)))


@router.get("/api/offline/image")
def offline_image(path: str, w: int = 800):
    """Compressed JPEG of a slide/page image, for low-data downloads."""
    return Response(_g(offline.compressed_image, path, max(200, min(w, 1600))), media_type="image/jpeg",
                    headers={"Cache-Control": "public, max-age=604800"})


@router.post("/api/offline/sync")
def offline_sync(body: SyncIn):
    return offline.sync(db, body.responses[:2000])


# --------------------------------------------------------------------------- Basic Phone Mode (IVR)

class SimIn(BaseModel):
    call_id: str | None = None
    digits: str | None = None
    speech: str | None = None
    caller: str | None = None


@router.post("/api/ivr/sim")
def ivr_sim(body: SimIn):
    """The phone flow as JSON, for the in-app phone simulator (no phone line needed)."""
    call = body.call_id or f"sim-{uuid.uuid4().hex[:8]}"
    return {"call_id": call, **ivr.step(db, call, body.digits, body.speech, body.caller)}


@router.post("/api/ivr/twilio")
async def ivr_twilio(request: Request):
    """Telephony webhook (Twilio-compatible TwiML). Point the phone number's voice webhook here (POST)."""
    form = await request.form()
    s = ivr.step(db, str(form.get("CallSid") or uuid.uuid4().hex), form.get("Digits"), form.get("SpeechResult"), form.get("From"))
    return Response(ivr.twiml(s, str(request.url)), media_type="application/xml")


@router.post("/api/ivr/parent/sim")
def ivr_parent_sim(body: SimIn):
    """The parents' phone line as JSON, for the in-app phone simulator."""
    from . import ivr_parent

    call = body.call_id or f"psim-{uuid.uuid4().hex[:8]}"
    return {"call_id": call, **ivr_parent.step(db, call, body.digits, body.speech, body.caller)}


@router.post("/api/ivr/parent/twilio")
async def ivr_parent_twilio(request: Request):
    """Telephony webhook for the parents' line (Twilio-compatible TwiML)."""
    from . import ivr_parent

    form = await request.form()
    s = ivr_parent.step(db, str(form.get("CallSid") or uuid.uuid4().hex), form.get("Digits"), form.get("SpeechResult"), form.get("From"))
    return Response(ivr.twiml(s, str(request.url)), media_type="application/xml")


@router.get("/api/ivr/codes/{class_id}")
def ivr_codes(class_id: str):
    _g(store.get_class, db, class_id)
    return ivr.codes_for_class(db, class_id)


class PhoneIn(BaseModel):
    phone: str


@router.post("/api/ivr/students/{student_id}/phone")
def ivr_phone(student_id: str, body: PhoneIn):
    if not db.one("SELECT 1 FROM students WHERE id=?", (student_id,)):
        raise HTTPException(404, "student not found")
    return {"code": ivr.code_for(db, student_id, body.phone)}
