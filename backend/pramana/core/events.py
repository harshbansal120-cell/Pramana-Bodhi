"""The synchronisation hub: every new piece of evidence flows through here, from every part of Pramana.

`guru.attempts.record` (used by lessons, homework, transfer tests, memory checks, Classroom Mode, group practice,
offline sync, phone calls, written working, debates and mixed revision) calls `on_evidence`; teach-back calls
`on_teachback`; Classroom Mode calls `on_lesson_end`. From here the shared state is updated once:

    milestones   first mastery of a concept, a misconception corrected, a concept applied somewhere new, an idea
                 explained in own words (shown to the student; summarised for teachers and parents)
    lessons      each class session is logged with who took part (participation, catch-up, effectiveness)

Every derived view (ledger, gaps, journey, copilot, parent weekly, outcomes) reads the same tables, so the student, the
teacher and the parent always see one consistent picture.
"""
from __future__ import annotations

import json
import time

from ..db import DB
from ..guru import curriculum, misconceptions as M
from ..service import load_model, today
from . import store


def on_evidence(db: DB, student_id: str, concept: str, correct: bool, source: str) -> list[str]:
    """Called after every recorded answer. Returns the texts of any new milestones (never raises)."""
    try:
        from . import motivation

        store.ensure(db)
        new = []
        if correct and concept in curriculum.BY_ID:
            model = load_model(db, student_id, curriculum.graph())
            if model.p_now(concept, today()) >= 0.85 and model.s[concept].n >= 3:
                text = f"Mastered {curriculum.BY_ID[concept]['name'].lower()}"
                if motivation.milestone(db, student_id, "mastered", concept, text):
                    new.append(text)
            if source == "transfer":
                text = f"Used {curriculum.BY_ID[concept]['name'].lower()} in a new situation"
                if motivation.milestone(db, student_id, "transfer", concept, text):
                    new.append(text)
        for h in db.q("SELECT misconception_id FROM guru_hypotheses WHERE student_id=? AND status='resolved'", (student_id,)):
            m = M.BY_ID.get(h["misconception_id"])
            if m and motivation.milestone(db, student_id, "mistake_fixed", m.id, f"No longer makes the mistake: {m.name.lower()}"):
                new.append(f"No longer makes the mistake: {m.name.lower()}")
        return new
    except Exception:
        return []


def on_teachback(db: DB, student_id: str, concept: str, score: float) -> None:
    try:
        from . import motivation

        if score >= 0.67 and concept in curriculum.BY_ID:
            motivation.milestone(db, student_id, "explained", concept, f"Explained {curriculum.BY_ID[concept]['name'].lower()} in own words")
    except Exception:
        pass


def on_lesson_end(db: DB, session: dict) -> None:
    """Log a Classroom Mode session: who took part, how the class did (participation, catch-up, effectiveness)."""
    try:
        store.ensure(db)
        h = session.get("history", [])
        parts = sorted({a["student_id"] for a in session.get("all_answers", []) if a.get("student_id")})
        db.x("INSERT INTO core_lessons(class_id, owner, concept_id, started, ended, rounds, participants, correct, answers, misconceptions) "
             "VALUES(?,?,?,?,?,?,?,?,?,?)",
             (session.get("class_id"), session.get("owner"), session.get("concept"), session.get("started") or time.time(), time.time(), len(h),
              json.dumps(parts), sum(x["correct"] for x in h), sum(x["answered"] for x in h),
              json.dumps(sorted({m for x in h for m in x["misconceptions"]}))))
    except Exception:
        pass
