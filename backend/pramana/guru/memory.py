"""Continuous learning memory: what Guru remembers about each student between lessons.

Stored in the same SQLite file as the rest of Pramana:

guru_hypotheses   one row per (student, misconception): posterior, status, supporting utterances
guru_turns        every spoken turn with the evidence it produced (the teacher's audit trail)
guru_alerts       misconceptions that survived remediation, for the teacher

Mastery itself stays in the shared `mastery` table, updated through `LearnerModel`.
"""
from __future__ import annotations

import json
import time

from ..db import DB
from . import misconceptions as M
from .curriculum import BY_ID
from .diagnosis import PRIOR, Diagnoser

SCHEMA = """
CREATE TABLE IF NOT EXISTS guru_hypotheses(
  student_id TEXT, misconception_id TEXT, concept_id TEXT, posterior REAL, status TEXT,
  items INTEGER, probes INTEGER, data TEXT, first_seen REAL, last_seen REAL,
  PRIMARY KEY(student_id, misconception_id));
CREATE TABLE IF NOT EXISTS guru_turns(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, ts REAL, role TEXT, text TEXT,
  concept_id TEXT, phase TEXT, meta TEXT DEFAULT '{}');
CREATE INDEX IF NOT EXISTS guru_turns_student ON guru_turns(student_id, id);
CREATE TABLE IF NOT EXISTS guru_alerts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, ts REAL, misconception_id TEXT, note TEXT, resolved INTEGER DEFAULT 0);
-- One row per answered item, from any source (lesson, transfer test, forgetting radar, experiment, debate, working).
CREATE TABLE IF NOT EXISTS guru_attempts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, ts REAL, concept_id TEXT, kind TEXT, context TEXT,
  difficulty INTEGER, evidence TEXT, correct INTEGER, hedged INTEGER, confidence REAL, fingerprint TEXT,
  probe_for TEXT, source TEXT, question TEXT, response TEXT, heard TEXT, matches TEXT DEFAULT '[]', lang TEXT);
CREATE INDEX IF NOT EXISTS guru_attempts_student ON guru_attempts(student_id, concept_id, id);
-- Counterfactual teaching engine: one row per explanation given, with the outcome on the next UNSEEN item.
CREATE TABLE IF NOT EXISTS guru_interventions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, ts REAL, concept_id TEXT, misconception_id TEXT,
  style TEXT, trigger_fp TEXT, expected REAL, outcome INTEGER, outcome_ts REAL, outcome_fp TEXT);
CREATE INDEX IF NOT EXISTS guru_interventions_student ON guru_interventions(student_id, concept_id, id);
CREATE TABLE IF NOT EXISTS guru_debates(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, ts REAL, claim_id TEXT, concept_id TEXT,
  skills TEXT DEFAULT '{}', transcript TEXT DEFAULT '[]', done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS guru_experiments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, ts REAL, exp_type TEXT, concept_id TEXT,
  success INTEGER, strategy TEXT, moves INTEGER, data TEXT DEFAULT '{}');
"""

# Every per-student table, so demo cleanup and resets stay in one place.
STUDENT_TABLES = ("guru_turns", "guru_hypotheses", "guru_alerts", "guru_attempts", "guru_interventions", "guru_debates",
                  "guru_experiments")

RELAPSE_PRIOR = 0.30          # a misconception once confirmed starts from a higher prior if it seems to return


def ensure(db: DB) -> None:
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()


def load_diagnoser(db: DB, student_id: str) -> Diagnoser:
    ensure(db)
    hyps, priors = {}, {}
    for r in db.q("SELECT * FROM guru_hypotheses WHERE student_id=?", (student_id,)):
        d = json.loads(r["data"])
        hyps[r["misconception_id"]] = d
        if r["status"] in ("resolved",):
            priors[r["misconception_id"]] = max(RELAPSE_PRIOR, r["posterior"])
    return Diagnoser(hyps, priors)


def save_diagnoser(db: DB, student_id: str, diag: Diagnoser) -> None:
    now = time.time()
    for mid, h in diag.h.items():
        old = db.one("SELECT first_seen FROM guru_hypotheses WHERE student_id=? AND misconception_id=?", (student_id, mid))
        db.x("INSERT OR REPLACE INTO guru_hypotheses(student_id, misconception_id, concept_id, posterior, status, items, probes, "
             "data, first_seen, last_seen) VALUES(?,?,?,?,?,?,?,?,?,?)",
             (student_id, mid, h.concept, h.posterior, h.status, len(h.items_matched), h.probes,
              json.dumps(h.to_dict(), ensure_ascii=False), old["first_seen"] if old else now, now))


