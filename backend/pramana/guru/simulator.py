"""Teacher intervention simulator: "What happens if I spend the next 20 minutes revising fractions with the whole class?"

For each student, the stored learner model is copied and the revision session is played forward
many times (Monte Carlo): about one practised question every two minutes, each answered right with
the probability the model predicts, each followed by the model's normal learning update. Two facts
from the stored evidence shape the run:

    * a CONFIRMED misconception on the concept (or a prerequisite) makes whole-class revision much
      less effective for that student: a held buggy rule usually needs individual remediation;
    * weak prerequisites cap what revision of the concept can achieve (noisy-AND attribution).

The result groups students into: likely to benefit, already understand, need individual remediation,
little change expected; lists the prerequisite gaps that would remain; and compares the plan with
spending the same minutes on the weakest prerequisite first.

These are ESTIMATES from models of past answers, reported with a range (10th to 90th percentile of
the simulated runs), never guaranteed outcomes.
"""
from __future__ import annotations

import random
import re
from dataclasses import replace

from ..db import DB
from ..learner import LearnerModel, State
from ..service import load_model, today
from . import curriculum, memory

MINUTES_PER_ITEM = 2.0
MISCONCEPTION_DAMPING = 0.35     # learning-rate multiplier while a confirmed buggy rule is held
DISCLAIMER = ("Estimates from each student's stored learner model, simulated {runs} times. They show likely effects, "
              "not guaranteed outcomes; students' real responses will differ.")


def _clone(model: LearnerModel) -> LearnerModel:
    states = {c: State(s.p, s.stability, s.last_t, s.n, s.n_correct) for c, s in model.s.items()}
    m = LearnerModel(model.g, model.params, states=states, use_prereqs=model.use_prereqs, use_forgetting=model.use_forgetting)
    return m


def _play(model: LearnerModel, concept: str, items: int, t: float, damp: float, rng: random.Random) -> LearnerModel:
    m = _clone(model)
    if damp != 1.0:
        m.params = replace(m.params, p_transit=m.params.p_transit * damp)
    for i in range(items):
        p_right = m.predict(concept, "numeric", 2, t)
        m.observe(concept, 1.0 if rng.random() < p_right else 0.0, "numeric", 2, t + i * 1e-4)
    return m


def _pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))]


