"""Learning path compiler: a curriculum becomes an executable network, not a PDF split into pages.

compile(concept) gives, for one concept: learning objectives, prerequisites, explanations (the pictured explainer and
analogies), examples, activities, questions (the Bloom ladder), assessments (oral, transfer, retrieval) and remediation
(one remedy per known misconception). personal(student, target) turns the network into the student's own ordered path:
mastered steps are skipped, weak prerequisites come first, and each step names the teaching strategy most likely to work
for this student (from Learning DNA).

Teacher-uploaded material: compile_source() maps a processed source onto concepts and prerequisites as a DRAFT path the
teacher reviews and approves before students follow it.
"""
from __future__ import annotations

from ..db import DB
from ..guru import contexts, curriculum, interventions, misconceptions as M, problems as P, teach
from ..service import load_model, today
from . import questions as Q


def compile(concept: str, lang: str = "en") -> dict:
    if concept not in curriculum.BY_ID:
        raise KeyError(concept)
    info = curriculum.BY_ID[concept]
    g = curriculum.graph()
    misc = M.for_kind(P.KIND[concept])
    return {
        "concept_id": concept, "name": info["name"], "chapter": info.get("ncert"), "grade": info["grade"],
        "objectives": [f"Explain {info['name'].lower()} in their own words", f"Solve {info['name'].lower()} problems correctly",
                       f"Apply {info['name'].lower()} in an unfamiliar setting"] + [f"Avoid: {m.name.lower()}" for m in misc[:2]],
        "prerequisites": [{"concept_id": p, "name": curriculum.BY_ID[p]["name"]} for p in g.prereqs[concept]],
        "leads_to": [{"concept_id": c, "name": curriculum.BY_ID[c]["name"]} for c in g.children[concept]],
        "explanations": {"pictured": teach.designed(concept, lang, "kitchen", seed=1),
                         "analogies": {c: a for c in ("cricket", "market", "kitchen", "farm") if (a := contexts.analogy(concept, c, lang))}},
        "activities": [m.activity for m in misc[:3]] + ["Hands-on experiment in Mind Lab", "Group practice on a shared tablet"],
        "questions": [{"level": q["cognitive_skill"], "question": q["question"]} for q in Q.ladder(concept, lang, 1)],
        "assessments": ["oral questions that tell each misconception apart", "transfer test in an unfamiliar setting", "retrieval check before it fades",
                        "teach-back: explain it in your own words"],
        "remediation": [{"misconception": m.name, "belief": m.belief, "activity": m.activity} for m in misc],
    }


def personal(db: DB, student_id: str, target: str) -> dict:
    if target not in curriculum.BY_ID:
        raise KeyError(target)
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    best = interventions.preferred(db, student_id)
    steps = []
    for c in [c for c in g.ids if c in g.ancestors(target) or c == target]:
        p = model.p_now(c, t)
        status = "mastered" if p >= 0.85 else "learn" if model.s[c].n == 0 else "strengthen"
        steps.append({"concept_id": c, "name": curriculum.BY_ID[c]["name"], "mastery": round(p, 3), "status": status,
                      "strategy": interventions.STYLES[best]["label"] if best else "Pictured explanation, then guided practice"})
    todo = [s for s in steps if s["status"] != "mastered"]
    if todo:
        todo[0]["current"] = True
    return {"target": curriculum.BY_ID[target]["name"], "steps": steps, "remaining": len(todo)}


def compile_source(db: DB, source_id: str) -> dict:
    """A teacher's uploaded material -> draft path over the concepts it teaches (status 'draft' until approved)."""
    rows = db.q("SELECT uc.concept_id, SUM(uc.score) AS s FROM unit_concepts uc JOIN units u ON u.id=uc.unit_id WHERE u.source_id=? "
                "GROUP BY uc.concept_id ORDER BY s DESC LIMIT 12", (source_id,))
    names = {r["id"]: r["name"] for r in db.q("SELECT id, name FROM concepts")}
    pre = {}
    for r in db.q("SELECT * FROM prereqs"):
        pre.setdefault(r["concept_id"], []).append(r["prereq_id"])
    guru = [c for c in (db.get_kv(f"guru:source_concepts:{source_id}") or []) if c in curriculum.BY_ID]
    status = "approved" if db.get_kv(f"core:path_approved:{source_id}") else "draft"
    return {"source_id": source_id, "status": status,
            "concepts": [{"concept_id": r["concept_id"], "name": names.get(r["concept_id"], r["concept_id"]),
                          "prerequisites": [names.get(p, p) for p in pre.get(r["concept_id"], [])]} for r in rows],
            "maths_paths": [compile(c) for c in guru],
            "note": "Draft from the uploaded material; approve it before students follow it."}


def approve_source(db: DB, source_id: str, teacher_id: str | None = None) -> dict:
    db.set_kv(f"core:path_approved:{source_id}", {"by": teacher_id})
    return {"source_id": source_id, "status": "approved"}
