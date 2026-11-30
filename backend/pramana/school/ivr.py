"""Basic Phone Mode: learning over an ordinary phone call (IVR), for families without a smartphone.

    1. the student calls the school's Pramana number;
    2. picks a language (1 Hindi, 2 English);
    3. is recognised by their phone number, or types their 4-digit student code;
    4. hears a short question (a checked problem chosen by their learner model);
    5. answers on the keypad (a fraction like 3/4 is 3 * 4 #) or by speaking;
    6. hears whether it was right, and if not, the explanation for the exact mistake they made;
    7. everything is saved to their own profile, like a lesson in the app.

The engine is provider-neutral: each step is {say, lang, expect, end}. `twiml()` renders it for Twilio-compatible
telephony webhooks (Twilio, and providers that accept TwiML); `/api/ivr/sim` returns it as JSON for the in-app phone
simulator, so the flow can be used and tested without a phone line.
"""
from __future__ import annotations

import random
import re
import time
from xml.sax.saxutils import escape

from ..db import DB
from ..guru import attempts, curriculum, memory, misconceptions as M, problems as P
from ..guru.diagnosis import classify
from ..guru.spoken import fmt
from ..service import load_model, save_updates, today
from ..voice.verbalize import verbalize
from . import store

SCHEMA = """
CREATE TABLE IF NOT EXISTS school_phone_codes(student_id TEXT PRIMARY KEY, code TEXT UNIQUE, phone TEXT);
"""
VOICES = {"en": ("en-IN", "Polly.Raveena"), "hinglish": ("hi-IN", "Polly.Aditi")}


def ensure(db: DB) -> None:
    store.ensure(db)
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()


def code_for(db: DB, student_id: str, phone: str | None = None) -> str:
    """Each student gets a 4-digit phone code (and optionally a registered phone number)."""
    ensure(db)
    row = db.one("SELECT code FROM school_phone_codes WHERE student_id=?", (student_id,))
    if row:
        if phone:
            db.x("UPDATE school_phone_codes SET phone=? WHERE student_id=?", (_norm(phone), student_id))
        return row["code"]
    rng = random.Random(student_id)
    for _ in range(200):
        code = f"{rng.randint(1000, 9999)}"
        if not db.one("SELECT 1 FROM school_phone_codes WHERE code=?", (code,)):
            db.x("INSERT INTO school_phone_codes(student_id, code, phone) VALUES(?,?,?)", (student_id, code, _norm(phone) if phone else None))
            return code
    raise RuntimeError("no free phone code")


def codes_for_class(db: DB, class_id: str) -> list[dict]:
    return [{"student_id": s["id"], "name": s["name"], "code": code_for(db, s["id"])} for s in store.roster(db, class_id)]


def _norm(phone: str) -> str:
    d = re.sub(r"\D", "", phone or "")
    return d[-10:]


def _key(call_id: str) -> str:
    return f"ivr:call:{call_id}"


def _step(say: str, lang: str, expect: dict | None = None, end: bool = False) -> dict:
    return {"say": say, "speak": verbalize(say, lang), "lang": lang, "expect": expect, "end": end}


def _keypad_answer(digits: str) -> str:
    """'3*4' -> '3/4' (star is the fraction bar), '25' -> '25', '1*2*3' -> '1 2/3' is not supported: use the first star."""
    d = (digits or "").strip("#")
    if "*" in d:
        a, _, b = d.partition("*")
        return f"{a}/{b.replace('*', '')}" if a and b else a or b
    return d


def _ask(db: DB, st: dict) -> dict:
    sid = st["student_id"]
    model = load_model(db, sid, curriculum.graph())
    concept = st.get("concept") or model.select([c for c in curriculum.graph().ids if c != "m-arith"], today())
    pr = P.make(concept, max(1, min(2, model.pick_difficulty(concept, "numeric", today()))), "neutral", st["lang"],
                random.Random(f"{sid}:{st.get('asked', 0)}"))
    st.update(concept=concept, problem=pr.to_dict(), stage="answer", asked=st.get("asked", 0) + 1)
    hi = st["lang"] != "en"
    how = (" Jawab keypad par dabaiye aur phir hash. 3 by 4 jaise fraction ke liye 3, star, 4, hash. Ya bol kar bataiye."
           if hi else " Type the answer and press hash. For a fraction like 3 by 4, press 3, star, 4, hash. Or say the answer.")
    return _step(("Sawaal: " if hi else "Question: ") + pr.text + (how if st["asked"] <= 2 else ""), st["lang"],
                 {"digits": None, "finish": "#", "speech": True})


