"""Learning DNA: a model of HOW a student thinks, inferred from what they do (never from a survey).

    reasoning style      which kind of explanation produces learning: visual, procedural, verbal or
                         example-driven. Scored from measured lift of the counterfactual teaching engine,
                         plus hands-on experiments (visual) and debate defences (verbal).
    error tendencies     reverses operations, skips steps, applies a wrong rule, slips in arithmetic,
                         confuses scale or units, guesses from the numbers in the question
    learning response    which interventions helped on the next unseen item, and which did not
    confidence calibration  does the student know when they are unsure? Stated confidence (hedges such as
                         "I think", or an explicit rating) against actual accuracy
    retention            how fast each concept fades (half-life from the forgetting-aware learner model)

Every trait carries the number of observations behind it; with too few, the DNA says so.
"""
from __future__ import annotations

import json
import math
import re
from fractions import Fraction as F

from ..db import DB
from ..service import load_model
from . import attempts, curriculum, interventions, memory, misconceptions as M

MODALITIES = {"visual": "Visual", "procedural": "Procedural", "verbal": "Verbal", "example": "Example-driven"}

TENDENCIES = {
    "reverses_operations": "Reverses an operation (divides the wrong way, cross-multiplies, forgets to flip)",
    "skips_steps": "Skips a step (stops early, scales one part but not the other)",
    "wrong_rule": "Applies a rule that does not hold (adds denominators, moves a term without changing sign)",
    "conceptual": "Misreads what the quantity means (percent as amount, profit on selling price)",
    "arithmetic_slips": "Right method, arithmetic slip",
    "confuses_scale": "Confuses scale or units (powers of ten, forgetting the 100 in per cent)",
    "pattern_guessing": "Guesses from the numbers in the question",
}
CATEGORY_TENDENCY = {"Operation confusion": "reverses_operations", "Application error": "skips_steps",
                     "Incorrect rule": "wrong_rule", "Conceptual misunderstanding": "conceptual"}
SCALE_MISCONCEPTIONS = {"pct-forget-100", "pct-is-amount"}


def _shrunk(lift_sum: float, n: int, k: float = 2.0) -> float:
    """Mean lift pulled toward 0 when there are few trials."""
    return lift_sum / (n + k)


def reasoning_style(db: DB, student_id: str) -> dict:
    st = interventions.stats(db, student_id)
    acc = {m: {"lift": 0.0, "n": 0} for m in MODALITIES}
    for v in st.values():
        a = acc[v["modality"]]
        a["lift"] += v["lift"] * v["trials"]
        a["n"] += v["trials"]
    exp = db.q("SELECT success FROM guru_experiments WHERE student_id=?", (student_id,))
    if exp:                                    # hands-on success is evidence for visual reasoning (half weight)
        acc["visual"]["lift"] += 0.5 * sum((e["success"] or 0) - 0.5 for e in exp)
        acc["visual"]["n"] += len(exp) // 2
    deb = [json.loads(r["skills"]) for r in db.q("SELECT skills FROM guru_debates WHERE student_id=? AND done=1", (student_id,))]
    if deb:
        hits = sum(sum(1 for v in d.values() if v) for d in deb)
        total = sum(len(d) for d in deb) or 1
        acc["verbal"]["lift"] += (hits / total - 0.5) * len(deb)
        acc["verbal"]["n"] += len(deb)
    scores = {}
    for m, a in acc.items():
        s = _shrunk(a["lift"], a["n"])
        scores[m] = {"modality": m, "label": MODALITIES[m], "score": round(0.5 + max(-0.5, min(0.5, s)), 3), "evidence": a["n"]}
    total = sum(a["n"] for a in acc.values())
    best = max(scores.values(), key=lambda s: (s["score"], s["evidence"]))
    inferred = best["modality"] if total >= 3 and best["score"] > 0.55 else None
    return {"scores": list(scores.values()), "inferred": inferred, "inferred_label": MODALITIES.get(inferred), "evidence": total}


