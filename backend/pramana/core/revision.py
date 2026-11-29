"""Intelligent revision: a spaced plan per concept, and interleaved (mixed) practice.

Spaced plan: learn -> short retrieval (about day 2) -> mixed questions (day 5) -> real-life application (day 10) ->
long-term check (day 20). The day offsets stretch or shrink with each student's memory stability (from the forgetting-
aware learner model), and a concept already near forgetting is brought forward.

Interleaving: once several concepts are learned, practice mixes them (fractions, percentages, equations), so the
student must recognise WHICH method a question needs, not only repeat the last one.
"""
from __future__ import annotations

import random
import time

from ..db import DB
from ..guru import attempts, curriculum, problems as P, radar
from ..guru.diagnosis import classify
from ..guru.spoken import fmt
from ..service import load_model, save_updates, today

STAGES = [(2, "short retrieval practice"), (5, "mixed questions"), (10, "apply it to a real-life problem"), (20, "long-term retention check")]


def plan(db: DB, student_id: str) -> list[dict]:
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    rad = {r["concept_id"]: r for r in radar.scan(db, student_id)["items"]}
    out = []
    for c in g.ids:
        st = model.s[c]
        if st.n == 0 or st.last_t is None or c not in rad:
            continue
        reviews = len(db.q("SELECT 1 FROM guru_attempts WHERE student_id=? AND concept_id=? AND source IN ('radar','revision') AND correct=1", (student_id, c)))
        stage = min(reviews, len(STAGES) - 1)
        scale = max(0.5, min(2.5, st.stability / 10))             # stronger memory -> longer gaps
        due_in = STAGES[stage][0] * scale - rad[c]["days_since"]
        if rad[c]["status"] in ("due", "fading"):
            due_in = min(due_in, 0)
        out.append({"concept_id": c, "name": curriculum.BY_ID[c]["name"], "stage": stage + 1, "activity": STAGES[stage][1],
                    "due_in_days": round(due_in, 1), "due_date": time.strftime("%d %b", time.localtime(time.time() + max(0, due_in) * 86400)),
                    "recall": rad[c]["recall"], "status": rad[c]["status"]})
    return sorted(out, key=lambda r: r["due_in_days"])


def _key(student_id: str) -> str:
    return f"core:mixed:{student_id}"


def mixed(db: DB, student_id: str, n: int = 6, lang: str = "en", seed: int | None = None) -> dict:
    """Interleaved practice across the concepts the student has learned (at least two)."""
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    learned = [c for c in g.ids if model.s[c].n > 0 and model.p_now(c, t) >= 0.5 and c != "m-arith"]
    if len(learned) < 2:
        learned = sorted([c for c in g.ids if model.s[c].n > 0 and c != "m-arith"], key=lambda c: -model.p_now(c, t))[:3] or ["m-frac-add", "m-pct"]
    rng = random.Random(seed)
    order = [learned[i % len(learned)] for i in range(n)]
    rng.shuffle(order)
    items = []
    for c in order:
        pr = P.make(c, model.pick_difficulty(c, "numeric", t), rng.choice(["neutral", "market", "cricket", "kitchen"]), lang, rng)
        items.append({"problem": pr.to_dict(), "answered": None})
    db.set_kv(_key(student_id), {"items": items, "lang": lang})
    return public(db, student_id)


def public(db: DB, student_id: str) -> dict:
    st = db.get_kv(_key(student_id)) or {"items": []}
    out = []
    for i, it in enumerate(st["items"]):
        pr = P.Problem.from_dict(it["problem"])
        out.append({"index": i, "question": pr.text, **(it["answered"] or {})})
    return {"items": out, "done": bool(out) and all(x.get("result") for x in out),
            "concepts_hidden": True, "note": "Mixed on purpose: first decide which method each question needs."}


def answer(db: DB, student_id: str, index: int, text: str) -> dict:
    st = db.get_kv(_key(student_id))
    if not st or not 0 <= index < len(st["items"]):
        raise KeyError("mixed item")
    it = st["items"][index]
    pr = P.Problem.from_dict(it["problem"])
    ev = classify(pr, text)
    if ev.kind == "no_number":
        return {**public(db, student_id), "error": "I could not find a number."}
    model = load_model(db, student_id, curriculum.graph())
    sc = 1.0 if ev.kind == "correct" else 0.0
    save_updates(db, student_id, model, model.observe(pr.concept, sc, "numeric", pr.difficulty, today(), weight=0.9), "revision", sc, text)
    attempts.record(db, student_id, pr, ev, "revision", text, st.get("lang", "en"))
    it["answered"] = {"result": "correct" if sc else "wrong", "answer": fmt(pr.key), "concept": curriculum.BY_ID[pr.concept]["name"],
                      "solution": P.solution(pr, st.get("lang", "en"))}
    db.set_kv(_key(student_id), st)
    return public(db, student_id)
