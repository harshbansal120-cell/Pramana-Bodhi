"""What each role may hear about, as compact snapshots, plus the deterministic answers used without an LLM.

The voice brain answers teachers' and parents' questions *from these snapshots only*, and every number it
speaks must appear in the snapshot (see `brain.numbers_locked`). Percentages are pre-rounded integers so the
model can quote them exactly and the lock can check them.
"""
from __future__ import annotations

import difflib
import time

from ..db import DB
from ..guru import curriculum, memory, misconceptions as M, teacher as TS
from ..guru import session as S
from ..service import load_model, today
from ..speech import assess as SA
from . import messages as MSG
from . import users


def _pct(p: float | None) -> int | None:
    return None if p is None else round(p * 100)


# --------------------------------------------------------------------------- student

def student_snapshot(db: DB, student_id: str) -> dict:
    st = S.state(db, student_id)
    sess = st["session"] or {}
    concept = sess.get("concept")
    return {
        "student": (db.one("SELECT name FROM students WHERE id=?", (student_id,)) or {}).get("name"),
        "lesson_active": bool(concept) and sess.get("phase") != "done",
        "topic": curriculum.BY_ID[concept]["name"] if concept else None,
        "phase": sess.get("phase"),
        "guru_last_said": sess.get("last_say"),
        "open_question": (st.get("problem") or {}).get("text"),
        "lesson_language": sess.get("lang"),
        "mastery_pct": {m["name"]: _pct(m["mastery"]) for m in st["mastery"] if m["attempts"]},
    }


# --------------------------------------------------------------------------- teacher

def teacher_snapshot(db: DB, ov: dict | None = None) -> dict:
    ov = ov or TS.overview(db)
    names = {c["id"]: c["name"] for c in curriculum.CONCEPTS}
    return {
        "class_size": ov["students"],
        "demo_data": ov["demo"],
        "concepts": [{"concept": c["name"], "students_struggling": c["struggling"], "students_attempted": c["attempted"],
                      "students_mastered": c["mastered"]} for c in ov["concepts"] if c["attempted"]],
        "misconceptions": [{"name": m["name"], "belief": m["belief"], "concept": m["concept"], "confirmed": m["confirmed"],
                            "suspected": m["suspected"], "resolved": m["resolved"], "classroom_activity": m["activity"],
                            "students_said": m["evidence"][:3]} for m in ov["misconceptions"][:8]],
        "prerequisite_gaps": ov["gaps"][:5],
        "groups": {g: {"count": len(v), "students": v[:15]} for g, v in ov["groups"].items()},
        "alerts": [{"student": a["name"], "note": a["note"]} for a in ov["alerts"][:8]],
        "students": [{"name": s["name"], "group": s["group"], "average_mastery_pct": _pct(s["mean"]),
                      "weakest": [{"concept": names[c], "mastery_pct": _pct(p)}
                                  for c, p in sorted(((c, p) for c, p in s["mastery"].items() if s["attempts"][c]),
                                                     key=lambda x: x[1])[:2]],
                      "confirmed_misconceptions": [M.BY_ID[m].name for m in s["confirmed"]],
                      "suspected_misconceptions": [M.BY_ID[m].name for m in s["suspected"]]} for s in ov["roster"][:60]],
        "parent_messages": [{"from": m["parent"], "about": m["student"], "kind": m["kind"], "urgency": m["urgency"],
                             "said": m["text"], "when": m["when"], "status": m["status"], "unread": not m["read_at"]}
                            for m in MSG.for_teacher(db, limit=8)],
        "speech": SA.class_summary(db),
    }


def find_student(db: DB, name: str | None, pool: list[dict] | None = None) -> dict | None:
    """Fuzzy match a spoken name ("Aarav", "aarav demo", "आरव") against students."""
    if not name:
        return None
    pool = pool if pool is not None else db.q("SELECT id, name FROM students")
    low = name.lower().strip()
    for s in pool:
        base = s["name"].lower().replace("(demo)", "").strip()
        if low == base or low in base.split() or base in low:
            return s
    by_name = {s["name"].lower().replace("(demo)", "").strip(): s for s in pool}
    close = difflib.get_close_matches(low, list(by_name), n=1, cutoff=0.6)
    return by_name[close[0]] if close else None