def log_turn(db: DB, student_id: str, role: str, text: str, concept: str | None, phase: str, meta: dict | None = None) -> None:
    ensure(db)
    db.x("INSERT INTO guru_turns(student_id, ts, role, text, concept_id, phase, meta) VALUES(?,?,?,?,?,?,?)",
         (student_id, time.time(), role, text, concept, phase, json.dumps(meta or {}, ensure_ascii=False)))


def alert(db: DB, student_id: str, misconception_id: str, note: str) -> None:
    ensure(db)
    if not db.one("SELECT 1 FROM guru_alerts WHERE student_id=? AND misconception_id=? AND resolved=0", (student_id, misconception_id)):
        db.x("INSERT INTO guru_alerts(student_id, ts, misconception_id, note) VALUES(?,?,?,?)",
             (student_id, time.time(), misconception_id, note))


def resolve_alerts(db: DB, student_id: str, misconception_id: str) -> None:
    ensure(db)
    db.x("UPDATE guru_alerts SET resolved=1 WHERE student_id=? AND misconception_id=?", (student_id, misconception_id))


def profile(db: DB, student_id: str) -> list[dict]:
    """The student's misconception profile, most certain first (hypotheses still at the prior are omitted)."""
    ensure(db)
    out = []
    for r in db.q("SELECT * FROM guru_hypotheses WHERE student_id=? ORDER BY posterior DESC", (student_id,)):
        if r["status"] == "open" and r["posterior"] <= PRIOR + 1e-6:
            continue
        m = M.BY_ID.get(r["misconception_id"])
        if not m:
            continue
        d = json.loads(r["data"])
        out.append({"misconception_id": m.id, "name": m.name, "belief": m.belief, "category": m.category,
                    "concept_id": m.concept, "concept": BY_ID[m.concept]["name"], "posterior": round(r["posterior"], 3),
                    "status": r["status"], "items": r["items"], "probes": r["probes"],
                    "utterances": d.get("utterances", []), "first_seen": r["first_seen"], "last_seen": r["last_seen"]})
    return out


def revisit_candidate(db: DB, student_id: str, concept: str, model, t: float) -> dict | None:
    """A prerequisite worth revisiting before teaching `concept`: a misconception seen before, or a faded concept."""
    ensure(db)
    ancestors = model.g.ancestors(concept)
    if not ancestors:
        return None
    marks = ",".join("?" * len(ancestors))
    rows = db.q(f"SELECT * FROM guru_hypotheses WHERE student_id=? AND concept_id IN ({marks}) "
                f"AND status IN ('confirmed','resolved','suspected') ORDER BY last_seen DESC", (student_id, *ancestors))
    for r in rows:
        days = (time.time() - r["first_seen"]) / 86400
        if r["status"] != "resolved" or model.p_now(r["concept_id"], t) < 0.8:
            return {"concept": r["concept_id"], "misconception": r["misconception_id"], "days_ago": round(days, 1),
                    "status": r["status"]}
    weak = [(c, model.p_now(c, t)) for c in ancestors if model.s[c].n > 0 and model.p_now(c, t) < 0.55]
    if weak:
        c, p = min(weak, key=lambda x: x[1])
        since = t - model.s[c].last_t if model.s[c].last_t is not None else None
        return {"concept": c, "misconception": None, "days_ago": None, "status": "faded", "mastery": round(p, 2),
                "days_since": round(since, 1) if since is not None else None}
    # Forgetting radar: a learned prerequisite about to cross the retention threshold is checked BEFORE it is forgotten.
    from .radar import FADING_DAYS, LEARNED, days_to
    fading = []
    for c in ancestors:
        st = model.s[c]
        if st.n == 0 or st.last_t is None or st.p < LEARNED or t - st.last_t < 3:
            continue
        left = days_to(st.p, st.stability, t - st.last_t)
        if left <= FADING_DAYS:
            fading.append((c, left, t - st.last_t))
    if fading:
        c, left, since = min(fading, key=lambda x: x[1])
        return {"concept": c, "misconception": None, "days_ago": None, "status": "fading", "mastery": round(model.p_now(c, t), 2),
                "days_since": round(since, 1), "days_to_threshold": round(left, 1)}
    return None