def error_tendencies(db: DB, student_id: str, rows: list[dict]) -> list[dict]:
    wrong = [r for r in rows if not r["correct"] and r["evidence"] != "dont_know"]
    counts = {k: {"id": k, "label": v, "count": 0, "examples": []} for k, v in TENDENCIES.items()}

    def add(k: str, r: dict) -> None:
        counts[k]["count"] += 1
        if r["response"] and len(counts[k]["examples"]) < 3:
            counts[k]["examples"].append({"question": r["question"], "said": r["response"]})
    for r in wrong:
        for mid in r["matches"]:
            m = M.BY_ID.get(mid)
            if not m:
                continue
            add("confuses_scale" if mid in SCALE_MISCONCEPTIONS else CATEGORY_TENDENCY.get(m.category, "wrong_rule"), r)
        if r["evidence"] == "slip":
            add("arithmetic_slips", r)
        if r["evidence"] == "unexplained" and r["heard"] and r["question"]:
            try:
                heard = F(r["heard"])
            except (ValueError, ZeroDivisionError):
                continue
            numbers = {F(x) for x in re.findall(r"\d+", r["question"])}
            if heard in numbers:                        # repeated a number straight from the question
                add("pattern_guessing", r)
    n = max(1, len(rows))
    out = [dict(v, rate=round(v["count"] / n, 3)) for v in counts.values()]
    return sorted(out, key=lambda x: -x["count"])


def calibration(rows: list[dict]) -> dict:
    """Stated confidence against accuracy. Buckets: unsure (< 0.4), hedged (0.4-0.7), confident (> 0.7)."""
    buckets = {"unsure": [], "hedged": [], "confident": []}
    for r in rows:
        c = r["confidence"] if r["confidence"] is not None else 0.85
        buckets["unsure" if c < 0.4 else "hedged" if c <= 0.7 else "confident"].append((c, r["correct"]))
    n = sum(len(b) for b in buckets.values())
    if n < 4:
        return {"score": None, "label": "Not enough answers yet", "answers": n, "buckets": {}}
    ece = sum(len(b) / n * abs(sum(c for c, _ in b) / len(b) - sum(k for _, k in b) / len(b)) for b in buckets.values() if b)
    acc = {k: (round(sum(x for _, x in b) / len(b), 3) if b else None) for k, b in buckets.items()}
    conf_acc = acc["confident"]
    over = conf_acc is not None and conf_acc < 0.6
    under = (acc["unsure"] or 0) >= 0.7 or (acc["hedged"] or 0) >= 0.9
    score = max(0.0, 1 - 2 * ece)
    label = ("Over-confident: often sure when wrong" if over else
             "Under-confident: right more often than you think" if under else
             "Well calibrated: knows when unsure" if score >= 0.7 else "Calibration still settling")
    return {"score": round(score, 3), "ece": round(ece, 3), "label": label, "answers": n,
            "buckets": {k: {"answers": len(b), "accuracy": acc[k]} for k, b in buckets.items()},
            "wrong_while_confident": sum(1 for c, k in buckets["confident"] if not k)}


def retention(db: DB, student_id: str) -> dict:
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    items = [{"concept_id": c, "name": curriculum.BY_ID[c]["name"], "half_life_days": round(model.s[c].stability * math.log(2), 1),
              "reviews": model.s[c].n} for c in g.ids if model.s[c].n > 0]
    items.sort(key=lambda x: x["half_life_days"])
    mean = round(sum(i["half_life_days"] for i in items) / len(items), 1) if items else None
    return {"items": items, "mean_half_life_days": mean, "fastest_fading": items[0] if items else None}


def compute(db: DB, student_id: str) -> dict:
    if not db.one("SELECT 1 FROM students WHERE id=?", (student_id,)):
        raise KeyError(student_id)
    memory.ensure(db)
    rows = attempts.rows(db, student_id)
    style = reasoning_style(db, student_id)
    tend = error_tendencies(db, student_id, rows)
    cal = calibration(rows)
    ret = retention(db, student_id)
    resp = sorted(interventions.stats(db, student_id).values(), key=lambda v: -v["lift"])
    insights = []
    if style["inferred"]:
        best = max((v for v in resp if v["modality"] == style["inferred"]), key=lambda v: v["lift"], default=None)
        insights.append(f"{MODALITIES[style['inferred']]} explanations have produced the clearest learning gains"
                        + (f" ({best['label'].lower()}: {best['successes']}/{best['trials']} next items right)." if best and best["trials"] else "."))
    top = [t for t in tend if t["count"] >= 2]
    if top:
        insights.append(f"Most common error pattern: {top[0]['label'].lower()} ({top[0]['count']} times).")
    if cal["score"] is not None:
        insights.append(cal["label"] + ".")
    if ret["fastest_fading"]:
        f = ret["fastest_fading"]
        insights.append(f"Fades fastest: {f['name'].lower()} (half-life about {f['half_life_days']} days).")
    return {"student_id": student_id, "answers": len(rows), "reasoning_style": style, "error_tendencies": tend,
            "learning_response": resp, "calibration": cal, "retention": ret, "insights": insights,
            "recommended_style": interventions.preferred(db, student_id),
            "note": "Inferred from answers and measured learning gains, not from asking how you like to learn."}
