"""Teacher Intelligence Studio.

Everything here is computed from stored evidence: mastery rows, confirmed hypotheses and the
student turns that support them. A teacher's spoken question is matched to one of a small set
of intents and answered with numbers from those tables, never with generated claims, so every
sentence can be traced back to students' recorded answers.
"""
from __future__ import annotations

import json
import random
import re

from ..db import DB
from ..service import load_model, today
from . import curriculum, memory, misconceptions as M, problems as P
from .spoken import fmt


def _students(db: DB, demo: bool | None = None) -> list[dict]:
    memory.ensure(db)
    rows = db.q("SELECT DISTINCT s.* FROM students s JOIN guru_turns t ON t.student_id=s.id ORDER BY s.name")
    demo_ids = set(db.get_kv("guru:demo_students", []) or [])
    for r in rows:
        r["demo"] = r["id"] in demo_ids
    return rows


def overview(db: DB) -> dict:
    """Class-wide picture: struggling concepts, misconceptions with evidence, gaps, groups."""
    g = curriculum.graph()
    t = today()
    studs = _students(db)
    n = len(studs)
    per_concept = {c: {"concept_id": c, "name": curriculum.BY_ID[c]["name"], "topic": curriculum.BY_ID[c]["topic"],
                       "struggling": 0, "mastered": 0, "attempted": 0, "mean": 0.0} for c in g.ids}
    students_out = []
    gaps: dict[tuple[str, str], int] = {}
    for s in studs:
        model = load_model(db, s["id"], g)
        row = {"id": s["id"], "name": s["name"], "language": s["language"], "demo": s["demo"], "mastery": {}, "attempts": {}}
        prof = memory.profile(db, s["id"])
        open_misc = {p["concept_id"] for p in prof if p["status"] in ("confirmed", "suspected")}
        row["struggling"] = []
        for c in g.ids:
            p = model.p_now(c, t)
            row["mastery"][c] = round(p, 3)
            row["attempts"][c] = model.s[c].n
            pc = per_concept[c]
            pc["mean"] += p / max(1, n)
            if model.s[c].n > 0:
                pc["attempted"] += 1
                if p < 0.6 or c in open_misc:          # low mastery, or an unresolved misconception on this concept
                    pc["struggling"] += 1
                    row["struggling"].append(c)
                    weak_pre = [q for q in g.prereqs[c] if model.p_now(q, t) < 0.6 and model.s[q].n > 0]
                    for q in weak_pre:
                        gaps[(c, q)] = gaps.get((c, q), 0) + 1
                if p >= 0.85:
                    pc["mastered"] += 1
        row["confirmed"] = [p["misconception_id"] for p in prof if p["status"] == "confirmed"]
        row["suspected"] = [p["misconception_id"] for p in prof if p["status"] == "suspected"]
        attempted = [row["mastery"][c] for c in g.ids if model.s[c].n > 0]
        row["mean"] = round(sum(attempted) / len(attempted), 3) if attempted else None
        row["group"] = ("support" if row["confirmed"] or (row["mean"] is not None and row["mean"] < 0.5)
                        else "extend" if row["mean"] is not None and row["mean"] >= 0.8 else "on-track")
        students_out.append(row)

    mis_rows = db.q("SELECT h.misconception_id, h.student_id, h.status, h.posterior, h.data, s.name FROM guru_hypotheses h "
                    "JOIN students s ON s.id=h.student_id WHERE h.status IN ('confirmed','suspected','resolved')")
    mis: dict[str, dict] = {}
    for r in mis_rows:
        m = M.BY_ID.get(r["misconception_id"])
        if not m:
            continue
        e = mis.setdefault(m.id, {"misconception_id": m.id, "name": m.name, "belief": m.belief, "category": m.category,
                                  "concept_id": m.concept, "concept": curriculum.BY_ID[m.concept]["name"],
                                  "confirmed": 0, "suspected": 0, "resolved": 0, "students": [], "evidence": [],
                                  "activity": m.activity})
        e[r["status"]] += 1
        e["students"].append({"name": r["name"], "status": r["status"], "posterior": round(r["posterior"], 2)})
        for u in json.loads(r["data"]).get("utterances", [])[-2:]:
            if len(e["evidence"]) < 4:
                e["evidence"].append({"student": r["name"], "said": u})
    misconceptions = sorted(mis.values(), key=lambda e: (-e["confirmed"], -e["suspected"]))
    alerts = db.q("SELECT a.*, s.name FROM guru_alerts a JOIN students s ON s.id=a.student_id WHERE a.resolved=0 ORDER BY a.ts DESC")
    for a in alerts:
        a["misconception"] = M.BY_ID[a["misconception_id"]].name if a["misconception_id"] in M.BY_ID else a["misconception_id"]
    return {
        "students": n, "concepts": sorted(per_concept.values(), key=lambda c: -c["struggling"]),
        "misconceptions": misconceptions,
        "gaps": [{"concept": curriculum.BY_ID[c]["name"], "prerequisite": curriculum.BY_ID[q]["name"], "students": k}
                 for (c, q), k in sorted(gaps.items(), key=lambda x: -x[1])],
        "roster": students_out, "alerts": alerts,
        "groups": {gname: [s["name"] for s in students_out if s["group"] == gname] for gname in ("support", "on-track", "extend")},
        "demo": any(s["demo"] for s in students_out),
    }


