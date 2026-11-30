"""Basic Phone Mode for parents: the Parent Portal over an ordinary phone call (IVR), for families without a smartphone.

    1. the parent calls the school's Pramana parent number;
    2. picks a language (1 Hindi, 2 English);
    3. is recognised by their registered phone number, or types their child's 4-digit school code (the same code the
       child uses on the phone); a code only works for a child who already has this parent linked, or no parent yet;
    4. hears a menu: 1 this week's report, 2 homework, 3 attendance, 4 an activity to do at home, 5 leave a message for
       the teacher (read back, sent only after pressing 1), 9 menu again, 0 end. Speaking works too ("report", "homework");
    5. everything comes from the same records as the app (core/family.py).

Each step is {say, lang, expect, end}, rendered for Twilio-compatible telephony by `ivr.twiml`, or as JSON for the in-app
simulator (/api/ivr/parent/sim).
"""
from __future__ import annotations

import re
import time

from ..agent import messages as MSG, users
from ..core import family as F
from ..db import DB
from ..voice.verbalize import verbalize
from . import ivr


def _key(call_id: str) -> str:
    return f"ivrp:{call_id}"


def _step(say: str, lang: str, expect: dict | None = None, end: bool = False) -> dict:
    return {"say": say, "speak": verbalize(say, lang), "lang": lang, "expect": expect, "end": end}


def _menu(lang: str, name: str | None = None) -> dict:
    hi = lang != "en"
    pre = (f"{name} ke liye. " if hi else f"About {name}. ") if name else ""
    return _step(pre + ("Is hafte ki report ke liye 1. Homework ke liye 2. Haaziri ke liye 3. Ghar par karne wali activity ke liye 4. "
                        "Teacher ke liye message chhodne ke liye 5. Menu dobara sunne ke liye 9. Band karne ke liye 0." if hi else
                        "For this week's report press 1. Homework, 2. Attendance, 3. An activity to do at home, 4. "
                        "To leave a message for the teacher, 5. To hear the menu again, 9. To end, 0."),
                 lang, {"digits": 1, "speech": True})


SPOKEN = (("1", r"report|briefing|hafte|week|summary"), ("2", r"homework|home work|kaam"), ("3", r"attendance|haaziri|haziri|absent|school"),
          ("4", r"ghar|home|activity|madad|help"), ("5", r"message|teacher|sandesh|baat"), ("9", r"menu|phir|again|repeat"),
          ("0", r"band|bye|stop|end|bas|khatam"))


def _choice(digits: str | None, speech: str | None) -> str:
    if digits:
        return digits[:1]
    for d, pat in SPOKEN:
        if re.search(pat, speech or "", re.I):
            return d
    return "9"


def _guardians(db: DB, student_id: str) -> list[str]:
    return [r["parent_id"] for r in db.q("SELECT parent_id FROM guardianships WHERE student_id=?", (student_id,))]


