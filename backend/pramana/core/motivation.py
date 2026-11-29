"""Motivation and engagement: genuine progress, a personal learning journey, and early signs of disengagement.

    journey      concepts I have mastered · things I can now solve on my own · mistakes I no longer make ·
                 topics to revise · my next learning goal
    milestones   celebrated when they happen (first mastery of a concept, a misconception corrected, an idea explained
                 in own words, a concept applied somewhere new) - progress, never rank
    engagement   learning-related signals only (days without activity, lessons left mid-way, repeated "I don't know",
                 falling participation) with a recommendation for the teacher; no emotion detection, no labels

There are no leaderboards: a child is only ever compared with their own earlier self.
"""
from __future__ import annotations

import time

from ..db import DB
from ..guru import curriculum, memory, radar
from ..service import load_model, today
from . import state, store


def journey(db: DB, student_id: str) -> dict:
    store.ensure(db)
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    mastered = [c for c in g.ids if model.s[c].n > 0 and model.p_now(c, t) >= 0.85]
    indep = []
    for c in g.ids:
        rows = db.q("SELECT correct, source FROM guru_attempts WHERE student_id=? AND concept_id=? ORDER BY id DESC LIMIT 4", (student_id, c))
        if len(rows) >= 3 and sum(r["correct"] for r in rows) >= 3:
            indep.append(c)
    fixed = [p for p in memory.profile(db, student_id) if p["status"] in ("resolved",)]
    revise = [r for r in radar.scan(db, student_id)["due"]]
    st = state.build(db, student_id)
    ms = db.q("SELECT * FROM core_milestones WHERE student_id=? ORDER BY ts DESC LIMIT 20", (student_id,))
    return {"mastered": [curriculum.BY_ID[c]["name"] for c in mastered],
            "can_solve_alone": [curriculum.BY_ID[c]["name"] for c in indep],
            "mistakes_no_longer_made": [p["belief"] for p in fixed],
            "to_revise": [r["name"] for r in revise],
            "next_goal": st["next"],
            "milestones": ms, "new_milestones": [m for m in ms if not m["seen"]],
            "note": "Your progress compared with yourself, not with anyone else."}


def mark_seen(db: DB, student_id: str) -> None:
    store.ensure(db)
    db.x("UPDATE core_milestones SET seen=1 WHERE student_id=?", (student_id,))


def milestone(db: DB, student_id: str, kind: str, concept: str | None, text: str) -> bool:
    """Record a genuine-progress milestone once (kind + concept). Returns True if it is new."""
    store.ensure(db)
    if db.one("SELECT 1 FROM core_milestones WHERE student_id=? AND kind=? AND concept_id IS ?", (student_id, kind, concept)):
        return False
    db.x("INSERT OR IGNORE INTO core_milestones(student_id, ts, kind, concept_id, text) VALUES(?,?,?,?,?)",
         (student_id, time.time(), kind, concept, text))
    return True


def engagement(db: DB, student_id: str) -> dict:
    now = time.time()
    turns = db.q("SELECT ts, role, phase, meta FROM guru_turns WHERE student_id=? AND ts>=? ORDER BY id", (student_id, now - 21 * 86400))
    student_ts = [r["ts"] for r in turns if r["role"] == "student"]
    last = max(student_ts + [r["ts"] for r in db.q("SELECT ts FROM guru_attempts WHERE student_id=? ORDER BY id DESC LIMIT 1", (student_id,))], default=None)
    days_inactive = (now - last) / 86400 if last else None
    dont_know = db.q("SELECT evidence FROM guru_attempts WHERE student_id=? ORDER BY id DESC LIMIT 8", (student_id,))
    dk = sum(1 for r in dont_know if r["evidence"] == "dont_know")
    # a session "left mid-way": Guru's last turn was a question and nothing followed for 30+ minutes
    abandoned = 0
    for i, r in enumerate(turns):
        if r["role"] == "guru" and r["phase"] in ("answer", "probe", "recheck", "conflict"):
            nxt = turns[i + 1] if i + 1 < len(turns) else None
            if (nxt is None and now - r["ts"] > 1800) or (nxt and nxt["ts"] - r["ts"] > 1800):
                abandoned += 1
    week = sum(1 for t in student_ts if t >= now - 7 * 86400)
    prev = sum(1 for t in student_ts if now - 14 * 86400 <= t < now - 7 * 86400)
    signals = []
    if days_inactive is not None and days_inactive >= 7:
        signals.append(f"no learning activity for {int(days_inactive)} days")
    if abandoned >= 3:
        signals.append(f"left {abandoned} lessons part-way in three weeks")
    if dk >= 4:
        signals.append(f"said 'I don't know' to {dk} of the last 8 questions")
    if prev >= 10 and week < prev / 2:
        signals.append(f"participation fell from {prev} to {week} answers a week")
    level = "check in" if len(signals) >= 2 else "watch" if signals else "engaged"
    rec = None
    if level != "engaged":
        rec = ("A short, kind one-to-one: start with something they can already do, then set one small goal." if dk >= 4 else
               "Check in personally; a smaller daily goal (5 minutes) often helps restart.")
    return {"level": level, "signals": signals, "recommendation": rec, "answers_this_week": week, "answers_last_week": prev,
            "note": "Learning-activity signals only; not an emotional or psychological assessment."}


def encouragement(correct_streak: int, after_mistake: bool, lang: str = "en") -> str | None:
    hi = lang != "en"
    if after_mistake:
        return "Galti se hi seekhte hain. Chalo ek chhota kadam aur." if hi else "Mistakes are how we learn. Let's take one small step."
    if correct_streak in (3, 5, 10):
        return (f"{correct_streak} sahi lagaataar! Mehnat dikh rahi hai." if hi else f"{correct_streak} right in a row! Your effort is showing.")
    return None
