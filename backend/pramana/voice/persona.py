"""Teacher voice personas: the class hears its own teacher, not a stock bot voice.

A persona belongs to one teacher and one subject ("Sunita ma'am, maths"). It has:

* a **voice**: a Gnani voice-clone embedding made from the teacher's own recording (model `vachana-vc-v1`,
  5-30 s of clean speech, see `gnani.clone_embedding`), or, until one exists or without a Gnani key, a stand-in
  Timbre v3.0 voice with the teacher's preferred speed;
* **phrases**: the teacher's own words ("Shabaash mere sher!", "Dimaag lagao beta", "Chalo, chai break ke baad")
  tagged with the moment they belong to (greeting, praise, encourage, hint, goodbye or any). Code, not a model,
  places them into Guru's replies, so the number-lock and the no-answer-leak checks are untouched: a phrase may
  not contain digits, and it is only ever added around a reply, never inside it.

Recording is consent-first: the first line the teacher reads is a consent statement in their own voice, and the
persona keeps its text and time. Students always see that the voice is an AI version of their teacher. A teacher
can delete the voice by voice ("meri awaaz hata do"); the recording and the embedding are deleted with it.
"""
from __future__ import annotations

import io
import json
import random
import re
import time
import uuid
import wave
from pathlib import Path

import numpy as np

from .. import config
from ..db import DB
from ..speech.acoustics import frame_rms, read_wav as _read_wav

SCHEMA = """
CREATE TABLE IF NOT EXISTS voice_personas(
  id TEXT PRIMARY KEY, teacher_id TEXT, name TEXT, subject TEXT, base_voice TEXT, speed REAL DEFAULT 1.0,
  embedding TEXT, sample_secs REAL DEFAULT 0, consent_text TEXT, consent_at REAL, status TEXT DEFAULT 'stand_in',
  active INTEGER DEFAULT 0, created_at REAL, meta TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS voice_phrases(
  id INTEGER PRIMARY KEY AUTOINCREMENT, persona_id TEXT, text TEXT, moment TEXT, lang TEXT, created_at REAL);
CREATE INDEX IF NOT EXISTS voice_phrases_p ON voice_phrases(persona_id);
"""

SUBJECTS = ("maths", "science", "english", "hindi", "social science", "general")
MOMENTS = ("greeting", "praise", "encourage", "hint", "goodbye", "any")
TIMBRE_VOICES = ("Shivani", "Avinash")          # stand-ins; every Timbre v3.0 voice speaks all 10 languages
TIMBRE_SPEEDS = (0.8, 1.0, 1.2)                  # the only speeds Timbre v3.0 accepts
MIN_CLONE_SECS, MAX_CLONE_SECS = 8.0, 30.0       # Gnani needs 5-30 s; 8 s keeps a margin for trimmed silence
VOICES_DIR = config.DATA / "voices"

# How often a phrase of each moment is used when that moment comes up. Greetings and goodbyes every time;
# praise often but not on every answer, so it stays special; "any" phrases are the occasional catchphrase.
CHANCE = {"greeting": 1.0, "goodbye": 1.0, "praise": 0.6, "encourage": 0.55, "hint": 0.5, "any": 0.2}


def ensure(db: DB) -> None:
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()


def consent_script(teacher: str, subject: str, lang: str = "hinglish") -> list[str]:
    """Lines the teacher reads aloud. The first is the consent statement; together they make ~25 s of speech
    with numbers, questions and praise, so the clone learns how the teacher sounds when actually teaching."""
    if lang == "en":
        return [
            f"I am {teacher}, and I agree to let Pramana Bodhi make an AI version of my voice, only to teach my own students.",
            f"Good morning, children! Today in {subject} we will learn something new together.",
            "Look carefully. If three out of four slices are eaten, how much of the pizza is gone?",
            "Excellent! That is exactly right. Don't worry if you make a mistake, we will try again together.",
        ]
    return [
        f"Main {teacher}, apni marzi se Pramana Bodhi ko apni awaaz ka AI version banane ki anumati deti hoon, sirf apne bachchon ko padhane ke liye.",
        f"Good morning bachchon! Aaj {subject} mein hum saath mein kuch naya seekhenge.",
        "Dhyaan se dekho. Agar chaar mein se teen tukde kha liye, toh pizza ka kitna hissa khatam hua?",
        "Bahut badhiya! Bilkul sahi jawab. Galti ho jaaye toh ghabrana nahi, hum phir se saath mein karenge.",
    ]