def student_detail(db: DB, student_id: str) -> dict:
    s = db.one("SELECT * FROM students WHERE id=?", (student_id,))
    if not s:
        raise KeyError(student_id)
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    turns = db.q("SELECT role, text, ts, concept_id, phase, meta FROM guru_turns WHERE student_id=? ORDER BY id DESC LIMIT 40", (student_id,))
    for r in turns:
        r["meta"] = json.loads(r["meta"])
    return {"student": s, "profile": memory.profile(db, student_id),
            "mastery": [{"concept_id": c, "name": curriculum.BY_ID[c]["name"], "mastery": round(model.p_now(c, t), 3),
                         "attempts": model.s[c].n} for c in g.ids],
            "turns": turns[::-1]}


def practice_set(db: DB, concept: str, group: str = "on-track", n: int = 5, context: str = "neutral",
                 lang: str = "en", misconception: str | None = None, seed: int | None = None) -> dict:
    """Differentiated practice: easier and discriminating items for support, harder for extension. Keys computed by code."""
    rng = random.Random(seed)
    difficulty = {"support": 1, "on-track": 2, "extend": 3}.get(group, 2)
    items, avoid = [], []
    for i in range(n):
        try:
            pr = P.make(concept, difficulty, context, lang, rng, probe_for=misconception if group == "support" else None, avoid=avoid)
        except RuntimeError:
            pr = P.make(concept, difficulty, context, lang, rng, avoid=avoid)
        avoid.append(pr.params)
        items.append({"question": pr.text, "answer": fmt(pr.key), "solution": P.solution(pr, lang),
                      "catches": [M.BY_ID[k].name for k in pr.bugs]})
    return {"concept": curriculum.BY_ID[concept]["name"], "group": group, "difficulty": difficulty, "items": items}


def oral_assessment(concept: str, n: int = 4, lang: str = "en", seed: int | None = None) -> list[dict]:
    """An oral test: one question per applicable misconception, each built to tell that rule apart from the truth."""
    rng = random.Random(seed)
    kind = P.KIND[concept]
    out = []
    for m in M.for_kind(kind)[:n]:
        try:
            pr = P.make(concept, 2, "neutral", lang, rng, probe_for=m.id)
        except RuntimeError:
            continue
        out.append({"question": pr.text, "answer": fmt(pr.key), "if_student_says": fmt(pr.key.__class__(pr.bugs[m.id])),
                    "that_means": m.name})
    return out


# --------------------------------------------------------------------------- spoken questions

INTENTS = [
    ("misconceptions", ["misconception", "mistake", "galti", "wrong belief", "error"]),
    ("struggling", ["struggl", "difficult", "hard", "weak", "mushkil", "kamzor", "problem"]),
    ("who", ["which students", "who needs", "who is", "kaun", "kis student", "which student"]),
    ("gaps", ["prerequisite", "gap", "foundation", "basic", "root cause"]),
    ("practice", ["practice", "worksheet", "exercise", "homework", "questions for"]),
    ("progress", ["progress", "improv", "compare", "how is the class", "how are", "overall"]),
]


def _find_concept(q: str) -> str | None:
    low = q.lower()
    for c in curriculum.CONCEPTS:
        if c["name"].lower() in low:
            return c["id"]
    return curriculum.match_topic(low)