def student_sentence(row: dict) -> str:
    """Deterministic one-breath summary of a student row from `teacher_snapshot`."""
    parts = [f"{row['name']} is in the {row['group']} group"]
    if row["average_mastery_pct"] is not None:
        parts[0] += f", averaging {row['average_mastery_pct']}% mastery"
    out = parts[0] + "."
    if row["confirmed_misconceptions"]:
        out += " Confirmed misconceptions: " + "; ".join(m.lower() for m in row["confirmed_misconceptions"]) + "."
    if row["weakest"]:
        out += " Weakest: " + ", ".join(f"{w['concept'].lower()} at {w['mastery_pct']}%" for w in row["weakest"]) + "."
    return out


# --------------------------------------------------------------------------- parent

def child_snapshot(db: DB, student_id: str) -> dict:
    s = db.one("SELECT * FROM students WHERE id=?", (student_id,))
    if not s:
        raise KeyError(student_id)
    memory.ensure(db)
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    week = time.time() - 7 * 86400
    turns = db.q("SELECT ts FROM guru_turns WHERE student_id=? AND role='student' ORDER BY id DESC LIMIT 500", (student_id,))
    days = sorted({time.strftime("%Y-%m-%d", time.localtime(r["ts"])) for r in turns if r["ts"] >= week})
    last = turns[0]["ts"] if turns else None
    prof = memory.profile(db, student_id)
    sess = db.get_kv(S._key(student_id)) or {}
    tried = [(c, model.p_now(c, t), model.s[c].n) for c in g.ids if model.s[c].n > 0]
    alerts = db.q("SELECT note FROM guru_alerts WHERE student_id=? AND resolved=0", (student_id,))
    return {
        "child": s["name"],
        "learning_now": curriculum.BY_ID[sess["concept"]]["name"] if sess.get("concept") else None,
        "answers_this_week": sum(1 for r in turns if r["ts"] >= week),
        "days_practised_this_week": len(days),
        "last_practised": time.strftime("%d %B", time.localtime(last)) if last else None,
        "topics": [{"topic": curriculum.BY_ID[c]["name"], "mastery_pct": _pct(p), "answers": n,
                    "status": "strong" if p >= 0.85 else "getting there" if p >= 0.6 else "needs practice"}
                   for c, p, n in sorted(tried, key=lambda x: -x[1])],
        "mistake_patterns": [{"pattern": p["name"], "what_child_believes": p["belief"], "topic": p["concept"],
                              "status": {"confirmed": "seen repeatedly", "suspected": "seen once, being checked",
                                         "resolved": "fixed", "ruled_out": "was a one-off"}.get(p["status"], p["status"]),
                              "home_activity": M.BY_ID[p["misconception_id"]].activity}
                             for p in prof if p["status"] in ("confirmed", "suspected", "resolved")][:5],
        "teacher_alerts": [a["note"] for a in alerts][:3],
        "speaking": speaking_summary(db, student_id),
    }


def speaking_summary(db: DB, student_id: str) -> dict:
    """How the child speaks, in plain words, from speaking practice and lesson speech (scores out of 100)."""
    prof = SA.profile(db, student_id)
    words = {"pronunciation": "saying words clearly", "articulation": "clear, crisp speech", "fluency": "speaking smoothly",
             "expressiveness": "expression in the voice", "coherence": "explaining ideas in order"}
    return {"practice_sessions": prof["practice_attempts"],
            "skills": [{"skill": words[d], "score_out_of_100": v["avg"], "trend": v["trend"]}
                       for d, v in prof["dims"].items() if v["avg"] is not None]}


