"""AI-generated learning materials for a chapter, aligned to the approved curriculum and checked by the QA engine.

For a concept (or a whole topic such as "Fractions"):
    simplified explanation · illustrated notes (the explainer's pictured steps) · concept map · flashcards ·
    graded worksheets (foundation / intermediate / advanced) · real-life examples · chapter summary · oral quiz ·
    revision sheet

Everything maths is generated from computed problems, so answer keys cannot drift. "Explain at my level" (Class 5,
Class 8...) changes language and the size of the example numbers, never the concept.
"""
from __future__ import annotations

import random

from ..db import DB
from ..guru import contexts, curriculum, misconceptions as M, problems as P, teach, teacher as TS
from ..guru.lingua import GLOSSARY
from ..guru.spoken import fmt
from . import qa


def at_level(concept: str, grade: int, lang: str = "en", context: str = "kitchen", seed: int | None = None) -> dict:
    """'Explain this like I'm in Class 5': short sentences for lower classes (and model-adapted wording when a model is
    configured, number-checked). The concept and the computed numbers do not change."""
    card = teach.creative(concept, lang, context, None, None, seed, grade=grade)
    if grade <= 6 and card.get("source") != "creative":
        for s in card["steps"]:
            s["say"] = " ".join(x.strip() + "." for x in s["say"].replace(";", ".").split(".") if x.strip())
    card["grade"] = grade
    card["qa"] = qa.card(card, grade)
    return card


def pack(db: DB, concept: str, lang: str = "en", seed: int | None = 7) -> dict:
    if concept not in curriculum.BY_ID:
        raise KeyError(concept)
    info = curriculum.BY_ID[concept]
    rng = random.Random(seed)
    g = curriculum.graph()
    card = teach.designed(concept, lang, "kitchen", seed=seed)
    misc = M.for_kind(P.KIND[concept])
    terms = [t for t in GLOSSARY if t in (info["name"] + " " + info["summary"]).lower()][:6]
    examples = []
    for ctx in ("cricket", "market", "kitchen", "farm"):
        an = contexts.analogy(concept, ctx, lang)
        pr = P.make(concept, 2, ctx, lang, rng)
        if pr.context == ctx:
            examples.append({"setting": contexts.CONTEXTS[ctx]["label"], "analogy": an, "problem": pr.text, "answer": fmt(pr.key)})
    quick = []
    for _ in range(3):
        pr = P.make(concept, 1, "neutral", lang, rng)
        quick.append({"q": pr.text, "a": fmt(pr.key), "how": P.solution(pr, lang)})
    out = {
        "concept_id": concept, "title": info["name"], "chapter": info.get("ncert"),
        "simplified": info["summary"] + " " + (contexts.analogy(concept, "neutral", lang) or ""),
        "illustrated_notes": card,
        "concept_map": {"nodes": [{"id": c, "name": curriculum.BY_ID[c]["name"], "role": "this" if c == concept else "needs" if c in g.ancestors(concept) else "leads to"}
                                  for c in [concept, *sorted(g.ancestors(concept)), *sorted(g.descendants(concept))]],
                        "edges": [{"from": p, "to": c} for c, ps in g.prereqs.items() for p in ps if {c, p} & ({concept} | g.ancestors(concept) | g.descendants(concept))]},
        "flashcards": [{"front": f"What does '{t}' mean?", "back": GLOSSARY[t].get("hinglish", t)} for t in terms]
                      + [{"front": f"Common mistake: {m.name}?", "back": f"Wrong rule: {m.belief}. Fix: see the worked example."} for m in misc[:4]],
        "worksheets": {lvl: TS.practice_set(db, concept, grp, 5, "neutral", lang, seed=seed)["items"]
                       for lvl, grp in (("foundation", "support"), ("intermediate", "on-track"), ("advanced", "extend"))},
        "real_life": examples,
        "summary": {"big_idea": info["summary"], "steps": [s["say"] for s in card["steps"]], "mistakes": [m.belief for m in misc[:3]]},
        "oral_quiz": TS.oral_assessment(concept, 4, lang, seed=seed),
        "revision_sheet": {"remember": info["summary"], "quick_questions": quick, "avoid": [m.name for m in misc[:3]]},
    }
    texts = [out["simplified"], *[s["say"] for s in card["steps"]]]
    out["qa"] = qa.report([c for t in texts for c in qa.text(t, info["grade"] + 1)] +
                          [c for lvl in out["worksheets"].values() for it in lvl for c in qa.text(it["question"], info["grade"] + 1)])
    return out