def ask(db: DB, question: str) -> dict:
    """Answer a teacher's question about the class from stored evidence. Returns {answer, data, intent}."""
    from .simulator import parse_question, simulate

    sim_q = parse_question(question)
    if sim_q:
        res = simulate(db, sim_q["concept"], sim_q["minutes"])
        return {"intent": "simulate", "answer": res["summary"] + " These are estimates, not guaranteed outcomes.", "data": {"simulation": res}}
    ov = overview(db)
    low = question.lower()
    intent = next((name for name, words in INTENTS if any(w in low for w in words)), "struggling")
    n = ov["students"]
    if n == 0:
        return {"intent": intent, "answer": "No student has had a Guru lesson yet, so there is nothing to report.", "data": {}}
    concept = _find_concept(low)
    student = next((s for s in ov["roster"] if s["name"].lower() in low), None)
    if student:
        conf = [M.BY_ID[m].name.lower() for m in student["confirmed"]]
        weak = sorted(((c, p) for c, p in student["mastery"].items() if p < 0.6), key=lambda x: x[1])[:3]
        parts = [f"{student['name']} is in the {student['group']} group."]
        if conf:
            parts.append("Confirmed misconceptions: " + "; ".join(conf) + ".")
        if weak:
            parts.append("Weakest concepts: " + ", ".join(f"{curriculum.BY_ID[c]['name'].lower()} ({round(p * 100)}%)" for c, p in weak) + ".")
        return {"intent": "student", "answer": " ".join(parts), "data": student}
    if intent == "misconceptions":
        rows = [m for m in ov["misconceptions"] if not concept or m["concept_id"] == concept][:3]
        if not rows:
            return {"intent": intent, "answer": "No misconception has been confirmed yet. Guru confirms one only after a follow-up question.", "data": {}}
        top = rows[0]
        ans = (f"Out of {n} students, {top['confirmed']} show the misconception '{top['name'].lower()}' "
               f"({top['concept'].lower()})" + (f", and {top['suspected']} more are suspected" if top["suspected"] else "") + ". ")
        if len(rows) > 1:
            ans += "Next: " + "; ".join(f"{r['name'].lower()} ({r['confirmed']} confirmed)" for r in rows[1:]) + ". "
        ans += f"Suggested activity: {top['activity']}"
        return {"intent": intent, "answer": ans, "data": rows}
    if intent == "who":
        target = concept
        names = [s["name"] for s in ov["roster"] if (target and target in s["struggling"]) or (not target and s["group"] == "support")]
        what = curriculum.BY_ID[target]["name"].lower() if target else "extra support"
        return {"intent": intent, "answer": f"{len(names)} of {n} students need help with {what}: " + (", ".join(names[:12]) or "none") + ".",
                "data": names}
    if intent == "gaps":
        if not ov["gaps"]:
            return {"intent": intent, "answer": "No prerequisite gap stands out yet.", "data": []}
        gp = ov["gaps"][0]
        who = "1 student who struggles" if gp["students"] == 1 else f"{gp['students']} students who struggle"
        return {"intent": intent, "answer": f"{who} with {gp['concept'].lower()} {'is' if gp['students'] == 1 else 'are'} also weak in its "
                                             f"prerequisite, {gp['prerequisite'].lower()}. Teaching that first is likely to help.",
                "data": ov["gaps"][:5]}
    if intent == "practice":
        c = concept or ov["concepts"][0]["concept_id"]
        sets = {grp: practice_set(db, c, grp, 3, seed=7) for grp in ("support", "on-track", "extend")}
        return {"intent": intent, "answer": f"Here are three practice sets for {curriculum.BY_ID[c]['name'].lower()}: easier ones that "
                                             f"target the common mistakes, standard ones, and harder ones for students ready to extend. "
                                             f"Every answer key is computed, not generated.", "data": sets}
    if intent == "progress":
        mastered = sum(c["mastered"] for c in ov["concepts"])
        g = ov["groups"]
        return {"intent": intent, "answer": f"{len(g['extend'])} students are ready to extend, {len(g['on-track'])} are on track and "
                                             f"{len(g['support'])} need support. Across all concepts there are {mastered} mastered "
                                             f"student-concept pairs.", "data": g}
    # struggling (default)
    cs = [c for c in ov["concepts"] if c["struggling"] > 0 and (not concept or c["concept_id"] == concept)]
    if not cs:
        return {"intent": intent, "answer": "No concept has a group of struggling students yet.", "data": []}
    top = cs[0]
    ans = f"Out of {n} students, {top['struggling']} appear to struggle with {top['name'].lower()}."
    if len(cs) > 1:
        ans += f" {cs[1]['struggling']} also show difficulties with {cs[1]['name'].lower()}."
    return {"intent": intent, "answer": ans, "data": cs[:5]}