def step(db: DB, call_id: str, digits: str | None = None, speech: str | None = None, caller: str | None = None) -> dict:
    F.ensure(db)
    ivr.ensure(db)
    st = db.get_kv(_key(call_id))
    if not st:
        db.set_kv(_key(call_id), {"stage": "lang", "caller": re.sub(r"\D", "", caller or "")[-10:], "started": time.time()})
        return _step("Namaste! Pramana Bodhi parent line mein swagat hai. Hindi ke liye 1 dabaiye. For English, press 2.", "hinglish",
                     {"digits": 1, "speech": False})
    lang = st.get("lang", "hinglish")
    hi = lang != "en"

    def save(out: dict) -> dict:
        db.set_kv(_key(call_id), st)
        return out

    if st["stage"] == "lang":
        st["lang"] = lang = "en" if (digits or "").startswith("2") else "hinglish"
        hi = lang != "en"
        pid = F.parent_by_phone(db, st["caller"]) if st["caller"] else None
        kids = users.children_of(db, pid) if pid else []
        if pid and len(kids) == 1:
            st.update(parent_id=pid, student_id=kids[0]["id"], stage="menu")
            return save(_menu(lang, kids[0]["name"]))
        if pid and len(kids) > 1:
            st.update(parent_id=pid, stage="pick", kids=[k["id"] for k in kids])
            opts = " ".join((f"{k['name']} ke liye {i + 1}." if hi else f"For {k['name']}, press {i + 1}.") for i, k in enumerate(kids[:8]))
            return save(_step(opts, lang, {"digits": 1, "speech": False}))
        st["stage"] = "code"
        return save(_step("Apne bachche ka 4 ank ka school code dabaiye." if hi else "Please type your child's 4-digit school code.", lang,
                          {"digits": 4, "speech": False}))
    if st["stage"] == "pick":
        i = int((digits or "1")[:1] or 1) - 1
        kids = st.get("kids", [])
        st.update(student_id=kids[max(0, min(i, len(kids) - 1))], stage="menu")
        name = (db.one("SELECT name FROM students WHERE id=?", (st["student_id"],)) or {}).get("name")
        return save(_menu(lang, name))
    if st["stage"] == "code":
        from .. import auth                       # a phone caller cannot try codes endlessly across calls either
        try:
            auth.rate_limit(f"ivrp-code:{st.get('caller') or call_id}", 12, 3600)
        except Exception:
            db.set_kv(_key(call_id), None)
            return _step("Bahut zyada koshish ho gayi. Kripya baad mein call kijiye." if hi else "Too many attempts. Please call again later.",
                         lang, end=True)
        row = db.one("SELECT student_id FROM school_phone_codes WHERE code=?", ((digits or "").strip("#")[:4],))
        if not row:
            st["tries"] = st.get("tries", 0) + 1
            if st["tries"] >= 3:
                db.set_kv(_key(call_id), None)
                return _step("Code nahi mila. Kripya class teacher se bachche ka code poochiye. Dhanyavaad." if hi else
                             "That code was not found. Please ask the class teacher for your child's code. Goodbye.", lang, end=True)
            return save(_step("Yeh code nahi mila. Phir se dabaiye." if hi else "I couldn't find that code. Please try again.", lang,
                              {"digits": 4, "speech": False}))
        sid = row["student_id"]
        name = db.one("SELECT name FROM students WHERE id=?", (sid,))["name"]
        g = _guardians(db, sid)
        if not g:                                       # first parent for this child: a profile is made for them
            pid = users.create(db, f"Parent of {name}", "parent", lang, [sid])["id"]
        else:
            pid = g[0]
        if st["caller"] and len(g) <= 1:
            F.set_phone(db, pid, st["caller"])            # recognised next time (only when it is clear whose phone it is)
        st.update(parent_id=pid, student_id=sid, stage="menu")
        return save(_menu(lang, name))
    if st["stage"] == "menu":
        c = _choice(digits, speech)
        sid = st["student_id"]
        flang = "en" if lang == "en" else "hinglish"
        after = " Menu ke liye 9, band karne ke liye 0." if hi else " Press 9 for the menu, or 0 to end."
        if c == "0":
            db.set_kv(_key(call_id), None)
            return _step("Dhanyavaad! Apne bachche ke saath ghar par thoda samay zaroor bitaiye. Namaste." if hi else
                         "Thank you! A little time together at home makes a big difference. Goodbye.", lang, end=True)
        if c == "1":
            return save(_step(F.briefing(db, sid, flang)["say"] + after, lang, {"digits": 1, "speech": True}))
        if c == "2":
            return save(_step(F.homework(db, sid, flang)["say"] + after, lang, {"digits": 1, "speech": True}))
        if c == "3":
            return save(_step(F.attendance(db, sid, flang)["say"] + after, lang, {"digits": 1, "speech": True}))
        if c == "4":
            h = F.home_learning(db, sid, flang)
            card = h["cards"][0]
            return save(_step(f"{card['concept']}: {card['simple']} {card['activities'][0]}" + after, lang, {"digits": 1, "speech": True}))
        if c == "5":
            st["stage"] = "record"
            return save(_step("Beep ke baad apna message boliye, phir ruk jaiye." if hi else "After the beep, say your message, then pause.", lang,
                              {"digits": None, "speech": True}))
        return save(_menu(lang))
    if st["stage"] == "record":
        text = (speech or "").strip()
        if not text:
            return save(_step("Message sunai nahi diya. Phir se boliye." if hi else "I didn't hear a message. Please say it again.", lang,
                              {"digits": None, "speech": True}))
        st.update(stage="confirm_msg", draft=text)
        return save(_step((f"Aapka message: {text}. Bhejne ke liye 1, dobara bolne ke liye 2, rehne dene ke liye 0." if hi else
                           f"Your message: {text}. Press 1 to send, 2 to say it again, or 0 to cancel."), lang, {"digits": 1, "speech": False}))
    if st["stage"] == "confirm_msg":
        d = (digits or "")[:1]
        if d == "1":
            MSG.send(db, student_id=st["student_id"], parent_id=st["parent_id"], direction="to_teacher", text=st["draft"], lang=lang)
            st.update(stage="menu", draft=None)
            return save(_step(("Message teacher ko bhej diya. " if hi else "Your message has been sent to the teacher. ") +
                              ("Menu ke liye 9, band karne ke liye 0." if hi else "Press 9 for the menu, or 0 to end."), lang, {"digits": 1, "speech": True}))
        if d == "2":
            st["stage"] = "record"
            return save(_step("Theek hai, phir se boliye." if hi else "Okay, say it again.", lang, {"digits": None, "speech": True}))
        st.update(stage="menu", draft=None)
        return save(_menu(lang))
    db.set_kv(_key(call_id), None)
    return _step("Dhanyavaad." if hi else "Thank you. Goodbye.", lang, end=True)
