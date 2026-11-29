"""Teacher copilot: classroom intelligence and workload automation, with the teacher always in charge.

    recommendations   actions, not just charts: "18 of 40 are struggling with equivalent fractions; before fraction
                      addition, revisit them with visual models"
    participation     who has and has not answered in recent class sessions (quieter students included)
    effectiveness     did students improve after a lesson or a style of explanation? (to learn what works, never to rank
                      or judge teachers)
    weekly_report     a class summary written for the teacher
    parent_drafts     draft progress updates per student, sent only after the teacher confirms
    revision_drafts   revision homework for students whose concepts are fading, published only after confirmation
"""
from __future__ import annotations

import json
import time

from ..agent import messages as MSG
from ..db import DB
from ..guru import curriculum, interventions, radar, teacher as TS
from ..service import load_model, today
from . import motivation, parent as PB, store


def _roster(db: DB, class_id: str | None) -> list[dict]:
    if class_id:
        return db.q("SELECT s.id, s.name FROM school_enrolments e JOIN students s ON s.id=e.student_id WHERE e.class_id=?", (class_id,))
    return db.q("SELECT DISTINCT s.id, s.name FROM students s JOIN guru_attempts a ON a.student_id=s.id")


def recommendations(db: DB, class_id: str | None = None) -> list[dict]:
    g = curriculum.graph()
    t = today()
    roster = _roster(db, class_id)
    n = len(roster)
    if not n:
        return []
    struggling: dict[str, list[str]] = {}
    for s in roster:
        m = load_model(db, s["id"], g)
        for c in g.ids:
            if m.s[c].n > 0 and m.p_now(c, t) < 0.6:
                struggling.setdefault(c, []).append(s["name"])
    recs = []
    for c, names in sorted(struggling.items(), key=lambda x: -len(x[1])):
        if len(names) < max(2, n * 0.2):
            continue
        nxt = [d for d in g.children[c]]
        text = (f"{len(names)} of {n} students are struggling with {curriculum.BY_ID[c]['name'].lower()}. "
                + (f"Before starting {curriculum.BY_ID[nxt[0]]['name'].lower()}, consider revisiting it using visual models."
                   if nxt else "Consider a short re-teach with a different explanation."))
        recs.append({"concept_id": c, "students": names, "count": len(names), "of": n, "text": text,
                     "actions": [{"kind": "lesson_plan", "concept_id": c}, {"kind": "worksheet", "concept_id": c, "group": "support"}]})
    ov = TS.overview(db)
    for m in ov["misconceptions"][:2]:
        if m["confirmed"] >= 2:
            recs.append({"concept_id": m["concept_id"], "count": m["confirmed"], "of": n, "students": [s["name"] for s in m["students"] if s["status"] == "confirmed"],
                         "text": f"{m['confirmed']} students hold the misconception '{m['name'].lower()}'. Suggested: {m['activity']}", "actions": []})
    return recs[:6]


def participation(db: DB, class_id: str | None = None, days: int = 14) -> dict:
    store.ensure(db)
    roster = _roster(db, class_id)
    since = time.time() - days * 86400
    lessons = db.q("SELECT participants FROM core_lessons WHERE started>=?" + (" AND class_id=?" if class_id else ""),
                   (since, class_id) if class_id else (since,))
    counts = {s["id"]: 0 for s in roster}
    for L in lessons:
        for sid in json.loads(L["participants"]):
            if sid in counts:
                counts[sid] += 1
    for s in roster:                                     # group-practice turns on shared tablets count as participation too
        counts[s["id"]] += db.one("SELECT COUNT(*) AS n FROM guru_attempts WHERE student_id=? AND ts>=? AND source='group'",
                                  (s["id"], since))["n"]
    silent = [s["name"] for s in roster if counts[s["id"]] == 0]
    return {"sessions": len(lessons), "students": len(roster), "answered_in_class": sum(1 for v in counts.values() if v),
            "not_participated": silent, "per_student": [{"name": s["name"], "times": counts[s["id"]]} for s in roster],
            "note": "Invite the quieter students first in the next session." if silent and lessons else None}


