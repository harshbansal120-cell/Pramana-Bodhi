"""Speech in and out through Gnani, behind the server so the API key never reaches the browser."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

from .. import config
from ..db import get_db
from ..speech import acoustics
from . import gnani, live, persona, stream
from .verbalize import verbalize

router = APIRouter(prefix="/api/voice", tags=["voice"])
db = get_db()
persona.ensure(db)

TOPICS = {
    "student": "A school student talking to a maths tutor about fractions, percentages and linear equations, "
               "answering questions with numbers, in Hindi, English or Hinglish.",
    "teacher": "A school teacher asking a teaching assistant about their class: students, maths concepts, "
               "misconceptions, practice sets and progress.",
    "parent": "A parent asking about their child's progress in school maths and how to help at home.",
    "signin": "Someone signing in to a school app by saying who they are: student, teacher or parent, and their name.",
}


def _keyterms(role: str, user_id: str | None) -> list[str]:
    """Names Prisma should expect: student names for teachers, children's names for parents, the topic for students."""
    from ..agent import users
    from ..guru import curriculum

    terms = [c["name"] for c in curriculum.CONCEPTS]
    try:
        if role == "teacher":
            terms += [s["name"].replace("(demo)", "").strip() for s in db.q("SELECT name FROM students LIMIT 150")]
        elif role == "parent" and user_id:
            terms += [c["name"] for c in users.children_of(db, user_id)]
        elif role == "student" and user_id:
            u = users.get(db, "student", user_id)
            if u:
                terms.append(u["name"])
    except Exception:
        pass
    return terms


@router.get("/status")
def status():
    return {"provider": live.provider(), "live": {"ready": live.available(), "model": config.GEMINI_LIVE_MODEL},
            "gnani_ready": gnani.available(), "gnani_streaming": gnani.available() and config.GNANI_STREAMING, "stt_model": config.GNANI_STT_MODEL,
            "tts_model": config.GNANI_TTS_MODEL, "voice": config.GNANI_TTS_VOICE, "dual_pass": config.GNANI_DUAL_PASS}


@router.post("/stt")
async def stt(audio: UploadFile = File(...), role: str = Form("student"), user_id: str = Form(""),
              previous_text: str = Form(""), languages: str = Form("hi-IN,en-IN"), dual: str = Form("")):
    """One utterance from the browser's voice-activity detector -> transcript(s)."""
    data = await audio.read()
    if len(data) < 2000:                                  # under ~60 ms of audio: a click, not speech
        return {"text": "", "alternatives": [], "language": None, "provider": "gnani", "skipped": "too_short"}
    feats = _features(data) if role == "student" else None      # acoustic coaching is only for students
    try:
        out = gnani.transcribe(data, filename=audio.filename or "utterance.wav", content_type=audio.content_type or "audio/wav",
                                languages=languages, keyterms=_keyterms(role, user_id), topic=TOPICS.get(role),
                                previous_text=previous_text or None, dual=None if dual == "" else dual == "1")
        return {**out, "features": feats}
    except gnani.GnaniUnavailable as e:
        raise HTTPException(503, str(e))
    except gnani.GnaniError as e:
        raise HTTPException(502, str(e))


def _features(data: bytes) -> dict | None:
    """How the utterance sounds (pace, pauses, intonation, noise); used to coach students' speaking."""
    try:
        return acoustics.features(data)
    except Exception:
        return None


@router.post("/features")
async def features(audio: UploadFile = File(...)):
    """Acoustic features only, for the browser-speech path where the transcript comes from the browser."""
    return {"features": _features(await audio.read())}


class TTSIn(BaseModel):
    text: str
    lang: str = "en"
    style: str | None = None        # e.g. "excited": a Timbre v3.0 inline audio tag
    voice: str | None = None
    persona_id: str | None = None   # speak as a teacher's voice persona (clone, or stand-in voice)
    speed: float | None = None      # the listener's preference: 0.8 slower, 1.2 faster


