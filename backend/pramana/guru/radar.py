"""Forgetting radar: revision that is predicted, not calendar-based.

The learner model already says how well a concept is remembered *now*: recall(t) = p * exp(-dt / s),
where s (stability, in days) grows with each successful review. From that the radar works out,
for every concept the student has learned:

    recall now           probability the concept is still remembered today
    days to threshold    when recall will cross RETENTION (solve p * exp(-(dt) / s) = RETENTION)
    status               fresh | fading (crosses within FADING_DAYS) | due (already below) | not learned

A due or fading concept gets a short oral retrieval question *before* it is forgotten. The answer
updates the learner model (stability grows on success, shrinks on a lapse), which moves the next
check further away or closer: the schedule reschedules itself from the evidence.
"""
from __future__ import annotations

import math
import random
import time

from ..db import DB
from ..service import load_model, save_updates, today
from . import attempts, curriculum, problems as P
from .diagnosis import classify
from .spoken import fmt

RETENTION = 0.60          # below this a learned concept counts as at risk of being forgotten
LEARNED = 0.65            # a concept counts as learned once its peak estimate reached this
FADING_DAYS = 3.0
HORIZON = 30


def days_to(p: float, stability: float, since: float, threshold: float = RETENTION) -> float:
    """Days from now until recall drops below `threshold` (negative: it already did)."""
    if p <= threshold:
        return -since
    return stability * math.log(p / threshold) - since


def scan(db: DB, student_id: str, t: float | None = None) -> dict:
    t = today() if t is None else t
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    items = []
    for c in g.ids:
        st = model.s[c]
        if st.n == 0 or st.last_t is None:
            continue
        since = max(0.0, t - st.last_t)
        recall = model.p_now(c, t)
        dleft = days_to(st.p, st.stability, since)
        if st.p < LEARNED:
            status = "not_learned"
        elif dleft <= 0:
            status = "due"
        elif dleft <= FADING_DAYS:
            status = "fading"
        else:
            status = "fresh"
        curve = [round(st.p * math.exp(-(since + d) / st.stability), 3) for d in range(HORIZON + 1)]
        items.append({"concept_id": c, "name": curriculum.BY_ID[c]["name"], "topic": curriculum.BY_ID[c]["topic"],
                      "recall": round(recall, 3), "peak": round(st.p, 3), "stability_days": round(st.stability, 1),
                      "half_life_days": round(st.stability * math.log(2), 1), "days_since": round(since, 1),
                      "days_to_threshold": round(dleft, 1), "status": status, "curve": curve,
                      "next_check": time.time() + max(0.0, dleft - 0.5) * 86400 if status != "not_learned" else None})
    order = {"due": 0, "fading": 1, "fresh": 2, "not_learned": 3}
    items.sort(key=lambda r: (order[r["status"]], r["days_to_threshold"]))
    return {"threshold": RETENTION, "fading_days": FADING_DAYS, "items": items,
            "due": [r for r in items if r["status"] in ("due", "fading")]}


def ago(days: float, lang: str = "en") -> str:
    d = int(round(days))
    if lang in ("hi", "hinglish"):
        return "aaj" if d < 1 else ("kal" if d == 1 else f"{d} din pehle")
    if d < 1:
        return "earlier today"
    if d == 1:
        return "yesterday"
    if d < 14:
        return f"{d} days ago"
    w = round(d / 7)
    return f"{['', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight'][w] if w <= 8 else w} weeks ago"


def check_line(concept: str, days: float, before: str | None, lang: str) -> str:
    """'You learned equivalent fractions 12 days ago. Before we start percentages, let's check whether you still remember it.'"""
    name = curriculum.BY_ID[concept]["name"].lower()
    if lang in ("hi", "hinglish"):
        lead = f"Aapne {name} {ago(days, lang)} seekha tha. "
        return lead + (f"{before.lower()} shuru karne se pehle, " if before else "") + "chalo dekhte hain ki abhi bhi yaad hai ya nahi."
    lead = f"You learned {name} {ago(days)}. "
    return lead + (f"Before we start {before.lower()}, let's check whether you still remember it." if before
                   else "Let's check whether you still remember it before it fades.")


# --------------------------------------------------------------------------- retrieval check

def _key(student_id: str) -> str:
    return f"guru:radar:{student_id}"


def start_check(db: DB, student_id: str, concept: str | None = None, lang: str = "en", seed: int | None = None) -> dict:
    sc = scan(db, student_id)
    pool = [r for r in sc["items"] if r["status"] != "not_learned"]
    row = next((r for r in pool if r["concept_id"] == concept), None) if concept else (sc["due"] or pool or [None])[0]
    if row is None:
        raise KeyError(concept or "nothing learned yet")
    rng = random.Random(seed)
    pr = P.make(row["concept_id"], 1, "neutral", lang, rng)
    db.set_kv(_key(student_id), {"problem": pr.to_dict(), "lang": lang, "before": row})
    return {"concept_id": row["concept_id"], "name": row["name"], "say": check_line(row["concept_id"], row["days_since"], None, lang),
            "question": pr.text, "recall": row["recall"], "days_to_threshold": row["days_to_threshold"]}


def answer_check(db: DB, student_id: str, text: str, confidence: float | None = None) -> dict:
    st = db.get_kv(_key(student_id))
    if not st:
        raise KeyError("no radar check is open")
    pr = P.Problem.from_dict(st["problem"])
    ev = classify(pr, text)
    if ev.kind == "no_number":
        return {"error": "I could not find a number in that answer. Say or type the number."}
    model = load_model(db, student_id, curriculum.graph())
    s_v = 1.0 if ev.kind == "correct" else 0.0
    ups = model.observe(pr.concept, s_v, "numeric", 1, today(), weight=1.0)
    save_updates(db, student_id, model, ups, "guru_radar", s_v, text)
    attempts.record(db, student_id, pr, ev, "radar", text, st.get("lang", "en"), confidence)
    db.set_kv(_key(student_id), None)
    after = next((r for r in scan(db, student_id)["items"] if r["concept_id"] == pr.concept), None)
    before = st["before"]
    return {"correct": ev.kind == "correct", "answer": fmt(pr.key), "solution": P.solution(pr, st.get("lang", "en")),
            "evidence": ev.kind, "before": {k: before[k] for k in ("recall", "days_to_threshold", "stability_days")},
            "after": {k: after[k] for k in ("recall", "days_to_threshold", "stability_days", "status")} if after else None,
            "concept_id": pr.concept, "name": curriculum.BY_ID[pr.concept]["name"]}
