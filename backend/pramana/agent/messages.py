"""Parent <-> teacher messages, spoken and heard.

A parent says "Sir ko bata dijiye ki Aarav kal se bimaar hai, homework nahi kar paaya" and it reaches the
teacher; the teacher hears it ("Aapke liye 2 naye parent messages hain...") and answers by voice; the parent
hears the reply next time. The parent's own words are kept verbatim. A short summary and a category
(complaint, feedback, concern, question, praise, information) are added by the agent model, or by rules
without one, and are always shown as a summary, never in place of the words.

Nothing is sent on the first utterance: the app reads the message back and asks "bhej doon?", because a
message to a teacher is outward-facing and voice recognition makes mistakes. More speech before confirming is
added to the same message ("aur yeh bhi bata dena ki...").
"""
from __future__ import annotations

import re
import time

from ..db import DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS family_messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, parent_id TEXT, teacher_id TEXT, direction TEXT,
  kind TEXT, urgency TEXT, text TEXT, summary TEXT, lang TEXT, created_at REAL, read_at REAL, status TEXT DEFAULT 'open',
  reply_to INTEGER);
CREATE INDEX IF NOT EXISTS family_messages_s ON family_messages(student_id, id);
"""
KINDS = ("complaint", "feedback", "concern", "question", "praise", "information", "meeting", "absence")
URGENCY = ("normal", "urgent")


def ensure(db: DB) -> None:
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()


def guess_kind(text: str) -> tuple[str, str]:
    low = text.lower()
    urgent = "urgent" if re.search(r"urgent|turant|jaldi|emergency|bully|maar|ghayal|hurt|injur|bimaar|hospital|"
                                   r"ज़रूरी|जरूरी|तुरंत|मार", low) else "normal"
    if re.search(r"\b(meet|meeting|milna|mulaqat|mulaakat|ptm|parent.?teacher meeting)\b|मिलना|मुलाकात", low):
        return "meeting", urgent
    for kind, pat in (("complaint", r"complain|shikayat|problem|galat|pareshan|bully|maar|शिकायत|परेशान"),
                      ("praise", r"thank|dhanyavad|shukriya|bahut accha|khush|happy|धन्यवाद|शुक्रिया"),
                      ("question", r"\?|kya |kab |kaise |kyun |when |how |why |what |क्या |कब |कैसे "),
                      ("concern", r"worr|chinta|dar |scared|weak|kamzor|चिंता|कमज़ोर|कमजोर"),
                      ("feedback", r"feedback|suggest|sujhav|lagta hai|i think|सुझाव")):
        if re.search(pat, low):
            return kind, urgent
    return "information", urgent


def send(db: DB, *, student_id: str, parent_id: str, direction: str, text: str, kind: str | None = None,
         urgency: str | None = None, summary: str | None = None, lang: str = "en", teacher_id: str | None = None,
         reply_to: int | None = None) -> dict:
    """direction: 'to_teacher' (parent speaking) or 'to_parent' (teacher speaking)."""
    ensure(db)
    if direction not in ("to_teacher", "to_parent"):
        raise ValueError("direction")
    text = (text or "").strip()
    if not text:
        raise ValueError("The message is empty.")
    gk, gu = guess_kind(text)
    kind = kind if kind in KINDS else gk
    urgency = urgency if urgency in URGENCY else gu
    mid = db.x("INSERT INTO family_messages(student_id, parent_id, teacher_id, direction, kind, urgency, text, summary, lang, "
               "created_at, reply_to) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (student_id, parent_id, teacher_id, direction, kind, urgency, text[:2000], (summary or "")[:300] or None, lang,
                time.time(), reply_to))
    if reply_to:
        db.x("UPDATE family_messages SET status='answered' WHERE id=?", (reply_to,))
    return get(db, mid)


def get(db: DB, mid: int) -> dict | None:
    ensure(db)
    return _decorate(db, db.one("SELECT * FROM family_messages WHERE id=?", (mid,)))


def _decorate(db: DB, r: dict | None) -> dict | None:
    if not r:
        return None
    s = db.one("SELECT name FROM students WHERE id=?", (r["student_id"],))
    p = db.one("SELECT name FROM users WHERE id=?", (r["parent_id"],))
    t = db.one("SELECT name FROM users WHERE id=?", (r["teacher_id"],)) if r.get("teacher_id") else None
    return {**r, "student": s["name"] if s else None, "parent": p["name"] if p else None, "teacher": t["name"] if t else None,
            "when": time.strftime("%d %b, %H:%M", time.localtime(r["created_at"]))}


def for_teacher(db: DB, unread_only: bool = False, limit: int = 30) -> list[dict]:
    """Parents' messages. There is one class per school install, so every teacher sees them all."""
    ensure(db)
    sql = "SELECT * FROM family_messages WHERE direction='to_teacher'" + (" AND read_at IS NULL" if unread_only else "")
    rows = db.q(sql + " ORDER BY urgency='urgent' DESC, id DESC LIMIT ?", (limit,))
    return [_decorate(db, r) for r in rows]


