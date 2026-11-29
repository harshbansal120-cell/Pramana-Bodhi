"""Early intervention and learning recovery, and academic continuity after absence.

    remedial_path    a Class 8 student stuck on equations because of Class 6 fractions gets a short foundational path:
                     the weak prerequisites in teaching order, each with a goal, the activity, and its current status
    catch_up         a student returning after absence: lessons and homework missed, the concepts they covered, which of
                     those the next lessons depend on, and a short plan back onto the normal path
    weekly           progress week by week (answers, accuracy, mastery, hint use)
    recovery_check   a short check on the repaired concepts; passing it returns the student to the normal path
"""
from __future__ import annotations

import json
import random
import time

from ..db import DB
from ..guru import attempts, curriculum, memory, problems as P
from ..guru.diagnosis import classify
from ..guru.spoken import fmt
from ..service import load_model, save_updates, today
from . import store as cstore

GOAL = 0.7


def remedial_path(db: DB, student_id: str, target: str | None = None) -> dict:
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    if not target:
        tried = [c for c in g.ids if model.s[c].n > 0]
        target = min(tried, key=lambda c: model.p_now(c, t)) if tried else "m-lin-eq"
    open_m = {p["concept_id"]: p for p in memory.profile(db, student_id) if p["status"] in ("confirmed", "suspected")}
    chain = [c for c in g.ids if c in g.ancestors(target) or c == target]          # curriculum order is a topological order
    steps = []
    for c in chain:
        p = model.p_now(c, t)
        weak = p < GOAL or c in open_m
        if not weak and c != target:
            continue
        steps.append({"concept_id": c, "name": curriculum.BY_ID[c]["name"], "grade": curriculum.BY_ID[c]["grade"], "mastery": round(p, 3),
                      "goal": GOAL, "status": "done" if p >= GOAL and c not in open_m else "now" if not steps else "next",
                      "why": (f"fix the belief: {open_m[c]['belief']}" if c in open_m else
                              f"needed for {curriculum.BY_ID[target]['name'].lower()}" if c != target else "the goal"),
                      "activity": "explainer with pictures, 3 guided questions, then a check"})
    first = next((s for s in steps if s["status"] != "done"), None)
    if first:
        first["status"] = "now"
    foundation = [s for s in steps if s["concept_id"] != target and curriculum.BY_ID[s["concept_id"]]["grade"] < curriculum.BY_ID[target]["grade"]]
    return {"target": {"concept_id": target, "name": curriculum.BY_ID[target]["name"]}, "steps": steps,
            "foundational": bool(foundation),
            "summary": (f"Before {curriculum.BY_ID[target]['name'].lower()}, repair: " + ", ".join(s["name"].lower() for s in steps if s["concept_id"] != target and s["status"] != "done")
                        if any(s["concept_id"] != target and s["status"] != "done" for s in steps) else
                        f"Prerequisites for {curriculum.BY_ID[target]['name'].lower()} look sound.")}


def catch_up(db: DB, student_id: str, days: int = 30) -> dict:
    """What a returning student missed, what matters for what comes next, and the plan back."""
    cstore.ensure(db)
    since = time.time() - days * 86400
    absent = [r["day"] for r in db.q("SELECT day FROM school_attendance WHERE student_id=? AND status='absent' AND day>=? ORDER BY day",
                                      (student_id, time.strftime("%Y-%m-%d", time.localtime(since))))] \
        if db.one("SELECT name FROM sqlite_master WHERE name='school_attendance'") else []
    classes = [r["class_id"] for r in db.q("SELECT class_id FROM school_enrolments WHERE student_id=?", (student_id,))] \
        if db.one("SELECT name FROM sqlite_master WHERE name='school_enrolments'") else []
    missed_lessons, missed_hw = [], []
    for day in absent:
        d0 = time.mktime(time.strptime(day, "%Y-%m-%d"))
        for L in db.q("SELECT * FROM core_lessons WHERE started>=? AND started<?", (d0, d0 + 86400)):
            if L["class_id"] in classes or not L["class_id"]:
                if student_id not in json.loads(L["participants"]):
                    missed_lessons.append({"day": day, "concept_id": L["concept_id"], "name": curriculum.BY_ID.get(L["concept_id"], {}).get("name", L["concept_id"])})
        if classes:
            marks = ",".join("?" * len(classes))
            for a in db.q(f"SELECT id, title, concept_ids, due FROM school_assignments WHERE status='published' AND class_id IN ({marks}) AND published_at>=? AND published_at<?",
                          (*classes, d0, d0 + 86400)):
                done = db.one("SELECT status FROM school_submissions WHERE assignment_id=? AND student_id=?", (a["id"], student_id))
                if not done or done["status"] in ("in_progress",):
                    missed_hw.append({"id": a["id"], "title": a["title"], "concepts": json.loads(a["concept_ids"] or "[]")})
    covered = sorted({m["concept_id"] for m in missed_lessons} | {c for h in missed_hw for c in h["concepts"] if c in curriculum.BY_ID})
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    upcoming = [e for e in (db.q("SELECT title, day, concept_ids FROM school_exams WHERE day>=?", (time.strftime("%Y-%m-%d"),))
                            if db.one("SELECT name FROM sqlite_master WHERE name='school_exams'") else [])]
    needed_for = {}
    for c in covered:
        for e in upcoming:
            for target in json.loads(e["concept_ids"] or "[]"):
                if target == c or (target in g.ids and c in g.ancestors(target)):
                    needed_for.setdefault(c, []).append(e["title"])
        for d in g.descendants(c):
            if model.s[d].n == 0:
                needed_for.setdefault(c, []).append(curriculum.BY_ID[d]["name"])
                break
    plan = [{"concept_id": c, "name": curriculum.BY_ID[c]["name"], "mastery": round(model.p_now(c, t), 3),
             "why": "needed for " + ", ".join(sorted(set(needed_for[c]))[:2]) if c in needed_for else "covered while you were away",
             "status": "ok" if model.p_now(c, t) >= GOAL else "catch up"} for c in covered]
    plan.sort(key=lambda x: (x["status"] == "ok", x["concept_id"] not in needed_for))
    return {"absent_days": absent, "missed_lessons": missed_lessons, "missed_homework": missed_hw, "plan": plan,
            "ready": all(p["status"] == "ok" for p in plan),
            "summary": (f"Missed {len(absent)} day(s): {len(missed_lessons)} lesson(s) and {len(missed_hw)} homework. "
                        + (f"Catch up first on {plan[0]['name'].lower()}." if plan and plan[0]["status"] != "ok" else "Nothing important to catch up.")) if absent else
                       "No recent absences."}