# --------------------------------------------------------------------------- personas

def _row(db: DB, r: dict | None) -> dict | None:
    if not r:
        return None
    r = dict(r)
    r["has_clone"] = bool(r.pop("embedding", None))
    r["meta"] = json.loads(r.get("meta") or "{}")
    r["phrases"] = db.q("SELECT id, text, moment, lang FROM voice_phrases WHERE persona_id=? ORDER BY id", (r["id"],))
    t = db.one("SELECT name FROM users WHERE id=?", (r["teacher_id"],))
    r["teacher"] = t["name"] if t else None
    return r


def get(db: DB, persona_id: str) -> dict | None:
    ensure(db)
    return _row(db, db.one("SELECT * FROM voice_personas WHERE id=?", (persona_id,)))


def of_teacher(db: DB, teacher_id: str) -> list[dict]:
    ensure(db)
    return [_row(db, r) for r in db.q("SELECT * FROM voice_personas WHERE teacher_id=? ORDER BY created_at", (teacher_id,))]


def find(db: DB, teacher_id: str, subject: str | None = None) -> dict | None:
    """The teacher's persona for a subject, else their most recent one."""
    ps = of_teacher(db, teacher_id)
    if subject:
        for p in ps:
            if p["subject"] == subject:
                return p
    return ps[-1] if ps and not subject else None


def create(db: DB, teacher_id: str, subject: str = "maths", name: str | None = None, base_voice: str | None = None) -> dict:
    ensure(db)
    t = db.one("SELECT name, language FROM users WHERE id=? AND role='teacher'", (teacher_id,))
    if not t:
        raise KeyError(teacher_id)
    subject = normalise_subject(subject)
    existing = find(db, teacher_id, subject)
    if existing:
        return existing
    pid = f"v-{uuid.uuid4().hex[:8]}"
    db.x("INSERT INTO voice_personas(id, teacher_id, name, subject, base_voice, created_at) VALUES(?,?,?,?,?,?)",
         (pid, teacher_id, name or f"{t['name']} ({subject})", subject, base_voice or TIMBRE_VOICES[0], time.time()))
    if not db.one("SELECT 1 FROM voice_personas WHERE subject=? AND active=1", (subject,)):
        activate(db, pid)                      # the first voice for a subject is used straight away
    return get(db, pid)


def normalise_subject(s: str | None) -> str:
    low = (s or "maths").lower().strip()
    aliases = {"math": "maths", "mathematics": "maths", "ganit": "maths", "गणित": "maths", "vigyan": "science",
               "विज्ञान": "science", "angrezi": "english", "अंग्रेज़ी": "english", "अंग्रेजी": "english", "हिंदी": "hindi",
               "sst": "social science", "samajik": "social science"}
    low = aliases.get(low, low)
    return low if low in SUBJECTS else "general"


def update(db: DB, persona_id: str, *, speed: float | None = None, base_voice: str | None = None, name: str | None = None) -> dict:
    ensure(db)
    if speed is not None:
        db.x("UPDATE voice_personas SET speed=? WHERE id=?", (snap_speed(speed), persona_id))
    if base_voice:
        if base_voice not in TIMBRE_VOICES:
            raise ValueError(f"voice must be one of {', '.join(TIMBRE_VOICES)}")
        db.x("UPDATE voice_personas SET base_voice=? WHERE id=?", (base_voice, persona_id))
    if name:
        db.x("UPDATE voice_personas SET name=? WHERE id=?", (name.strip()[:60], persona_id))
    return get(db, persona_id)


def activate(db: DB, persona_id: str) -> dict:
    """Make this the voice students hear for its subject."""
    p = get(db, persona_id)
    if not p:
        raise KeyError(persona_id)
    db.x("UPDATE voice_personas SET active=0 WHERE subject=?", (p["subject"],))
    db.x("UPDATE voice_personas SET active=1 WHERE id=?", (persona_id,))
    return get(db, persona_id)


