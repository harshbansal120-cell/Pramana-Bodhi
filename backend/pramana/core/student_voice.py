"""Student voice commands added in the engineering audit (plugged into core/voice.py next to the Intelligence Core ones).

    thinking_profile  "मैं सोचता कैसे हूँ और कहाँ-कहाँ गलतियाँ करता हूँ?" -> what the evidence shows (with counts), what is only
                      possible, what is still unknown; offers a short diagnostic check when the evidence is thin.
                      Never a personality, intelligence or "learning style" claim.
    start_assessment  "mujhe mock exam dena hai" / "quiz do" / "diagnostic test" -> opens and starts the real workflow
                      (Practice: quiz / mock / diagnostic when a course is loaded; otherwise the maths recovery check or
                      mixed practice on the Journey page), instead of telling the student to go somewhere else.
    reading_help      "mujhe padhna nahi aata" -> read-aloud mode: everything spoken, slower, short sentences, answers by voice.
"""
from __future__ import annotations

import re

from ..db import DB
from . import ledger

ACTIONS = ("thinking_profile", "start_assessment", "reading_help")

PROMPT = """- thinking_profile: asks how they think, what kind of mistakes they make, where they go wrong (about themselves).
- start_assessment: wants to take a quiz, test, mock exam or diagnostic check now; set mode to quiz, mock or diagnostic in `message`.
- reading_help: says they cannot read, find reading hard, or want things read aloud to them."""

ASSESS_RE = re.compile(r"(\b(mock|quiz|test|exam|pariksha|diagnostic)\b.{0,25}\b(do|de|dena|deni|lena|leni|chahiye|start|shuru|karna|karni|karao|"
                       r"karo|lo|le|give|take|want|begin)\b|\b(take|start|give me|want|begin)\b.{0,15}\b(a |the )?(mock|quiz|test|exam|diagnostic)|"
                       r"मॉक|टेस्ट (देना|देनी|लेना|दो|शुरू)|परीक्षा (देनी|देना|दो)|क्विज़|डायग्नोस्टिक)", re.I)
THINK_RE = re.compile(r"(how do i think|how i think|kaise sochta|kaise sochti|सोचता कैसे|सोचती कैसे|कैसे सोचता|कैसे सोचती|"
                      r"where do i (go wrong|make mistakes)|what mistakes do i make|kahan.{0,6}galti|kaha.{0,6}galti|कहाँ.{0,12}गलत|कहां.{0,12}गलत|"
                      r"meri galtiyan|my mistakes|मेरी गलतियाँ|meri soch)", re.I)
READ_RE = re.compile(r"(can'?t read|cannot read|unable to read|reading is hard|padh nahi (sakta|sakti|pata|paati|paate)|padhna nahi aata|"
                     r"padhne mein (dikkat|mushkil)|पढ़ नहीं (सकता|सकती|पाता|पाती)|पढ़ना नहीं आता|पढ़ने में (दिक्कत|मुश्किल)|"
                     r"read (it |this )?(out|aloud|for me|to me)|padh kar sunao|पढ़कर सुनाओ|पढ़ के सुनाओ)", re.I)


def rules_action(role: str, text: str) -> str | None:
    if role != "student":
        return None
    for a, r in (("reading_help", READ_RE), ("thinking_profile", THINK_RE), ("start_assessment", ASSESS_RE)):
        if r.search(text):
            return a
    return None


def _mode(text: str) -> str:
    low = text.lower()
    if re.search(r"mock|मॉक|full (test|exam)|pura (test|paper)|board", low):
        return "mock"
    if re.search(r"diagnos|डायग्नो|jaanch|जाँच|kahan kamzor|where (am i )?weak|check (me|my)", low):
        return "diagnostic"
    return "quiz"