def step(db: DB, call_id: str, digits: str | None = None, speech: str | None = None, caller: str | None = None) -> dict:
    """Advance one call by one input. A new call_id starts at the language menu."""
    ensure(db)
    st = db.get_kv(_key(call_id))
    if not st:
        st = {"stage": "lang", "caller": _norm(caller or ""), "started": time.time()}
        db.set_kv(_key(call_id), st)
        return _step("Namaste! Pramana Bodhi mein swagat hai. Hindi ke liye 1 dabaiye. For English, press 2.", "hinglish",
                     {"digits": 1, "speech": False})
    lang = st.get("lang", "hinglish")
    hi = lang != "en"
    if st["stage"] == "lang":
        st["lang"] = lang = "en" if (digits or "").startswith("2") else "hinglish"
        hi = lang != "en"
        row = db.one("SELECT student_id FROM school_phone_codes WHERE phone=?", (st["caller"],)) if st["caller"] else None
        if row:
            st["student_id"] = row["student_id"]
            name = db.one("SELECT name FROM students WHERE id=?", (row["student_id"],))["name"]
            out = _ask(db, st)
            out["say"] = (f"Namaste {name}! Chaliye shuru karte hain. " if hi else f"Hello {name}! Let's begin. ") + out["say"]
            out["speak"] = verbalize(out["say"], lang)
        else:
            st["stage"] = "code"
            out = _step("Apna 4 ank ka student code dabaiye." if hi else "Please type your 4-digit student code.", lang, {"digits": 4, "speech": False})
        db.set_kv(_key(call_id), st)
        return out
    if st["stage"] == "code":
        row = db.one("SELECT student_id FROM school_phone_codes WHERE code=?", ((digits or "").strip("#")[:4],))
        if not row:
            st["tries"] = st.get("tries", 0) + 1
            db.set_kv(_key(call_id), st)
            if st["tries"] >= 3:
                db.set_kv(_key(call_id), None)
                return _step("Code nahi mila. Apne teacher se code poochiye. Dhanyavaad." if hi else "That code was not found. Please ask your teacher. Goodbye.", lang, end=True)
            return _step("Yeh code nahi mila. Phir se dabaiye." if hi else "I couldn't find that code. Please try again.", lang, {"digits": 4, "speech": False})
        st["student_id"] = row["student_id"]
        if st["caller"]:
            db.x("UPDATE school_phone_codes SET phone=? WHERE student_id=? AND phone IS NULL", (st["caller"], row["student_id"]))
        name = db.one("SELECT name FROM students WHERE id=?", (row["student_id"],))["name"]
        out = _ask(db, st)
        out["say"] = (f"Namaste {name}! " if hi else f"Hello {name}! ") + out["say"]
        out["speak"] = verbalize(out["say"], lang)
        db.set_kv(_key(call_id), st)
        return out
    if st["stage"] == "answer":
        pr = P.Problem.from_dict(st["problem"])
        text = speech or _keypad_answer(digits or "")
        ev = classify(pr, text)
        if ev.kind in ("no_number", "speech", "unclear_audio"):
            return _step(("Samajh nahi aaya. " if hi else "Sorry, I didn't get that. ") + pr.text, lang, {"digits": None, "finish": "#", "speech": True})
        sid = st["student_id"]
        diag = memory.load_diagnoser(db, sid)
        diag.update(pr, ev, text)
        memory.save_diagnoser(db, sid, diag)
        attempts.record(db, sid, pr, ev, "ivr", text, lang)
        model = load_model(db, sid, curriculum.graph())
        sc = 1.0 if ev.kind == "correct" else 0.0
        save_updates(db, sid, model, model.observe(pr.concept, sc, "numeric", pr.difficulty, today(), weight=0.8), "ivr", sc, text)
        if ev.kind == "correct":
            st["right"] = st.get("right", 0) + 1
            fb = "Bilkul sahi! Shabaash." if hi else "Correct! Well done."
        elif ev.matches:
            m = M.BY_ID[ev.matches[0]]
            fb = ("Yeh sahi nahi hai. " if hi else "Not quite. ") + M.remedy(m, pr.params, lang)
        else:
            fb = ("Yeh sahi nahi hai. " if hi else "Not quite. ") + P.solution(pr, lang)
        st["stage"] = "menu"
        st["last_feedback"] = fb
        db.set_kv(_key(call_id), st)
        return _step(fb + (" Agle sawaal ke liye 1, phir se sunne ke liye 2, band karne ke liye 0 dabaiye." if hi else
                           " Press 1 for the next question, 2 to hear that again, or 0 to end."), lang, {"digits": 1, "speech": True})
    if st["stage"] == "menu":
        choice = (digits or "")[:1] or ("0" if re.search(r"\b(bas|band|stop|bye|end)\b", speech or "", re.I) else
                                       "2" if re.search(r"\b(phir|again|repeat|dobara)\b", speech or "", re.I) else "1")
        if choice == "2":
            return _step(st.get("last_feedback", ""), lang, {"digits": 1, "speech": True})
        if choice == "0":
            db.set_kv(_key(call_id), None)
            n, r = st.get("asked", 0), st.get("right", 0)
            return _step((f"Aaj {n} sawaal, {r} sahi. Bahut accha! Phir milte hain." if hi else f"Today: {n} questions, {r} correct. Well done! Goodbye."), lang, end=True)
        out = _ask(db, st)
        db.set_kv(_key(call_id), st)
        return out
    db.set_kv(_key(call_id), None)
    return _step("Dhanyavaad." if hi else "Thank you. Goodbye.", lang, end=True)


def twiml(s: dict, action_url: str) -> str:
    """Render one step as TwiML (Twilio-compatible)."""
    lang_code, voice = VOICES.get(s["lang"], VOICES["hinglish"])
    say = f'<Say language="{lang_code}" voice="{voice}">{escape(s["speak"] or s["say"])}</Say>'
    if s["end"] or not s["expect"]:
        return f'<?xml version="1.0" encoding="UTF-8"?><Response>{say}<Hangup/></Response>'
    e = s["expect"]
    attrs = f'action="{escape(action_url)}" method="POST" timeout="8" language="{lang_code}" input="{"dtmf speech" if e.get("speech") else "dtmf"}"'
    if e.get("digits"):
        attrs += f' numDigits="{e["digits"]}"'
    if e.get("finish"):
        attrs += f' finishOnKey="{e["finish"]}"'
    return (f'<?xml version="1.0" encoding="UTF-8"?><Response><Gather {attrs}>{say}</Gather>'
            f'<Redirect method="POST">{escape(action_url)}</Redirect></Response>')