def delete(db: DB, persona_id: str) -> None:
    """Remove the voice, its recording and its phrases. Nothing of the teacher's voice is kept."""
    ensure(db)
    db.x("DELETE FROM voice_phrases WHERE persona_id=?", (persona_id,))
    db.x("DELETE FROM voice_personas WHERE id=?", (persona_id,))
    for f in VOICES_DIR.glob(f"{persona_id}*"):
        f.unlink(missing_ok=True)


def active_for(db: DB, subject: str = "maths") -> dict | None:
    ensure(db)
    r = db.one("SELECT * FROM voice_personas WHERE subject=? AND active=1", (normalise_subject(subject),))
    return _row(db, r)


def embedding(db: DB, persona_id: str) -> dict | None:
    r = db.one("SELECT embedding FROM voice_personas WHERE id=?", (persona_id,))
    return json.loads(r["embedding"]) if r and r["embedding"] else None


def snap_speed(x: float) -> float:
    return min(TIMBRE_SPEEDS, key=lambda s: abs(s - float(x)))


def public(p: dict | None) -> dict | None:
    """What a student's screen may show about the voice speaking to them."""
    if not p:
        return None
    label = (f"{p['teacher']}'s voice (AI)" if p["has_clone"] else f"Stand-in voice for {p['teacher']}")
    return {"persona_id": p["id"], "teacher": p["teacher"], "subject": p["subject"], "cloned": p["has_clone"], "label": label}


# --------------------------------------------------------------------------- phrases

def phrase_lang(text: str) -> str:
    if re.search(r"[ऀ-ॿ]", text):
        return "hi"
    if re.search(r"\b(beta|bachch|shabaash|shabash|chalo|accha|achha|bahut|badhiya|hai|hain|karo|nahi|mere|dimaag|"
                 r"samjhe|dekho|bilkul|ji|yaar)\b", text.lower()):
        return "hinglish"
    return "en"


def clean_phrase(text: str) -> str:
    """A phrase as it will be spoken. Rejects what could break the lesson's guarantees."""
    t = re.sub(r"\s+", " ", (text or "").strip().strip('"\'“”‘’')).strip()
    if not t:
        raise ValueError("The phrase is empty.")
    if re.search(r"[\d०-९]", t):
        raise ValueError("Phrases can't contain numbers: Guru only says numbers it has computed.")
    if len(t) > 140:
        raise ValueError("Keep a phrase under 140 characters so it stays a quick, lively line.")
    if re.search(r"[<>*#_`{}\[\]]", t):
        raise ValueError("Phrases are spoken, so they can't contain symbols like < > * #.")
    return t


def add_phrase(db: DB, persona_id: str, text: str, moment: str = "any") -> dict:
    ensure(db)
    if not get(db, persona_id):
        raise KeyError(persona_id)
    t = clean_phrase(text)
    moment = moment if moment in MOMENTS else "any"
    dup = db.one("SELECT id FROM voice_phrases WHERE persona_id=? AND lower(text)=lower(?)", (persona_id, t))
    if dup:
        db.x("UPDATE voice_phrases SET moment=? WHERE id=?", (moment, dup["id"]))
        pid = dup["id"]
    else:
        pid = db.x("INSERT INTO voice_phrases(persona_id, text, moment, lang, created_at) VALUES(?,?,?,?,?)",
                   (persona_id, t, moment, phrase_lang(t), time.time()))
    return {"id": pid, "text": t, "moment": moment, "lang": phrase_lang(t)}


def remove_phrase(db: DB, persona_id: str, phrase: str | int) -> dict | None:
    """Remove by id or by (fuzzy) text as heard: "woh 'shabaash sher' wala hata do"."""
    import difflib

    ensure(db)
    rows = db.q("SELECT id, text, moment FROM voice_phrases WHERE persona_id=?", (persona_id,))
    hit = None
    if isinstance(phrase, int) or str(phrase).isdigit():
        hit = next((r for r in rows if r["id"] == int(phrase)), None)
    else:
        low = str(phrase).lower().strip()
        hit = next((r for r in rows if low and (low in r["text"].lower() or r["text"].lower() in low)), None)
        if not hit:
            close = difflib.get_close_matches(low, [r["text"].lower() for r in rows], n=1, cutoff=0.5)
            hit = next((r for r in rows if close and r["text"].lower() == close[0]), None)
    if hit:
        db.x("DELETE FROM voice_phrases WHERE id=?", (hit["id"],))
    return hit