def parent_sentence(snap: dict, lang: str = "en") -> str:
    """Deterministic spoken summary for a parent."""
    hi = lang in ("hi", "hinglish")
    name = snap["child"]
    if not snap["topics"]:
        return (f"{name} ne abhi tak Guru ke saath koi lesson nahi kiya hai." if hi
                else f"{name} hasn't had a lesson with Guru yet.")
    best = snap["topics"][0]
    weak = snap["topics"][-1]
    early = best["mastery_pct"] < 50          # nothing is strong yet: say so, never call 9% "the best"
    if hi:
        out = f"Is hafte {name} ne {snap['days_practised_this_week']} din practice kiya. "
        out += (f"Abhi sab topic shuruaati daur mein hain; sabse aage {best['topic'].lower()} hai, {best['mastery_pct']}%." if early else
                f"Sabse accha {best['topic'].lower()} mein hai, {best['mastery_pct']}%.")
        if weak is not best:
            out += f" {weak['topic'].lower()} par aur practice chahiye, abhi {weak['mastery_pct']}%."
    else:
        out = f"This week {name} practised on {snap['days_practised_this_week']} days. "
        out += (f"Every topic is still at an early stage; the furthest along is {best['topic'].lower()} at {best['mastery_pct']}%." if early else
                f"Strongest topic: {best['topic'].lower()} at {best['mastery_pct']}%.")
        if weak is not best:
            out += f" {weak['topic']} needs more practice; it is at {weak['mastery_pct']}%."
    pats = [p for p in snap["mistake_patterns"] if p["status"] == "seen repeatedly"]
    if pats:
        out += (f" Ek galti baar baar dikhi hai: {pats[0]['what_child_believes'].lower()}" if hi
                else f" One mistake keeps coming back: {pats[0]['what_child_believes'][0].lower() + pats[0]['what_child_believes'][1:]}")
        out = out.rstrip(".") + "."
    return out


def home_activity_sentence(snap: dict, lang: str = "en") -> str:
    hi = lang in ("hi", "hinglish")
    acts = [p for p in snap["mistake_patterns"] if p["status"] != "fixed"]
    if acts:
        a = acts[0]
        return (f"Ghar par yeh try kariye, {a['topic'].lower()} ke liye: {a['home_activity']}" if hi
                else f"Here's something to try at home for {a['topic'].lower()}: {a['home_activity']}")
    if snap["topics"]:
        weak = snap["topics"][-1]
        return (f"{weak['topic']} ke chhote sawaal roz ki cheezon se poochiye, jaise sabzi ke daam ya roti ke tukde." if hi
                else f"Ask a few small {weak['topic'].lower()} questions using everyday things, like vegetable prices or sharing rotis.")
    return ("Pehle Guru ke saath ek lesson karne dijiye, phir main bataunga kya karein." if hi
            else "Let your child do one lesson with Guru first; then I can suggest what to practise.")


def parent_children(db: DB, parent_id: str) -> list[dict]:
    out = []
    for c in users.children_of(db, parent_id):
        snap = child_snapshot(db, c["id"])
        out.append({"id": c["id"], "name": c["name"], "summary": parent_sentence(snap), "snapshot": snap})
    return out


def speaking_sentence(snap: dict, lang: str = "en") -> str:
    """Deterministic spoken answer to "how does my child speak?"."""
    hi = lang in ("hi", "hinglish")
    sp = snap.get("speaking") or {}
    name = snap["child"]
    skills = sp.get("skills") or []
    if not skills:
        return (f"{name} ne abhi bolne ki practice nahi ki hai. Woh Guru se keh sakte hain: meri pronunciation check karo." if hi
                else f"{name} hasn't done speaking practice yet. They can just tell Guru: check my pronunciation.")
    best = max(skills, key=lambda k: k["score_out_of_100"])
    weak = min(skills, key=lambda k: k["score_out_of_100"])
    out = (f"{name} {best['skill']} mein sabse acche hain, {best['score_out_of_100']} out of 100." if hi
           else f"{name} is best at {best['skill']}, {best['score_out_of_100']} out of 100.")
    if weak is not best:
        out += (f" {weak['skill']} par aur practice chahiye, abhi {weak['score_out_of_100']}." if hi
                else f" {weak['skill'][0].upper() + weak['skill'][1:]} needs more practice; it is at {weak['score_out_of_100']}.")
    if weak.get("trend") == "improving":
        out += " Isme sudhaar ho raha hai." if hi else " It is improving."
    return out