def effectiveness(db: DB, class_id: str | None = None) -> dict:
    """Mastery before vs. after each class lesson (participants only), and which explanation styles led to learning."""
    store.ensure(db)
    out = []
    for L in db.q("SELECT * FROM core_lessons" + (" WHERE class_id=?" if class_id else "") + " ORDER BY started DESC LIMIT 20",
                  (class_id,) if class_id else ()):
        before, after = [], []
        for sid in json.loads(L["participants"]):
            b = db.one("SELECT p_before FROM events WHERE student_id=? AND concept_id=? AND ts>=? ORDER BY ts LIMIT 1", (sid, L["concept_id"], L["started"]))
            a = db.one("SELECT p_after FROM events WHERE student_id=? AND concept_id=? ORDER BY ts DESC LIMIT 1", (sid, L["concept_id"]))
            if b and a:
                before.append(b["p_before"] or 0)
                after.append(a["p_after"] or 0)
        if before:
            out.append({"concept": curriculum.BY_ID.get(L["concept_id"], {}).get("name", L["concept_id"]), "date": time.strftime("%d %b", time.localtime(L["started"])),
                        "students": len(before), "before": round(sum(before) / len(before), 3), "after": round(sum(after) / len(after), 3),
                        "change": round((sum(after) - sum(before)) / len(before), 3)})
    styles = sorted(interventions.stats(db).values(), key=lambda v: -v["lift"])
    return {"lessons": out, "explanation_styles": [s for s in styles if s["trials"]],
            "note": "To learn what works for this class. Not a measure of the teacher."}


def weekly_report(db: DB, class_id: str | None = None) -> dict:
    roster = _roster(db, class_id)
    week = time.time() - 7 * 86400
    g = curriculum.graph()
    t = today()
    newly, support, answers = [], [], 0
    for s in roster:
        answers += db.one("SELECT COUNT(*) AS n FROM guru_attempts WHERE student_id=? AND ts>=?", (s["id"], week))["n"]
        for m in db.q("SELECT text FROM core_milestones WHERE student_id=? AND ts>=? AND kind='mastered'", (s["id"], week)):
            newly.append(f"{s['name']}: {m['text']}")
        e = motivation.engagement(db, s["id"])
        if e["level"] != "engaged":
            support.append({"name": s["name"], "signals": e["signals"]})
    recs = recommendations(db, class_id)
    lines = [f"{len(roster)} students answered {answers} questions this week."]
    if newly:
        lines.append(f"{len(newly)} new concept masteries.")
    if recs:
        lines.append(recs[0]["text"])
    if support:
        lines.append(f"{len(support)} student(s) may need a personal check-in.")
    return {"summary": " ".join(lines), "answers": answers, "new_masteries": newly[:12], "check_in": support, "recommendations": recs}


def parent_drafts(db: DB, class_id: str | None = None, lang: str = "en") -> list[dict]:
    """Draft weekly updates for parents. Nothing is sent until the teacher confirms (see send_drafts)."""
    out = []
    for s in _roster(db, class_id):
        parent = db.one("SELECT parent_id FROM guardianships WHERE student_id=? LIMIT 1", (s["id"],))
        w = PB.weekly(db, s["id"], lang)
        out.append({"student_id": s["id"], "name": s["name"], "parent_id": parent["parent_id"] if parent else None, "text": w["say"],
                    "can_send": bool(parent)})
    return out


def send_drafts(db: DB, drafts: list[dict], teacher_id: str | None = None) -> dict:
    sent = 0
    for d in drafts:
        if d.get("parent_id") and d.get("text"):
            MSG.send(db, student_id=d["student_id"], parent_id=d["parent_id"], direction="to_parent", text=d["text"], kind="progress",
                     urgency="normal", summary=f"Weekly update for {d.get('name', '')}", lang="en", teacher_id=teacher_id)
            sent += 1
    return {"sent": sent}


def revision_drafts(db: DB, class_id: str, teacher_id: str | None = None) -> dict:
    """One revision assignment for the class covering the concepts that are fading for its students (draft: teacher reviews)."""
    from ..school import assign

    due: dict[str, int] = {}
    for s in _roster(db, class_id):
        for r in radar.scan(db, s["id"])["due"]:
            due[r["concept_id"]] = due.get(r["concept_id"], 0) + 1
    if not due:
        return {"assignment": None, "message": "No concept is fading for this class right now."}
    concepts = [c for c, _ in sorted(due.items(), key=lambda x: -x[1])][:3]
    a = assign.create(db, class_id, "Revision: " + ", ".join(curriculum.BY_ID[c]["name"].lower() for c in concepts), kind="worksheet",
                      concept_ids=concepts, n=6, due=time.time() + 3 * 86400, teacher_id=teacher_id)
    return {"assignment": {"id": a["id"], "title": a["title"], "items": len(a["items"]), "status": a["status"]},
            "fading_for": {curriculum.BY_ID[c]["name"]: n for c, n in due.items()}, "message": "Draft created; review it and publish when ready."}