def thinking_profile(db: DB, sid: str, hi: bool) -> dict:
    from ..guru import memory

    stand = [x for x in ledger.standing(db, sid) if x["concept_id"] != "m-arith"]
    shown = [x for x in stand if x["standing"] == "demonstrated"]
    hard = [x for x in stand if x["standing"] == "difficulty"]
    unknown = [x for x in stand if x["standing"] == "not assessed"]
    beliefs = [p for p in memory.profile(db, sid) if p["status"] in ("confirmed", "open") and p["posterior"] >= 0.5]
    confirmed = [p for p in beliefs if p["status"] == "confirmed"]
    possible = [p for p in beliefs if p["status"] != "confirmed"]
    answers = sum(x["evidence"]["demonstrated"] + x["evidence"]["difficulty"] + x["evidence"]["suspected"] for x in stand)
    parts = []
    if hi:
        parts.append("Main sirf tumhare jawabon se bata sakti hoon, tum kaise sochte ho yeh andaaza nahi lagaungi.")
        if shown:
            parts.append(f"Pakka dikha hai ki tumhe aata hai: {', '.join(x['name'].lower() for x in shown[:3])}.")
        if confirmed:
            parts.append(f"Ek galti baar baar dikhi hai, follow-up se jaanch kar: {confirmed[0]['belief'].lower()} ({confirmed[0]['concept'].lower()}).")
        elif hard:
            parts.append(f"Mushkil dikh rahi hai: {', '.join(x['name'].lower() for x in hard[:2])}.")
        if possible:
            parts.append(f"Shayad (abhi pakka nahi): {possible[0]['belief'].lower()}.")
        parts.append(f"{len(unknown)} topic abhi bilkul nahi dekhe, unke baare mein kuch nahi pata." if unknown else "")
    else:
        parts.append("I can only tell you what your answers show; I won't guess how your mind works.")
        if shown:
            parts.append(f"Shown clearly in your answers: you can do {', '.join(x['name'].lower() for x in shown[:3])}.")
        if confirmed:
            parts.append(f"One mistake keeps coming back, checked with follow-up questions: {confirmed[0]['belief'].lower()} ({confirmed[0]['concept'].lower()}).")
        elif hard:
            parts.append(f"Hard for you right now: {', '.join(x['name'].lower() for x in hard[:2])}.")
        if possible:
            parts.append(f"Possibly, not confirmed yet: {possible[0]['belief'].lower()}.")
        parts.append(f"Nothing is known yet about {len(unknown)} topic{'s' if len(unknown) != 1 else ''} you haven't tried." if unknown else "")
    thin = answers < 6
    if thin:
        parts.append("Abhi itne jawab nahi hain ki pakka bata sakun. Ek chhota diagnostic check karein? Boliye: diagnostic test shuru karo." if hi else
                     "There isn't enough evidence yet to say much. Shall we do a short diagnostic check? Say: start a diagnostic test.")
    return {"say": " ".join(p for p in parts if p), "navigate": {"view": "journey"},
            "data": {"evidence": {"demonstrated": [x["name"] for x in shown], "difficulty": [x["name"] for x in hard],
                                  "possible": [p["belief"] for p in possible], "not_assessed": [x["name"] for x in unknown],
                                  "answers": answers, "enough": not thin}}}


def start_assessment(db: DB, sid: str, text: str, hi: bool) -> dict:
    """Start the real workflow. The textbook Practice engine (quiz / mock / diagnostic, verifier-checked questions) needs a
    loaded course; without one, the maths diagnostic is the Intelligence Core recovery check and a quiz is mixed practice."""
    mode = _mode(text)
    has_course = bool(db.one("SELECT 1 FROM concepts LIMIT 1")) if db.one("SELECT name FROM sqlite_master WHERE name='concepts'") else False
    if has_course:
        label = {"quiz": "quiz", "mock": "mock exam", "diagnostic": "diagnostic"}[mode]
        return {"say": (f"Chalo, {label} shuru kar rahi hoon. Practice screen khul raha hai." if hi else
                        f"Starting your {label} now. Opening the Practice screen."),
                "navigate": {"view": "practice", "mode": mode, "autostart": True}, "data": {"assessment": {"mode": mode}}}
    from . import recovery, revision

    if mode == "diagnostic" or mode == "mock":
        chk = recovery.recovery_check(db, sid, lang="hinglish" if hi else "en")
        first = chk["items"][0]["question"] if chk.get("items") else None
        note = ("Mock exam ke liye textbook course load hona chahiye; tab tak maths ka jaanch test karte hain. " if hi else
                "A full mock exam needs a textbook course loaded; meanwhile, here's a maths check test. ") if mode == "mock" else ""
        if not first:
            return {"say": note + ("Abhi jaanch ke liye koi topic nahi mila. Pehle ek lesson karte hain?" if hi else
                                   "There's nothing to check yet. Shall we start with a lesson?")}
        return {"say": note + (f"Jaanch test: {len(chk['items'])} sawaal. Pehla: {first}" if hi else f"Check test: {len(chk['items'])} questions. First: {first}"),
                "navigate": {"view": "journey"}, "data": {"recovery_check": chk}}
    m = revision.mixed(db, sid, lang="hinglish" if hi else "en")
    return {"say": ("Quiz: alag alag topic ke sawaal. Pehla: " if hi else "Quiz: mixed questions across your topics. First: ") + m["items"][0]["question"],
            "navigate": {"view": "journey"}, "data": {"mixed": m}}


def reading_help(db: DB, sid: str, hi: bool) -> dict:
    """Read-aloud mode: Guru speaks everything, a little slower, in short sentences; the student answers by voice."""
    from ..voice import persona as VP

    key = f"voice:speed:student:{sid}"
    db.set_kv(key, VP.snap_speed(min(db.get_kv(key) or 1.0, 0.8)))
    db.set_kv(f"a11y:{sid}", {"read_aloud": True, "short": True})
    return {"say": ("Koi baat nahi, padhna zaroori nahi hai. Ab main har cheez bol kar sunaungi, dheere aur chhote vakyon mein. "
                    "Tum bas bol kar jawab do. Kuch dobara sunna ho to boliye: phir se bolo." if hi else
                    "That's fine, you don't need to read. I'll say everything out loud, more slowly and in short sentences. "
                    "Just answer by speaking. To hear something again, say: say that again."),
            "data": {"accessibility": {"read_aloud": True, "slower": True}}}


def handle(db: DB, uid: str, action: str, text: str, hi: bool) -> dict:
    if action == "thinking_profile":
        return thinking_profile(db, uid, hi)
    if action == "start_assessment":
        return start_assessment(db, uid, text, hi)
    return reading_help(db, uid, hi)