def moment_of(reply: dict) -> str | None:
    """Which teaching moment a lesson reply is: the place a teacher's own phrase fits."""
    ev = reply.get("evidence") or {}
    move = (reply.get("move") or {}).get("action")
    say = reply.get("say") or ""
    if reply.get("greeting"):
        return "greeting"
    if move == "stop" or reply.get("phase") == "done" and not ev:
        return "goodbye"
    if ev.get("kind") == "correct" or move == "advance":
        return "praise"
    if move in ("remediate", "probe", "scaffold", "recheck_arithmetic", "show_solution") or ev.get("kind") in (
            "misconception", "unexplained", "slip", "dont_know"):
        return "encourage"
    if say.startswith("Hint"):
        return "hint"
    return None


def flavour(say: str, moment: str | None, phrases: list[dict], lang: str, seed: str, last: str | None = None) -> tuple[str, str | None]:
    """Add one of the teacher's phrases to `say` for this moment. -> (new say, phrase used or None).

    Deterministic for a given seed, so a replay sounds the same. Devanagari phrases are kept out of English
    lessons; the last phrase used is not repeated straight away.
    """
    if not moment or not phrases or not say:
        return say, None
    rng = random.Random(seed)
    pool = [p for p in phrases if p["moment"] == moment] or []
    use_any = not pool or rng.random() < 0.3
    if use_any:
        pool = pool + [p for p in phrases if p["moment"] == "any"]
    pool = [p for p in pool if not (lang == "en" and p["lang"] == "hi") and p["text"] != last] or \
        [p for p in pool if not (lang == "en" and p["lang"] == "hi")]
    if not pool:
        return say, None
    chance = CHANCE[moment] if any(p["moment"] == moment for p in pool) else CHANCE["any"]
    if rng.random() > chance:
        return say, None
    p = rng.choice(pool)
    text = p["text"] if re.search(r"[.!?।,]$", p["text"]) else p["text"] + ("!" if moment in ("praise", "greeting") else ".")
    if moment == "goodbye":
        return f"{say.rstrip()} {text}", p["text"]
    return f"{text} {say.lstrip()}", p["text"]


# --------------------------------------------------------------------------- recording

