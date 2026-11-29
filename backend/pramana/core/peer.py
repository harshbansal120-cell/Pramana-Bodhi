"""Peer learning: pair students sensibly, and Teach Your Friend.

Pairs put a student who has a concept (but has not over-practised it) with one who is still developing, never the two
weakest together; leftover students join a pair to make a three. Teach Your Friend: one student explains the concept to a
partner; the explanation is evaluated like a teach-back and the teacher gets a structured assessment.
"""
from __future__ import annotations

from ..db import DB
from ..guru import curriculum
from ..service import load_model, today
from . import teachback


def pairs(db: DB, class_id: str, concept: str, size: int = 2) -> dict:
    if concept not in curriculum.BY_ID:
        raise KeyError(concept)
    roster = db.q("SELECT s.id, s.name FROM school_enrolments e JOIN students s ON s.id=e.student_id WHERE e.class_id=?", (class_id,))
    g = curriculum.graph()
    t = today()
    scored = sorted(({"id": s["id"], "name": s["name"], "mastery": round(load_model(db, s["id"], g).p_now(concept, t), 3)} for s in roster),
                    key=lambda x: -x["mastery"])
    groups = []
    lo, hi = 0, len(scored) - 1
    while lo < hi:
        groups.append([scored[lo], scored[hi]])
        lo, hi = lo + 1, hi - 1
    if lo == hi and scored:                     # an odd one out joins the last pair (or forms a group alone)
        if groups:
            groups[-1].append(scored[lo])
        else:
            groups.append([scored[lo]])
    for gr in groups:
        gr.sort(key=lambda x: -x["mastery"])
    return {"concept": curriculum.BY_ID[concept]["name"],
            "groups": [{"explainer": gr[0], "partners": gr[1:], "activity": teachback.prompt(concept, "en", friend=gr[1]["name"].split()[0] if len(gr) > 1 else None)}
                       for gr in groups if gr],
            "note": "The student who has the idea explains; the partner asks 'why?' at each step."}


def teach_your_friend(db: DB, explainer_id: str, listener_id: str, concept: str, text: str, lang: str = "en") -> dict:
    r = teachback.evaluate(db, explainer_id, concept, text, listener_id=listener_id, lang=lang)
    names = {x["id"]: x["name"] for x in db.q("SELECT id, name FROM students WHERE id IN (?,?)", (explainer_id, listener_id))}
    return {**r, "explainer": names.get(explainer_id), "listener": names.get(listener_id),
            "for_teacher": (f"{names.get(explainer_id)} explained {curriculum.BY_ID[concept]['name'].lower()} to {names.get(listener_id)}: "
                            f"{len(r['ideas_hit'])} of {len(r['ideas_hit']) + len(r['ideas_missing'])} key ideas"
                            + (f"; missing: {r['ideas_missing'][0]}" if r["ideas_missing"] else "")
                            + (f"; said something incorrect: '{r['misconception_phrases'][0]}'" if r["misconception_phrases"] else "") + ".")}