@router.post("/tts")
def tts(body: TTSIn):
    text = verbalize(body.text, body.lang)[:2000]
    if not text.strip():
        raise HTTPException(400, "nothing to say")
    if body.style and config.GNANI_TTS_TAGS and config.GNANI_TTS_MODEL.startswith("timbre-v3"):
        text = f"<{body.style}> {text}"
    vp = persona.voice_params(db, body.persona_id)
    speed = (body.speed or 1.0) * (vp.get("speed") or 1.0)
    try:
        audio, mime = gnani.synthesize(text, body.lang, voice=body.voice or vp.get("voice"), speed=speed,
                                       speaker_embedding=vp.get("speaker_embedding"))
    except gnani.GnaniUnavailable as e:
        raise HTTPException(503, str(e))
    except gnani.GnaniError as e:
        raise HTTPException(502, str(e))
    return Response(content=audio, media_type=mime, headers={"Cache-Control": "private, max-age=86400"})


# --------------------------------------------------------------------------- Gnani streaming

@router.post("/tts/stream")
def tts_stream(body: TTSIn):
    """Timbre over WebSocket: raw 16-bit PCM at 24 kHz, streamed as it is synthesised (first audio much sooner).
    Teacher voice clones use the REST endpoint; the client falls back to /tts on any error here."""
    if not (gnani.available() and config.GNANI_STREAMING):
        raise HTTPException(503, "Gnani streaming is not configured")
    vp = persona.voice_params(db, body.persona_id)
    if vp.get("speaker_embedding"):
        raise HTTPException(409, "cloned voices use /api/voice/tts")
    text = verbalize(body.text, body.lang)[:2000]
    if not text.strip():
        raise HTTPException(400, "nothing to say")
    if body.style and config.GNANI_TTS_TAGS and config.GNANI_TTS_MODEL.startswith("timbre-v3"):
        text = f"<{body.style}> {text}"
    gen = stream.tts_stream(text, body.lang, voice=body.voice or vp.get("voice"), speed=(body.speed or 1.0) * (vp.get("speed") or 1.0))
    try:
        first = next(gen)                       # fail before headers are sent, so the client can fall back cleanly
    except StopIteration:
        raise HTTPException(502, "Gnani streaming TTS returned no audio")
    except gnani.GnaniError as e:
        raise HTTPException(502, str(e))

    def chunks():
        yield first
        try:
            yield from gen
        except gnani.GnaniError:
            return
    return StreamingResponse(chunks(), media_type="audio/pcm", headers={"X-Sample-Rate": str(stream.STREAM_RATE), "Cache-Control": "no-store"})


@router.websocket("/stt/stream")
async def stt_stream(ws: WebSocket, role: str = "student", user_id: str = "", languages: str = "hi-IN,en-IN", previous_text: str = ""):
    """Prisma over WebSocket: the browser streams 16 kHz PCM frames; transcripts come back per spoken segment."""
    await ws.accept()
    if not gnani.available():
        await ws.send_text(json.dumps({"type": "error", "message": "Gnani is not configured"}))
        await ws.close()
        return
    from websockets.asyncio.client import connect

    headers = stream.stt_headers(languages, _keyterms(role, user_id), TOPICS.get(role), previous_text)
    try:
        upstream = await connect(stream.STT_WS, additional_headers=headers, open_timeout=8, max_size=None)
    except Exception as e:
        await ws.send_text(json.dumps({"type": "error", "message": f"Could not reach Gnani streaming STT: {e}"}))
        await ws.close()
        return

    async def up():
        buf = b""
        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("bytes"):
                    buf += msg["bytes"]
                    while len(buf) >= 1024:          # Prisma wants exactly 1,024-byte frames (512 samples)
                        await upstream.send(buf[:1024])
                        buf = buf[1024:]
                elif msg.get("text"):
                    await upstream.send(msg["text"])     # e.g. {"type": "commit"} or {"type": "update_settings", ...}
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            await upstream.close()

    async def down():
        try:
            async for msg in upstream:
                if isinstance(msg, str):
                    await ws.send_text(msg)
        except Exception:
            pass

    await asyncio.gather(up(), down())
    try:
        await ws.close()
    except RuntimeError:
        pass


class MetricIn(BaseModel):
    provider: str
    kind: str
    ms: float


@router.post("/metrics")
def post_metric(body: MetricIn):
    stream.record(body.provider[:20], body.kind, body.ms)
    return {"ok": True}


@router.get("/metrics")
def get_metrics():
    return stream.summary()