def for_parent(db: DB, parent_id: str, student_id: str | None = None, limit: int = 30) -> list[dict]:
    """Both directions for one parent, newest first. A parent only ever sees their own thread."""
    ensure(db)
    args: list = [parent_id]
    sql = "SELECT * FROM family_messages WHERE parent_id=?"
    if student_id:
        sql += " AND student_id=?"
        args.append(student_id)
    rows = db.q(sql + " ORDER BY id DESC LIMIT ?", (*args, limit))
    return [_decorate(db, r) for r in rows]


def unread_replies(db: DB, parent_id: str) -> list[dict]:
    ensure(db)
    return [_decorate(db, r) for r in db.q("SELECT * FROM family_messages WHERE parent_id=? AND direction='to_parent' "
                                            "AND read_at IS NULL ORDER BY id", (parent_id,))]


def mark_read(db: DB, ids: list[int]) -> None:
    ensure(db)
    for i in ids:
        db.x("UPDATE family_messages SET read_at=? WHERE id=? AND read_at IS NULL", (time.time(), i))


def resolve(db: DB, mid: int) -> None:
    ensure(db)
    db.x("UPDATE family_messages SET status='resolved' WHERE id=?", (mid,))


def latest_parent_of(db: DB, student_id: str) -> str | None:
    r = db.one("SELECT parent_id FROM guardianships WHERE student_id=? LIMIT 1", (student_id,))
    return r["parent_id"] if r else None


def spoken_list(msgs: list[dict], lang: str) -> str:
    """Read messages aloud for a teacher, urgent first, with the parent's own words."""
    hi = lang != "en"
    if not msgs:
        return "Abhi koi naya parent message nahi hai." if hi else "There are no new messages from parents."
    head = (f"{len(msgs)} parent message hain." if hi else f"You have {len(msgs)} message{'s' if len(msgs) > 1 else ''} from parents.")
    parts = [head]
    for m in msgs[:3]:
        tag = ("Zaroori. " if hi else "Urgent. ") if m["urgency"] == "urgent" else ""
        who = f"{m['parent']}, {m['student']} ke parent" if hi else f"{m['parent']}, parent of {m['student']}"
        kind = {"complaint": "complaint", "feedback": "feedback", "concern": "concern", "question": "question",
                "praise": "thanks", "information": "a note"}[m["kind"]]
        body = m["text"].rstrip()
        body = body if body[-1:] in ".!?।" else body + "."
        parts.append(f"{tag}{who}, {kind}: {body}" if not hi else f"{tag}{who} ne kaha: {body}")
    if len(msgs) > 3:
        parts.append(f"Aur {len(msgs) - 3} baaki hain." if hi else f"And {len(msgs) - 3} more.")
    parts.append("Jawab dena ho toh boliye, jaise: Aarav ke parent ko bolo..." if hi
                 else "To answer, just say something like: tell Aarav's parent that...")
    return " ".join(parts)
