"""Educational outcome analytics: is Pramana actually helping children learn?

Not onboarding counts, questions answered, time in the app or chats. Instead:
    mastery_improvement     average mastery gain per student-concept (first estimate -> latest)
    delayed_retention       accuracy on memory checks taken a week or more after the last practice
    transfer                accuracy in unfamiliar settings
    misconception_resolution share of confirmed misconceptions later corrected
    independence            hint use per answer, early vs. recent (falling = more independent)
    recovery                students who started in the bottom quarter: how far they have come
    participation_equity    how evenly answering is spread across students (1 = perfectly even)
Cohorts ("pilot", "comparison") can be tagged to compare outcomes in school pilots. Reported numbers are measurements
of this data, not proof of long-term effect; controlled pilots are the way to establish that.
"""
from __future__ import annotations

import json
import time

from ..db import DB
from ..guru import curriculum
from . import store


def _students(db: DB, class_id: str | None, cohort: str | None) -> list[str]:
    store.ensure(db)
    if class_id:
        ids = [r["student_id"] for r in db.q("SELECT student_id FROM school_enrolments WHERE class_id=?", (class_id,))]
    else:
        ids = [r["student_id"] for r in db.q("SELECT DISTINCT student_id FROM guru_attempts")]
    if cohort:
        tagged = {r["student_id"] for r in db.q("SELECT student_id FROM core_cohorts WHERE cohort=?", (cohort,))}
        ids = [i for i in ids if i in tagged]
    return ids


def compute(db: DB, class_id: str | None = None, cohort: str | None = None) -> dict:
    ids = _students(db, class_id, cohort)
    if not ids:
        return {"students": 0, "metrics": {}, "note": "No learning data yet."}
    marks = ",".join("?" * len(ids))
    gains, starts = [], {}
    for r in db.q(f"SELECT student_id, concept_id, MIN(ts) AS t0, MAX(ts) AS t1 FROM events WHERE student_id IN ({marks}) AND kind!='prerequisite' "
                  f"GROUP BY student_id, concept_id", ids):
        a = db.one("SELECT p_before FROM events WHERE student_id=? AND concept_id=? AND ts=?", (r["student_id"], r["concept_id"], r["t0"]))
        b = db.one("SELECT p_after FROM events WHERE student_id=? AND concept_id=? AND ts=?", (r["student_id"], r["concept_id"], r["t1"]))
        if a and b and r["concept_id"] in curriculum.BY_ID:
            gains.append((b["p_after"] or 0) - (a["p_before"] or 0))
            starts.setdefault(r["student_id"], []).append((a["p_before"] or 0, b["p_after"] or 0))
    att = db.q(f"SELECT student_id, source, correct, ts, concept_id FROM guru_attempts WHERE student_id IN ({marks})", ids)
    radar_rows = [a for a in att if a["source"] == "radar"]
    transfer_rows = [a for a in att if a["source"] == "transfer"]
    hyps = db.q(f"SELECT status FROM guru_hypotheses WHERE student_id IN ({marks}) AND status IN ('confirmed','resolved')", ids)
    turns = db.q(f"SELECT ts, meta FROM guru_turns WHERE student_id IN ({marks}) AND role='student'", ids)
    hint_ts = sorted(t["ts"] for t in turns if json.loads(t["meta"] or "{}").get("action") in ("hint", "simpler", "show_solution"))
    ans_ts = sorted(a["ts"] for a in att)
    if ans_ts:
        mid = ans_ts[len(ans_ts) // 2]
        early = sum(1 for h in hint_ts if h < mid) / max(1, sum(1 for a in ans_ts if a < mid))
        late = sum(1 for h in hint_ts if h >= mid) / max(1, sum(1 for a in ans_ts if a >= mid))
    else:
        early = late = None
    means = {s: sum(x[0] for x in v) / len(v) for s, v in starts.items()}
    bottom = sorted(means, key=means.get)[:max(1, len(means) // 4)] if means else []
    rec = [sum(x[1] - x[0] for x in starts[s]) / len(starts[s]) for s in bottom]
    per = {}
    for a in att:
        per[a["student_id"]] = per.get(a["student_id"], 0) + 1
    counts = [per.get(i, 0) for i in ids]
    equity = None
    if sum(counts):
        xs = sorted(counts)
        n = len(xs)
        gini = sum((2 * (i + 1) - n - 1) * x for i, x in enumerate(xs)) / (n * sum(xs))
        equity = round(1 - gini, 3)
    pct = lambda rows: round(sum(r["correct"] for r in rows) / len(rows), 3) if rows else None   # noqa: E731
    metrics = {
        "mastery_improvement": {"value": round(sum(gains) / len(gains), 3) if gains else None, "n": len(gains), "meaning": "average mastery gain per student-concept"},
        "delayed_retention": {"value": pct(radar_rows), "n": len(radar_rows), "meaning": "accuracy on memory checks after time away"},
        "transfer": {"value": pct(transfer_rows), "n": len(transfer_rows), "meaning": "accuracy in unfamiliar settings"},
        "misconception_resolution": {"value": round(sum(1 for h in hyps if h["status"] == "resolved") / len(hyps), 3) if hyps else None, "n": len(hyps),
                                     "meaning": "share of confirmed misconceptions later corrected"},
        "independence": {"value": None if early is None else round(early - late, 3), "early_hints_per_answer": early and round(early, 3),
                         "recent_hints_per_answer": late and round(late, 3), "meaning": "fall in hint use per answer (positive = more independent)"},
        "recovery": {"value": round(sum(rec) / len(rec), 3) if rec else None, "n": len(rec), "meaning": "mastery gain of students who started in the bottom quarter"},
        "participation_equity": {"value": equity, "n": len(ids), "meaning": "how evenly answering is spread (1 = even)"},
    }
    return {"students": len(ids), "cohort": cohort, "metrics": metrics,
            "note": "Measurements of this school's data. Use controlled pilots to establish long-term learning effects."}


def tag_cohort(db: DB, student_ids: list[str], cohort: str) -> int:
    store.ensure(db)
    for s in student_ids:
        db.x("INSERT OR REPLACE INTO core_cohorts(student_id, cohort, since) VALUES(?,?,?)", (s, cohort, time.time()))
    return len(student_ids)


def compare(db: DB, a: str = "pilot", b: str = "comparison") -> dict:
    return {a: compute(db, cohort=a), b: compute(db, cohort=b)}