# --------------------------------------------------------------------------- Gemini Live

class LiveTokenIn(BaseModel):
    purpose: str = "agent"          # "agent" (signed in) or "signin"


@router.post("/live/token")
def live_token(body: LiveTokenIn):
    """A single-use ephemeral token for the browser to open its own Gemini Live WebSocket."""
    if not live.available():
        raise HTTPException(503, "Gemini Live needs GEMINI_API_KEY.")
    try:
        return live.create_token(body.purpose)
    except Exception as e:
        raise HTTPException(502, str(e))


# --------------------------------------------------------------------------- teacher voice personas

class PersonaIn(BaseModel):
    teacher_id: str
    subject: str = "maths"
    name: str | None = None
    base_voice: str | None = None


class PersonaPatch(BaseModel):
    speed: float | None = None
    base_voice: str | None = None
    name: str | None = None
    active: bool | None = None


class PhraseIn(BaseModel):
    text: str
    moment: str = "any"


def _p(persona_id: str) -> dict:
    p = persona.get(db, persona_id)
    if not p:
        raise HTTPException(404, "voice not found")
    return p


@router.get("/personas")
def personas(teacher_id: str | None = None):
    persona.ensure(db)
    if teacher_id:
        return persona.of_teacher(db, teacher_id)
    return [persona.get(db, r["id"]) for r in db.q("SELECT id FROM voice_personas ORDER BY created_at")]


@router.get("/personas/options")
def persona_options():
    return {"subjects": persona.SUBJECTS, "moments": persona.MOMENTS, "voices": persona.TIMBRE_VOICES,
            "speeds": persona.TIMBRE_SPEEDS, "min_secs": persona.MIN_CLONE_SECS, "cloning": gnani.available()}


@router.post("/personas")
def create_persona(body: PersonaIn):
    try:
        return persona.create(db, body.teacher_id, body.subject, body.name, body.base_voice)
    except KeyError:
        raise HTTPException(404, "teacher not found")


@router.patch("/personas/{persona_id}")
def patch_persona(persona_id: str, body: PersonaPatch):
    _p(persona_id)
    try:
        persona.update(db, persona_id, speed=body.speed, base_voice=body.base_voice, name=body.name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if body.active:
        persona.activate(db, persona_id)
    return persona.get(db, persona_id)


@router.delete("/personas/{persona_id}")
def delete_persona(persona_id: str):
    _p(persona_id)
    persona.delete(db, persona_id)
    return {"deleted": persona_id}


@router.get("/personas/{persona_id}/script")
def persona_script(persona_id: str):
    p = _p(persona_id)
    t = db.one("SELECT name, language FROM users WHERE id=?", (p["teacher_id"],)) or {}
    return {"lines": persona.consent_script(t.get("name", ""), p["subject"], "en" if t.get("language") == "en" else "hinglish"),
            "takes": sorted(int(k) for k in p["meta"].get("takes", {}))}


@router.post("/personas/{persona_id}/takes")
async def persona_take(persona_id: str, line: int = Form(...), audio: UploadFile = File(...)):
    """One read line of the recording script (WAV from the browser's recorder)."""
    _p(persona_id)
    try:
        return persona.add_take(db, persona_id, line, await audio.read())
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/personas/{persona_id}/clone")
def persona_clone(persona_id: str):
    _p(persona_id)
    try:
        return persona.clone(db, persona_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except gnani.GnaniError as e:
        raise HTTPException(502, str(e))


@router.get("/personas/{persona_id}/sample")
def persona_sample(persona_id: str):
    """The teacher's own consent recording, so they can hear what was captured."""
    f = persona.sample_path(persona_id)
    if not f:
        raise HTTPException(404, "no recording yet")
    return FileResponse(f, media_type="audio/wav")


@router.post("/personas/{persona_id}/phrases")
def add_phrase(persona_id: str, body: PhraseIn):
    _p(persona_id)
    try:
        return persona.add_phrase(db, persona_id, body.text, body.moment)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/personas/{persona_id}/phrases/{phrase_id}")
def delete_phrase(persona_id: str, phrase_id: int):
    _p(persona_id)
    hit = persona.remove_phrase(db, persona_id, phrase_id)
    if not hit:
        raise HTTPException(404, "phrase not found")
    return hit
