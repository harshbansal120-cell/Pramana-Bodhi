"""Intelligent lesson planning: a structured plan from the class's actual mastery, adapted during the lesson.

The teacher picks the class, concept, time and resources (blackboard, projector, tablets, phone). The plan says what
students should learn and already know (and how many of THIS class do), how to introduce it, which examples, activities
and questions to use, how to check understanding, and what to do if students struggle. During Classroom Mode, `adapt`
reads the live answers: if most of the class misses the diagnostic question, it recommends going back to the
prerequisite instead of pressing on.
"""
from __future__ import annotations

import random

from ..db import DB
from ..guru import contexts, curriculum, misconceptions as M, problems as P, teach
from ..guru.spoken import fmt
from ..service import load_model, today
from . import questions as Q


def _class_readiness(db: DB, class_id: str | None, concept: str) -> dict:
    g = curriculum.graph()
    ids = [r["student_id"] for r in db.q("SELECT student_id FROM school_enrolments WHERE class_id=?", (class_id,))] if class_id else []
    t = today()
    pres = g.prereqs[concept]
    weak_pre: dict[str, int] = {}
    knows = 0
    for sid in ids:
        m = load_model(db, sid, g)
        if m.p_now(concept, t) >= 0.85:
            knows += 1
        for p in pres:
            if m.p_now(p, t) < 0.6:
                weak_pre[p] = weak_pre.get(p, 0) + 1
    return {"students": len(ids), "already_know": knows, "weak_prerequisites": weak_pre}


def plan(db: DB, concept: str, minutes: int = 40, class_id: str | None = None, resources: list[str] | None = None,
         lang: str = "en", seed: int | None = 3) -> dict:
    if concept not in curriculum.BY_ID:
        raise KeyError(concept)
    resources = [r.lower() for r in (resources or ["blackboard"])]
    info = curriculum.BY_ID[concept]
    g = curriculum.graph()
    rng = random.Random(seed)
    ready = _class_readiness(db, class_id, concept)
    n = max(1, ready["students"])
    weak = sorted(ready["weak_prerequisites"].items(), key=lambda x: -x[1])
    misc = M.for_kind(P.KIND[concept])
    card = teach.designed(concept, lang, "kitchen", seed=seed)
    diag_c = weak[0][0] if weak else (g.prereqs[concept][0] if g.prereqs[concept] else concept)
    diag = P.make(diag_c, 1, "neutral", lang, rng)
    exit_items = [P.make(concept, d, "neutral", lang, rng) for d in (1, 2, 3)]
    ladder = Q.ladder(concept, lang, seed)
    remediate_time = 8 if weak and weak[0][1] / n >= 0.3 else 0
    t_intro, t_examples, t_activity = 8, 7, max(8, minutes - 8 - 7 - 7 - 5 - remediate_time)
    activities = []
    if "projector" in resources or "screen" in resources:
        activities.append("Classroom Mode on the projector: Guru explains with pictures; ask the class and record answers by name.")
    if "tablets" in resources or "tablet" in resources:
        activities.append("Group practice on shared tablets: 3-5 students per tablet, taking turns; each answer saved to the student.")
    if misc:
        activities.append(f"Hands-on: {misc[0].activity}")
    if "phone" in resources:
        activities.append("Homework by phone call for students without a smartphone (Basic Phone Mode).")
    if not activities:
        activities.append("Board work in pairs: one solves aloud, the partner checks each step.")
    sections = [
        {"minutes": 5, "title": "Check what they already know", "do": f"Ask: {diag.text} (answer {fmt(diag.key)}).",
         "if": f"If fewer than half get it, spend {max(8, remediate_time)} minutes on {curriculum.BY_ID[diag_c]['name'].lower()} first."},
        *([{"minutes": remediate_time, "title": f"Repair the prerequisite: {curriculum.BY_ID[weak[0][0]]['name']}",
            "do": f"{weak[0][1]} of {n} students are weak here. Revisit it with a visual model before the new concept."}] if remediate_time else []),
        {"minutes": t_intro, "title": "Introduce the idea", "do": " ".join(s["say"] for s in card["steps"]),
         "visuals": [s["visual"] for s in card["steps"] if s["visual"]]},
        {"minutes": t_examples, "title": "Worked examples from daily life",
         "do": " | ".join(x for x in (contexts.analogy(concept, c, lang) for c in ("market", "cricket", "kitchen")) if x) or info["summary"]},
        {"minutes": t_activity, "title": "Activity", "do": " ".join(activities)},
        {"minutes": 7, "title": "Questions to ask (from recall to reasoning)", "questions": [{"level": q["cognitive_skill"], "q": q["question"]} for q in ladder]},
        {"minutes": 5, "title": "Check understanding (exit ticket)", "questions": [{"q": p.text, "a": fmt(p.key)} for p in exit_items]},
    ]
    return {"concept_id": concept, "title": f"{info['name']} · {minutes} minutes", "chapter": info.get("ncert"),
            "objectives": [f"Explain {info['name'].lower()} in their own words", f"Solve problems on {info['name'].lower()} correctly",
                           f"Avoid the common mistake: {misc[0].name.lower()}" if misc else "Check answers"],
            "prior_knowledge": [{"concept": curriculum.BY_ID[p]["name"], "weak_students": ready["weak_prerequisites"].get(p, 0)} for p in g.prereqs[concept]],
            "class": ready, "resources": resources, "sections": sections,
            "if_students_struggle": [f"Watch for: {m.name} ({m.belief}). Remedy: {m.activity}" for m in misc[:3]],
            "note": "A starting plan from your class's data; adapt it to your students."}


def adapt(live: dict) -> dict | None:
    """During Classroom Mode: if most of the class missed this question, recommend going back to the prerequisite."""
    t = live.get("tally") or {}
    if not t.get("answered"):
        return None
    rate = t["correct"] / t["answered"]
    concept = live.get("concept")
    pres = curriculum.graph().prereqs.get(concept, []) if concept else []
    if rate < 0.4 and pres:
        p = pres[0]
        return {"advice": "revisit_prerequisite", "concept_id": p,
                "say": f"Only {t['correct']} of {t['answered']} got it. Consider 10 minutes on {curriculum.BY_ID[p]['name'].lower()} with a visual model before continuing."}
    if rate < 0.6:
        return {"advice": "reteach", "say": "Mixed results: re-explain with a different picture, then ask a similar question."}
    if rate >= 0.85:
        return {"advice": "move_on", "say": "Most of the class has it: move to a harder question or the next idea."}
    return None