def simulate(db: DB, concept: str, minutes: int = 20, scope: str = "class", student_ids: list[str] | None = None,
             runs: int = 60, seed: int = 7) -> dict:
    if concept not in curriculum.BY_ID:
        raise KeyError(concept)
    from .teacher import overview                  # local import: teacher imports nothing from here

    g = curriculum.graph()
    t = today()
    ov = overview(db)
    roster = ov["roster"]
    if scope in ("support", "on-track", "extend"):
        roster = [s for s in roster if s["group"] == scope]
    if student_ids:
        roster = [s for s in roster if s["id"] in set(student_ids)]
    items = max(1, int(minutes / MINUTES_PER_ITEM))
    rng = random.Random(seed)
    related = {concept} | g.ancestors(concept)
    rows, remaining = [], {}
    for s in roster:
        model = load_model(db, s["id"], g)
        prof = memory.profile(db, s["id"])
        held = [p for p in prof if p["status"] == "confirmed" and p["concept_id"] in related]
        before = model.p_now(concept, t)
        damp = MISCONCEPTION_DAMPING if held else 1.0
        outs, ready = [], []
        for _ in range(runs):
            m = _play(model, concept, items, t, damp, rng)
            outs.append(m.p_now(concept, t))
            ready.append(m.readiness(concept, t))
        mean = sum(outs) / runs
        gain = mean - before
        weak_pre = [q for q in g.prereqs[concept] if model.p_now(q, t) < 0.5]
        for q in weak_pre:
            remaining.setdefault(q, []).append(s["name"])
        if before >= 0.85 and not held:
            cat, why = "already_understands", f"already at {round(before * 100)}%: this would be review"
        elif held:
            cat, why = "needs_individual", "holds the misconception '" + held[0]["name"].lower() + "', which class revision rarely fixes"
        elif weak_pre and sum(ready) / runs < 0.4:
            cat, why = "needs_individual", f"weak prerequisite: {curriculum.BY_ID[weak_pre[0]]['name'].lower()}"
        elif gain >= 0.10:
            cat, why = "likely_benefit", f"expected to rise about {round(gain * 100)} points"
        else:
            cat, why = "little_change", "small expected change from this session"
        rows.append({"id": s["id"], "name": s["name"], "demo": s.get("demo", False), "before": round(before, 3),
                     "after": round(mean, 3), "low": round(_pct(outs, 0.1), 3), "high": round(_pct(outs, 0.9), 3),
                     "gain": round(gain, 3), "category": cat, "reason": why, "attempted": model.s[concept].n > 0})
    rows.sort(key=lambda r: (["likely_benefit", "needs_individual", "little_change", "already_understands"].index(r["category"]), -r["gain"]))
    n = len(rows)
    groups = {c: [r["name"] for r in rows if r["category"] == c]
              for c in ("likely_benefit", "already_understands", "needs_individual", "little_change")}
    mean_before = sum(r["before"] for r in rows) / n if n else 0
    mean_after = sum(r["after"] for r in rows) / n if n else 0
    alt = None
    pres = g.prereqs[concept]
    if pres and remaining:
        target_pre = max(remaining, key=lambda q: len(remaining[q]))
        alt_gain = []
        for s in roster:
            model = load_model(db, s["id"], g)
            before_ready = model.readiness(concept, t)
            m = _play(model, target_pre, items, t, 1.0, random.Random(seed))
            alt_gain.append(m.readiness(concept, t) - before_ready)
        alt = {"prerequisite": target_pre, "name": curriculum.BY_ID[target_pre]["name"],
               "students_weak": len(remaining[target_pre]),
               "mean_readiness_gain": round(sum(alt_gain) / len(alt_gain), 3) if alt_gain else 0.0,
               "note": f"Spending the {minutes} minutes on {curriculum.BY_ID[target_pre]['name'].lower()} first would raise readiness for "
                       f"{curriculum.BY_ID[concept]['name'].lower()} by about {round(100 * sum(alt_gain) / max(1, len(alt_gain)))} points on average."}
    summary = (f"Estimate for {minutes} minutes of whole-{'class' if scope == 'class' else scope + ' group'} revision of "
               f"{curriculum.BY_ID[concept]['name'].lower()} ({items} practised questions): about {len(groups['likely_benefit'])} of {n} students "
               f"are likely to benefit, {len(groups['already_understands'])} already understand it, and {len(groups['needs_individual'])} "
               f"would still need individual remediation. Mean mastery {round(mean_before * 100)}% → about {round(mean_after * 100)}%.") if n else \
        "No students with Guru lessons to simulate yet."
    return {"concept_id": concept, "concept": curriculum.BY_ID[concept]["name"], "minutes": minutes, "items": items, "scope": scope,
            "students": n, "rows": rows, "groups": groups, "mean_before": round(mean_before, 3), "mean_after": round(mean_after, 3),
            "remaining_gaps": [{"prerequisite": q, "name": curriculum.BY_ID[q]["name"], "students": names}
                               for q, names in sorted(remaining.items(), key=lambda x: -len(x[1]))],
            "alternative": alt, "summary": summary, "estimate": True, "disclaimer": DISCLAIMER.format(runs=runs), "runs": runs}


def parse_question(question: str) -> dict | None:
    """'What happens if I spend 20 minutes revising fractions with the class?' -> {minutes, concept}."""
    low = question.lower()
    if not re.search(r"what (happens|if)|what would happen|agar (main|hum)|simulate|if i spend|if we spend", low):
        return None
    m = re.search(r"(\d+)\s*(?:min|minute|mins|minat)", low)
    concept = next((c["id"] for c in curriculum.CONCEPTS if c["name"].lower() in low), None) or curriculum.match_topic(low)
    return {"minutes": int(m.group(1)) if m else 20, "concept": concept or "m-frac-add"}