def weekly(db: DB, student_id: str, weeks: int = 6) -> list[dict]:
    now = time.time()
    out = []
    for w in range(weeks - 1, -1, -1):
        a, b = now - (w + 1) * 7 * 86400, now - w * 7 * 86400
        rows = db.q("SELECT correct, evidence FROM guru_attempts WHERE student_id=? AND ts>=? AND ts<?", (student_id, a, b))
        ev = db.q("SELECT p_after FROM events WHERE student_id=? AND ts>=? AND ts<? AND kind!='prerequisite'", (student_id, a, b))
        hints = db.q("SELECT meta FROM guru_turns WHERE student_id=? AND role='student' AND ts>=? AND ts<?", (student_id, a, b))
        n_hint = sum(1 for h in hints if json.loads(h["meta"] or "{}").get("action") in ("hint", "simpler", "show_solution"))
        out.append({"week_start": time.strftime("%d %b", time.localtime(a)), "answers": len(rows),
                    "accuracy": round(sum(r["correct"] for r in rows) / len(rows), 3) if rows else None,
                    "mean_mastery": round(sum(e["p_after"] or 0 for e in ev) / len(ev), 3) if ev else None, "hints": n_hint})
    return out


def _ckey(student_id: str) -> str:
    return f"core:recovery:{student_id}"


def recovery_check(db: DB, student_id: str, concepts: list[str] | None = None, lang: str = "en") -> dict:
    path = remedial_path(db, student_id)
    concepts = concepts or [s["concept_id"] for s in path["steps"]][:3] or [path["target"]["concept_id"]]
    rng = random.Random(f"{student_id}:{time.strftime('%Y%m%d')}")
    items = [{"problem": P.make(c, 2, "neutral", lang, rng).to_dict(), "result": None} for c in concepts]
    db.set_kv(_ckey(student_id), {"items": items, "lang": lang})
    return {"items": [{"index": i, "question": P.Problem.from_dict(it["problem"]).text, "concept": curriculum.BY_ID[c]["name"]}
                      for i, (it, c) in enumerate(zip(items, concepts))]}


def answer_recovery(db: DB, student_id: str, index: int, text: str) -> dict:
    st = db.get_kv(_ckey(student_id))
    if not st or not 0 <= index < len(st["items"]):
        raise KeyError("recovery item")
    it = st["items"][index]
    pr = P.Problem.from_dict(it["problem"])
    ev = classify(pr, text)
    sc = 1.0 if ev.kind == "correct" else 0.0
    model = load_model(db, student_id, curriculum.graph())
    save_updates(db, student_id, model, model.observe(pr.concept, sc, "numeric", pr.difficulty, today(), weight=1.0, learn=False), "recovery_check", sc, text)
    attempts.record(db, student_id, pr, ev, "assessment", text, st.get("lang", "en"))
    it["result"] = "correct" if sc else "wrong"
    db.set_kv(_ckey(student_id), st)
    done = all(x["result"] for x in st["items"])
    passed = done and all(x["result"] == "correct" for x in st["items"])
    return {"index": index, "result": it["result"], "answer": fmt(pr.key), "done": done, "passed": passed,
            "message": ("Recovered: back to the normal learning path." if passed else "Keep going on the catch-up path.") if done else None}
