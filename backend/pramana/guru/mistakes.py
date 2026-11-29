"""Explain My Mistake: a private, student-owned history of how their reasoning developed.

For each misconception Guru ever raised for the student:

    believed      what the student's answers showed they believed (the buggy rule, in words)
    revealed by   the student's actual response, and the question it answered
    challenged    how Guru challenged it (the follow-up or explanation that came next)
    corrected     whether a later discriminating item was answered correctly
    independent   whether the student now applies the concept on new items without help

and an invitation to re-test it: "Three weeks ago, you believed that adding two fractions meant
adding their denominators. Let's see how you solve it now."
"""
from __future__ import annotations

import json
import time

from ..db import DB
from . import attempts, memory, misconceptions as M
from .curriculum import BY_ID
from .radar import ago

MOVE_WORDS = {"probe": "asked a follow-up question built so that your rule and the correct rule give different answers",
              "remediate": "explained the rule on your own numbers, then checked with a new question",
              "conflict": "asked a question where your rule gives a result you could see was impossible",
              "ask_reasoning": "asked you to walk through your steps"}


def _find_turns(db: DB, student_id: str, utterance: str) -> tuple[dict | None, dict | None, dict | None]:
    """The student turn that said `utterance`, the Guru question before it and the Guru reply after it."""
    row = db.one("SELECT * FROM guru_turns WHERE student_id=? AND role='student' AND text=? ORDER BY id LIMIT 1", (student_id, utterance))
    if not row:
        return None, None, None
    before = db.one("SELECT * FROM guru_turns WHERE student_id=? AND role='guru' AND id<? ORDER BY id DESC LIMIT 1", (student_id, row["id"]))
    after = db.one("SELECT * FROM guru_turns WHERE student_id=? AND role='guru' AND id>? ORDER BY id LIMIT 1", (student_id, row["id"]))
    return row, before, after


def history(db: DB, student_id: str, lang: str = "en") -> list[dict]:
    memory.ensure(db)
    out = []
    now = time.time()
    hyps = db.q("SELECT * FROM guru_hypotheses WHERE student_id=? ORDER BY first_seen", (student_id,))
    for h in hyps:
        d = json.loads(h["data"])
        if not d.get("items_matched") and h["status"] not in ("confirmed", "suspected"):
            continue
        m = M.BY_ID.get(h["misconception_id"])
        if not m:
            continue
        utter = d.get("utterances") or []
        said, question, reply = _find_turns(db, student_id, utter[0]) if utter else (None, None, None)
        move = (json.loads(reply["meta"]).get("move") or {}) if reply else {}
        phase = reply["phase"] if reply else None
        how = MOVE_WORDS.get("conflict" if phase == "conflict" else move.get("action", ""), "talked it through with you")
        later = [r for r in attempts.rows(db, student_id, m.concept) if r["ts"] > (h["last_seen"] or 0) - 1]
        probes = [r for r in attempts.rows(db, student_id, m.concept) if r["probe_for"] == m.id]
        corrected = h["status"] in ("resolved", "ruled_out") or any(r["correct"] for r in probes[-2:])
        after_fix = [r for r in later if r["source"] in ("lesson", "transfer", "radar", "debate", "working")]
        independent_n = sum(r["correct"] for r in after_fix[-4:])
        independent = corrected and len(after_fix) >= 2 and independent_n >= max(2, len(after_fix[-4:]) - 1)
        when = said["ts"] if said else h["first_seen"]
        days = (now - when) / 86400
        when_txt = ago(days, lang)
        belief = m.name[0].lower() + m.name[1:]
        invite = (f"{when_txt[0].upper() + when_txt[1:]}, your answers showed this belief: {belief} ({m.belief}). Let's see how you solve it now."
                  if lang == "en" else f"{when_txt[0].upper() + when_txt[1:]}, aapke jawab se laga ki aap maante the: {belief} ({m.belief}). Dekhte hain ab kaise karte ho.")
        out.append({"misconception_id": m.id, "name": m.name, "belief": m.belief, "concept_id": m.concept, "concept": BY_ID[m.concept]["name"],
                    "status": h["status"], "posterior": round(h["posterior"], 3), "first_seen": when, "days_ago": round(days, 1),
                    "revealed_by": {"said": said["text"] if said else (utter[0] if utter else None), "question": question["text"] if question else None},
                    "challenged": {"how": how, "guru_said": reply["text"] if reply else None},
                    "corrected": corrected, "independent": independent,
                    "since": {"answers": len(after_fix), "correct": sum(r["correct"] for r in after_fix)},
                    "all_said": utter, "invite": invite,
                    "stage": "applies independently" if independent else "corrected" if corrected else
                             "being worked on" if h["status"] in ("confirmed", "suspected") else "noticed once"})
    out.sort(key=lambda x: -x["first_seen"])
    return out
