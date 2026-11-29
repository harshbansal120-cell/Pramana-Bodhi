"""The attempt log: one row per answered item, whatever screen it came from.

The lesson, the transfer test, the forgetting radar, experiments, debate and the working checker
all write here, so Learning DNA, the cognitive twin, the transfer score and the counterfactual
teaching engine read one consistent record of what the student actually did.
"""
from __future__ import annotations

import json
import time

from ..db import DB
from . import memory
from .diagnosis import Evidence, fingerprint
from .problems import Problem

ANSWER_KINDS = ("correct", "misconception", "slip", "unexplained", "dont_know")
STATED_CONFIDENCE = {"hedged": 0.5, "plain": 0.85}


def record(db: DB, student_id: str, pr: Problem, ev: Evidence, source: str, response: str = "", lang: str = "en",
           confidence: float | None = None) -> int | None:
    """Store one answered item. Speech problems and missing numbers are not answers and are skipped."""
    if ev.kind not in ANSWER_KINDS:
        return None
    memory.ensure(db)
    if confidence is None:
        confidence = 0.1 if ev.kind == "dont_know" else STATED_CONFIDENCE["hedged" if ev.hedged else "plain"]
    rid = db.x(
        "INSERT INTO guru_attempts(student_id, ts, concept_id, kind, context, difficulty, evidence, correct, hedged, confidence, "
        "fingerprint, probe_for, source, question, response, heard, matches, lang) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (student_id, time.time(), pr.concept, pr.kind, pr.context, pr.difficulty, ev.kind, int(ev.kind == "correct"),
         int(ev.hedged), confidence, fingerprint(pr), pr.probe_for, source, pr.text, response, ev.heard,
         json.dumps(sorted(set(ev.matches) | set(ev.reasoning))), lang))
    from ..core import events                   # milestones and shared state, for every source of evidence
    events.on_evidence(db, student_id, pr.concept, ev.kind == "correct", source)
    return rid


def rows(db: DB, student_id: str, concept: str | None = None, source: str | None = None, limit: int = 2000) -> list[dict]:
    memory.ensure(db)
    sql, args = "SELECT * FROM guru_attempts WHERE student_id=?", [student_id]
    if concept:
        sql += " AND concept_id=?"
        args.append(concept)
    if source:
        sql += " AND source=?"
        args.append(source)
    out = db.q(sql + " ORDER BY id DESC LIMIT ?", (*args, limit))[::-1]
    for r in out:
        r["matches"] = json.loads(r["matches"] or "[]")
    return out