def _write_wav(x: np.ndarray, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def sample_quality(x: np.ndarray, rate: int) -> dict:
    """Is this take good enough to clone from? Speech length, background noise and clipping."""
    rms = frame_rms(x, rate)
    if not len(rms):
        return {"ok": False, "reason": "empty", "voiced_secs": 0.0}
    floor = float(np.percentile(rms, 10)) + 1e-5
    loud = float(np.percentile(rms, 90))
    voiced = float((rms > max(floor * 3, 0.01)).mean() * len(x) / rate)
    snr_db = 20 * np.log10(loud / floor)
    clipped = float((np.abs(x) > 0.985).mean())
    reason = None
    if loud < 0.02:
        reason = "too_quiet"
    elif snr_db < 15:
        reason = "noisy"
    elif voiced < 1.5:
        reason = "too_short"
    elif clipped > 0.01:
        reason = "too_loud"
    return {"ok": reason is None, "reason": reason, "voiced_secs": round(voiced, 1), "snr_db": round(float(snr_db), 1),
            "clipped": round(clipped, 4)}


QUALITY_SAY = {
    "too_short": ("I heard only a little. Please read the whole line.", "Thoda hi sunai diya. Poori line padhiye."),
    "noisy": ("There is a lot of background noise. Could you move somewhere quieter and read it again?",
              "Peeche shor bahut hai. Thodi shaant jagah se ek baar phir padhiye."),
    "too_loud": ("That was a little too loud. Hold the phone a bit further away and read it again.",
                 "Awaaz thodi zyada tez thi. Phone thoda door rakhkar phir se padhiye."),
    "too_quiet": ("That was very soft. Please speak a little louder.", "Awaaz bahut dheemi thi. Thoda zor se boliye."),
    "empty": ("I didn't hear anything. Please read the line.", "Kuch sunai nahi diya. Line padhiye."),
}


def _trim(x: np.ndarray, rate: int) -> np.ndarray:
    hop = int(rate * 0.02)
    rms = frame_rms(x, rate)
    if not len(rms):
        return x
    on = np.where(rms > max(float(np.percentile(rms, 10)) * 3, 0.01))[0]
    if not len(on):
        return x
    return x[max(0, on[0] * hop - hop * 5): min(len(x), (on[-1] + 6) * hop)]


def add_take(db: DB, persona_id: str, line: int, wav: bytes) -> dict:
    """Store one read line. -> {ok, quality, line, lines, total_secs, ready_to_clone}."""
    p = get(db, persona_id)
    if not p:
        raise KeyError(persona_id)
    x, rate = _read_wav(wav)
    q = sample_quality(x, rate)
    meta = p["meta"]
    takes = meta.setdefault("takes", {})
    if q["ok"]:
        VOICES_DIR.mkdir(parents=True, exist_ok=True)
        path = VOICES_DIR / f"{persona_id}-{line}.wav"
        path.write_bytes(_write_wav(_trim(x, rate), rate))
        takes[str(line)] = q["voiced_secs"]
        if line == 0:
            t = db.one("SELECT name, language FROM users WHERE id=?", (p["teacher_id"],)) or {}
            script = consent_script(t.get("name", ""), p["subject"], "en" if t.get("language") == "en" else "hinglish")
            db.x("UPDATE voice_personas SET consent_text=?, consent_at=? WHERE id=?", (script[0], time.time(), persona_id))
    total = round(sum(takes.values()), 1)
    db.x("UPDATE voice_personas SET meta=?, sample_secs=?, status=? WHERE id=?",
         (json.dumps(meta), total, "recording" if not p["has_clone"] else p["status"], persona_id))
    return {"ok": q["ok"], "quality": q, "line": line, "takes": sorted(int(k) for k in takes), "total_secs": total,
            "ready_to_clone": "0" in takes and total >= MIN_CLONE_SECS}


def reference_audio(persona_id: str, max_secs: float = MAX_CLONE_SECS - 1) -> bytes:
    """All takes joined with short gaps, cut to what Gnani accepts."""
    parts, rate = [], 16000
    for f in sorted(VOICES_DIR.glob(f"{persona_id}-*.wav"), key=lambda p: int(p.stem.rsplit("-", 1)[1])):
        x, rate = _read_wav(f.read_bytes())
        parts += [x, np.zeros(int(rate * 0.25), dtype=np.float32)]
    if not parts:
        raise ValueError("No recording yet.")
    x = np.concatenate(parts)[: int(rate * max_secs)]
    return _write_wav(x, rate)


def clone(db: DB, persona_id: str) -> dict:
    """Make the voice clone from the takes. Without a Gnani key the persona stays a stand-in voice."""
    from . import gnani

    p = get(db, persona_id)
    if not p:
        raise KeyError(persona_id)
    if not p["consent_at"]:
        raise ValueError("The consent line has to be recorded first.")
    if p["sample_secs"] < MIN_CLONE_SECS:
        raise ValueError(f"I need at least {int(MIN_CLONE_SECS)} seconds of speech; I have {p['sample_secs']}.")
    if not gnani.available():
        db.x("UPDATE voice_personas SET status='stand_in' WHERE id=?", (persona_id,))
        return {**get(db, persona_id), "cloned_now": False, "why": "no_gnani_key"}
    emb = gnani.clone_embedding(reference_audio(persona_id))
    db.x("UPDATE voice_personas SET embedding=?, status='ready' WHERE id=?", (json.dumps(emb), persona_id))
    return {**get(db, persona_id), "cloned_now": True}


def voice_params(db: DB, persona_id: str | None) -> dict:
    """What `gnani.synthesize` needs to speak as this persona."""
    if not persona_id:
        return {}
    p = db.one("SELECT base_voice, speed, embedding FROM voice_personas WHERE id=?", (persona_id,))
    if not p:
        return {}
    return {"voice": p["base_voice"], "speed": p["speed"] or 1.0,
            "speaker_embedding": json.loads(p["embedding"]) if p["embedding"] else None}


def sample_path(persona_id: str) -> Path | None:
    f = VOICES_DIR / f"{persona_id}-0.wav"
    return f if f.exists() else None
