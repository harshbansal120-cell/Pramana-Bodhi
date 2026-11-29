"""Cognitive digital twin: a working model of what the student understands, and why.

Built from the concept graph, the prerequisite-aware learner model and the misconception engine:

    states          understood | partial | not_understood | untested, per concept
    misconceptions  each with its status, posterior and the student's own words
    dependencies    prerequisite edges, with the weak links marked
    predictions     untested or lightly-tested concepts the twin expects to be hard, and the reason

and it answers "why is this student struggling with percentages?" by tracing back through the
prerequisites to where the evidence points, quoting the student's actual responses on the way,
instead of only reporting a low score.
"""
from __future__ import annotations

from ..db import DB
from ..service import load_model, today
from . import attempts, curriculum, memory

UNDERSTOOD, PARTIAL = 0.80, 0.50


def _state(p: float, n: int, open_misc: bool) -> str:
    if n == 0:
        return "untested"
    if p >= UNDERSTOOD and not open_misc:
        return "understood"
    if p >= PARTIAL:
        return "partial"
    return "not_understood"


def build(db: DB, student_id: str) -> dict:
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    prof = memory.profile(db, student_id)
    open_by_concept: dict[str, list[dict]] = {}
    for p in prof:
        if p["status"] in ("confirmed", "suspected"):
            open_by_concept.setdefault(p["concept_id"], []).append(p)
    rows = {c: attempts.rows(db, student_id, c) for c in g.ids}
    nodes = []
    for c in g.ids:
        st = model.s[c]
        p = model.p_now(c, t)
        r = rows[c]
        nodes.append({"id": c, "name": curriculum.BY_ID[c]["name"], "topic": curriculum.BY_ID[c]["topic"], "depth": g.depth(c),
                      "mastery": round(p, 3), "attempts": st.n, "readiness": round(model.readiness(c, t), 3),
                      "state": _state(p, st.n, bool(open_by_concept.get(c))),
                      "correct": sum(x["correct"] for x in r), "answered": len(r),
                      "misconceptions": [m["misconception_id"] for m in open_by_concept.get(c, [])]})
    by_id = {n["id"]: n for n in nodes}
    edges = [{"from": p, "to": c, "weak": by_id[p]["state"] in ("not_understood", "partial") or bool(by_id[p]["misconceptions"])}
             for c, ps in g.prereqs.items() for p in ps]
    predictions = []
    for c in g.ids:
        n = by_id[c]
        if n["state"] in ("understood",) or n["attempts"] >= 3:
            continue
        pred = model.predict(c, "numeric", 2, t)
        culprits = [a for a in g.ancestors(c) if by_id[a]["misconceptions"] or (by_id[a]["attempts"] and by_id[a]["mastery"] < PARTIAL)]
        if pred < 0.5 and culprits:
            worst = min(culprits, key=lambda a: (not by_id[a]["misconceptions"], by_id[a]["mastery"]))
            predictions.append({"concept_id": c, "name": n["name"], "predicted_success": round(pred, 3), "because": worst,
                                "because_name": by_id[worst]["name"],
                                "reason": (f"it builds on {by_id[worst]['name'].lower()}, where "
                                           + (f"the misconception '{_misc_name(prof, by_id[worst]['misconceptions'][0])}' is still open"
                                              if by_id[worst]["misconceptions"] else f"mastery is {round(by_id[worst]['mastery'] * 100)}%"))})
    predictions.sort(key=lambda x: x["predicted_success"])
    counts = {s: sum(1 for n in nodes if n["state"] == s) for s in ("understood", "partial", "not_understood", "untested")}
    return {"nodes": nodes, "edges": edges, "misconceptions": prof, "predictions": predictions, "counts": counts}


def _misc_name(prof: list[dict], mid: str) -> str:
    return next((p["name"].lower() for p in prof if p["misconception_id"] == mid), mid)


def why(db: DB, student_id: str, concept: str) -> dict:
    """Trace a difficulty back through the prerequisites to the earliest concept the evidence points at."""
    if concept not in curriculum.BY_ID:
        raise KeyError(concept)
    tw = build(db, student_id)
    g = curriculum.graph()
    by_id = {n["id"]: n for n in tw["nodes"]}
    prof = tw["misconceptions"]

    def trouble(c: str) -> float:
        n = by_id[c]
        if n["misconceptions"]:
            return 2.0 - n["mastery"]                 # an open misconception is the strongest evidence
        if n["attempts"] and n["state"] in ("not_understood", "partial"):
            return 1.0 - n["mastery"]
        return 0.0

    path = [concept]
    cur = concept
    while True:
        weak = [p for p in g.prereqs[cur] if trouble(p) > 0 and p not in path]
        if not weak:
            break
        cur = max(weak, key=trouble)
        path.append(cur)
    steps = []
    for c in path:
        n = by_id[c]
        wrong = [r for r in attempts.rows(db, student_id, c) if not r["correct"]][-3:]
        mis = [p for p in prof if p["concept_id"] == c and p["status"] in ("confirmed", "suspected", "resolved")]
        steps.append({"concept_id": c, "name": n["name"], "mastery": n["mastery"], "state": n["state"], "attempts": n["attempts"],
                      "misconceptions": [{"id": m["misconception_id"], "name": m["name"], "belief": m["belief"], "status": m["status"],
                                          "posterior": m["posterior"], "said": m["utterances"][-3:]} for m in mis],
                      "responses": [{"question": r["question"], "said": r["response"], "heard": r["heard"], "evidence": r["evidence"]}
                                    for r in wrong]})
    root = steps[-1]
    target = steps[0]
    if len(steps) == 1:
        if target["misconceptions"]:
            m = target["misconceptions"][0]
            summary = (f"The difficulty with {target['name'].lower()} is within the concept itself: the answers fit the rule "
                       f"'{m['belief']}' ({m['name'].lower()}).")
        elif target["attempts"] == 0:
            summary = f"There is no evidence on {target['name'].lower()} yet."
        else:
            summary = (f"The prerequisites of {target['name'].lower()} look sound, so the difficulty is with the concept itself "
                       f"(mastery {round(target['mastery'] * 100)}%).")
    else:
        chain = " → ".join(s["name"].lower() for s in reversed(steps))
        evidence = (f"the misconception '{root['misconceptions'][0]['name'].lower()}' is {root['misconceptions'][0]['status']}"
                    if root["misconceptions"] else f"mastery is only {round(root['mastery'] * 100)}%")
        summary = (f"The difficulty with {target['name'].lower()} most likely starts earlier, in {root['name'].lower()}, where {evidence}. "
                   f"Chain of dependencies: {chain}.")
    return {"concept_id": concept, "summary": summary, "path": steps, "root_cause": root["concept_id"],
            "note": "An inference from recorded answers and the prerequisite graph, not a certainty."}
