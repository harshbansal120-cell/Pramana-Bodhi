"""Educational intelligence over the school records: what to learn today, how the student is learning, and who needs help.

    study_time        minutes of real activity per day (lesson turns, chat, homework, radar checks), grouped into sessions
    learning_signals  per topic: accuracy, procedural vs conceptual understanding, retention, response time, repeated
                      mistakes, hint dependency, confidence calibration (only where there is evidence for it)
    summary           "Aarav understands X and Y but consistently struggles with Z" in plain words, with the evidence
    risk              explainable at-risk indicators (overdue work, attendance, persisting misconceptions, falling
                      mastery, heavy hint use, inactivity) and a recommended teacher action
    interventions     the class list of those, which the teacher reviews before anything reaches a parent
    today             "aaj mujhe kya padhna chahiye?": pending homework, fading concepts, exams, the next concept

These measure learning-related signals only. They never label a child or make psychological claims, and every
indicator carries the evidence behind it so the teacher can check and dismiss it.
"""
from __future__ import annotations

import hashlib
import json
import statistics
import time

from ..agent import messages as MSG
from ..db import DB
from ..guru import attempts, curriculum, memory, radar
from ..service import load_model, today
from . import assign, store

SESSION_GAP = 10 * 60          # a pause longer than this starts a new study session
MIN_PER_EVENT = 1.0             # each isolated piece of activity counts as at least one minute


def _activity_ts(db: DB, student_id: str, since: float) -> list[float]:
    ts = [r["ts"] for r in db.q("SELECT ts FROM guru_turns WHERE student_id=? AND role='student' AND ts>=?", (student_id, since))]
    ts += [r["ts"] for r in db.q("SELECT ts FROM chats WHERE student_id=? AND role='user' AND ts>=?", (student_id, since))]
    ts += [r["ts"] for r in db.q("SELECT ts FROM events WHERE student_id=? AND ts>=? AND kind NOT IN ('prerequisite')", (student_id, since))]
    ts += [r["ts"] for r in db.q("SELECT ts FROM school_activity WHERE student_id=? AND ts>=?", (student_id, since))]
    return sorted(ts)


def study_time(db: DB, student_id: str, days: int = 7) -> dict:
    store.ensure(db)
    since = time.time() - days * 86400
    ts = _activity_ts(db, student_id, since)
    per_day: dict[str, float] = {}
    sessions = 0
    start = prev = None
    for t in ts + [None]:
        if t is not None and prev is not None and t - prev <= SESSION_GAP:
            prev = t
            continue
        if start is not None:
            day = store.today_str(start)
            per_day[day] = per_day.get(day, 0) + max(MIN_PER_EVENT, (prev - start) / 60 + MIN_PER_EVENT)
            sessions += 1
        start = prev = t
    total = round(sum(per_day.values()))
    return {"minutes": total, "sessions": sessions, "days_active": len(per_day),
            "per_day": {k: round(v) for k, v in sorted(per_day.items())}, "days": days}


# --------------------------------------------------------------------------- learning signals

def _turn_signals(db: DB, student_id: str) -> dict[str, dict]:
    """Response time and hint dependency per concept, from the lesson transcript."""
    rows = db.q("SELECT role, ts, concept_id, phase, meta FROM guru_turns WHERE student_id=? ORDER BY id DESC LIMIT 1500", (student_id,))[::-1]
    out: dict[str, dict] = {}
    asked_at = None
    hints = 0
    for r in rows:
        c = r["concept_id"]
        meta = json.loads(r["meta"] or "{}")
        if r["role"] == "guru":
            asked_at = r["ts"]
            mv = (meta.get("move") or {}).get("action")
            if mv in ("scaffold",):
                hints += 1
            continue
        if not c:
            continue
        d = out.setdefault(c, {"times": [], "answers": 0, "after_hint": 0})
        act = meta.get("action")
        if act in ("hint", "simpler", "show_solution", "dont_know"):
            hints += 1
            continue
        if asked_at and r["phase"] in ("answer", "probe", "recheck", "revisit"):
            dt = r["ts"] - asked_at
            if 0.5 < dt < 300:
                d["times"].append(dt)
            d["answers"] += 1
            if hints:
                d["after_hint"] += 1
            hints = 0
    return out


def learning_signals(db: DB, student_id: str) -> list[dict]:
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    turns = _turn_signals(db, student_id)
    rad = {r["concept_id"]: r for r in radar.scan(db, student_id)["items"]}
    prof = memory.profile(db, student_id)
    out = []
    for c in g.ids:
        rows = attempts.rows(db, student_id, c)
        if not rows and model.s[c].n == 0:
            continue
        proc = [r for r in rows if r["source"] in ("lesson", "homework", "radar", "working")]
        concept_ev = [r for r in rows if r["source"] in ("transfer", "debate")]
        conflict = db.q("SELECT correct FROM events WHERE student_id=? AND concept_id=? AND kind='guru_conflict'", (student_id, c))
        concept_scores = [r["correct"] for r in concept_ev] + [e["correct"] or 0 for e in conflict]
        ts = turns.get(c, {})
        conf = [r for r in rows if r["confidence"] is not None]
        repeated = [p for p in prof if p["concept_id"] == c and p["items"] >= 2 and p["status"] in ("confirmed", "suspected")]
        out.append({
            "concept_id": c, "name": curriculum.BY_ID[c]["name"], "topic": curriculum.BY_ID[c]["topic"],
            "mastery": round(model.p_now(c, t), 3), "answers": len(rows),
            "accuracy": round(sum(r["correct"] for r in rows) / len(rows), 3) if rows else None,
            "procedural": round(sum(r["correct"] for r in proc) / len(proc), 3) if proc else None,
            "conceptual": round(sum(concept_scores) / len(concept_scores), 3) if concept_scores else None,
            "retention": rad.get(c, {}).get("recall"),
            "half_life_days": rad.get(c, {}).get("half_life_days"),
            "response_time_s": round(statistics.median(ts["times"]), 1) if ts.get("times") else None,
            "hint_dependency": round(ts["after_hint"] / ts["answers"], 3) if ts.get("answers") else None,
            "repeated_mistakes": [p["name"] for p in repeated],
            "confidence_gap": round(sum(r["confidence"] for r in conf) / len(conf) - sum(r["correct"] for r in conf) / len(conf), 3)
            if len(conf) >= 3 else None,
        })
    return out


def summary(db: DB, student_id: str) -> dict:
    """'Aarav understands X but consistently struggles with Y' from the evidence, never a bare score."""
    s = db.one("SELECT name FROM students WHERE id=?", (student_id,))
    if not s:
        raise KeyError(student_id)
    sig = learning_signals(db, student_id)
    name = s["name"].replace(" (demo)", "")
    strong = [x for x in sig if x["mastery"] >= 0.8 and not x["repeated_mistakes"] and x["answers"]]
    weak = sorted([x for x in sig if x["answers"] and (x["mastery"] < 0.6 or x["repeated_mistakes"])],
                  key=lambda x: (not x["repeated_mistakes"], x["mastery"]))
    parts = []
    if strong:
        parts.append(f"{name} understands " + " and ".join(x["name"].lower() for x in strong[:2]))
    if weak:
        w = weak[0]
        why = (f" (answers repeatedly follow the rule: {w['repeated_mistakes'][0].lower()})" if w["repeated_mistakes"]
               else f" (mastery {round(w['mastery'] * 100)}%" + (f", relies on hints in {round(w['hint_dependency'] * 100)}% of answers" if
                                                                   (w["hint_dependency"] or 0) >= 0.4 else "") + ")")
        parts.append(("but consistently struggles with " if strong else f"{name} consistently struggles with ") + w["name"].lower() + why)
        if w["procedural"] is not None and w["conceptual"] is not None and w["procedural"] - w["conceptual"] >= 0.3:
            parts.append("can follow the procedure but not yet explain or transfer it")
    text = (" ".join(parts[:2]) + (f"; {parts[2]}" if len(parts) > 2 else "") + ".") if parts else f"Not enough evidence about {name} yet."
    return {"student_id": student_id, "text": text[0].upper() + text[1:], "strong": [x["name"] for x in strong],
            "struggling": [x["name"] for x in weak[:3]], "signals": sig}


# --------------------------------------------------------------------------- risk and interventions

def risk(db: DB, student_id: str) -> dict:
    store.ensure(db)
    reasons, score = [], 0
    hw = assign.for_student(db, student_id)
    overdue = [a for a in hw if a["overdue"]]
    if overdue:
        score += min(3, len(overdue))
        reasons.append(f"{len(overdue)} overdue assignment{'s' if len(overdue) > 1 else ''} ({', '.join(a['title'] for a in overdue[:2])})")
    att = store.attendance_summary(db, student_id, 21)
    if att["rate"] is not None and att["days_marked"] >= 3 and att["rate"] < 0.75:
        score += 2
        reasons.append(f"attendance {round(att['rate'] * 100)}% over the last {att['days_marked']} marked days")
    alerts = db.q("SELECT note FROM guru_alerts WHERE student_id=? AND resolved=0", (student_id,))
    if alerts:
        score += 2
        reasons.append("a misconception persisted after re-teaching: " + alerts[0]["note"])
    week = time.time() - 7 * 86400
    ev = db.q("SELECT ts, correct FROM events WHERE student_id=? AND correct IS NOT NULL AND ts>=?", (student_id, time.time() - 21 * 86400))
    recent = [e["correct"] for e in ev if e["ts"] >= week]
    earlier = [e["correct"] for e in ev if e["ts"] < week]
    if len(recent) >= 5 and len(earlier) >= 5 and sum(recent) / len(recent) < sum(earlier) / len(earlier) - 0.2:
        score += 1
        reasons.append(f"accuracy fell from {round(100 * sum(earlier) / len(earlier))}% to {round(100 * sum(recent) / len(recent))}% this week")
    sig = learning_signals(db, student_id)
    heavy = [x for x in sig if (x["hint_dependency"] or 0) >= 0.5 and x["answers"] >= 4]
    if heavy:
        score += 1
        reasons.append(f"needs hints for most answers in {heavy[0]['name'].lower()}")
    last = _activity_ts(db, student_id, time.time() - 30 * 86400)
    if store.classes_of_student(db, student_id) and (not last or time.time() - last[-1] > 7 * 86400):
        score += 1
        reasons.append("no learning activity in the last 7 days" if last else "no learning activity yet")
    level = "high" if score >= 4 else "medium" if score >= 2 else "low"
    weak = [x for x in sig if x["repeated_mistakes"] or (x["answers"] and x["mastery"] < 0.5)]
    rec = None
    if level != "low":
        if weak:
            rec = (f"A short one-to-one on {weak[0]['name'].lower()}" +
                   (f", starting from the belief '{weak[0]['repeated_mistakes'][0].lower()}'" if weak[0]["repeated_mistakes"] else "") + ".")
        elif overdue:
            rec = "Check in about the overdue work and agree a new date."
        else:
            rec = "A quick check-in conversation about how learning is going."
    return {"student_id": student_id, "level": level, "score": score, "reasons": reasons, "recommendation": rec,
            "note": "Learning-related signals only; review before acting."}


def _key(student_id: str, reasons: list[str]) -> str:
    return hashlib.sha1((student_id + "|" + "|".join(sorted(reasons))).encode()).hexdigest()[:16]


def interventions(db: DB, class_id: str | None = None, include_reviewed: bool = False) -> list[dict]:
    store.ensure(db)
    ids = [s["id"] for s in store.roster(db, class_id)] if class_id else \
        [r["id"] for r in db.q("SELECT DISTINCT s.id FROM students s JOIN school_enrolments e ON e.student_id=s.id")]
    out = []
    for sid in ids:
        r = risk(db, sid)
        if r["level"] == "low":
            continue
        k = _key(sid, r["reasons"])
        st = db.one("SELECT * FROM school_interventions WHERE key=?", (k,))
        status = st["status"] if st else "open"
        if status in ("dismissed", "notified", "reviewed") and not include_reviewed:
            continue
        name = db.one("SELECT name FROM students WHERE id=?", (sid,))["name"]
        out.append({**r, "key": k, "name": name, "status": status, "summary": summary(db, sid)["text"]})
    return sorted(out, key=lambda x: -x["score"])


def review_intervention(db: DB, key: str, student_id: str, action: str, teacher_id: str | None = None, note: str = "") -> dict:
    """The teacher decides: 'reviewed' (will act), 'dismissed' (not a concern), or 'notify' (tell the parent, plainly)."""
    store.ensure(db)
    status = {"notify": "notified", "dismiss": "dismissed", "review": "reviewed"}.get(action, action)
    sent = None
    if action == "notify":
        parent = db.one("SELECT parent_id FROM guardianships WHERE student_id=? LIMIT 1", (student_id,))
        if not parent:
            raise ValueError("no parent is linked to this student yet")
        r = risk(db, student_id)
        name = db.one("SELECT name FROM students WHERE id=?", (student_id,))["name"]
        text = note or (f"{name} could use some extra support right now. " + ("We noticed: " + "; ".join(r["reasons"][:2]) + ". " if r["reasons"] else "")
                        + (f"Plan: {r['recommendation']}" if r["recommendation"] else ""))
        sent = MSG.send(db, student_id=student_id, parent_id=parent["parent_id"], direction="to_parent", text=text,
                        kind="concern", urgency="normal", summary=f"Extra support suggested for {name}", lang="en", teacher_id=teacher_id)
    db.x("INSERT OR REPLACE INTO school_interventions(key, student_id, status, note, reviewed_by, ts) VALUES(?,?,?,?,?,?)",
         (key, student_id, status, note, teacher_id, time.time()))
    return {"key": key, "status": status, "message": sent}


# --------------------------------------------------------------------------- what to study today

def today_plan(db: DB, student_id: str, lang: str = "en") -> dict:
    hi = lang in ("hi", "hinglish")
    items = []
    now = time.time()
    for a in assign.for_student(db, student_id):
        if a["status"] in ("not_started", "in_progress"):
            due_days = (a["due"] - now) / 86400 if a["due"] else None
            pri = 0 if a["overdue"] else 1 if (due_days is not None and due_days <= 2) else 3
            items.append({"kind": "homework", "priority": pri, "id": a["id"], "title": a["title"],
                          "why": ("overdue" if a["overdue"] else f"due in {max(0, round(due_days))} day(s)" if due_days is not None else "assigned"),
                          "action": {"view": "today", "assignment": a["id"]}})
    for r in radar.scan(db, student_id)["due"][:2]:
        items.append({"kind": "revise", "priority": 2, "concept_id": r["concept_id"], "title": r["name"],
                      "why": f"learned {round(r['days_since'])} days ago and starting to fade (recall {round(r['recall'] * 100)}%)",
                      "action": {"view": "lab", "radar": r["concept_id"]}})
    for e in store.upcoming_exams(db, student_id)[:2]:
        days = (time.mktime(time.strptime(e["day"], "%Y-%m-%d")) - now) / 86400
        if days <= 10:
            items.append({"kind": "exam", "priority": 1 if days <= 3 else 2, "title": e["title"], "why": f"exam on {e['day']}",
                          "concept_ids": json.loads(e["concept_ids"] or "[]")})
    content = store.content_for_student(db, student_id)
    opened = {r["ref"] for r in db.q("SELECT ref FROM school_activity WHERE student_id=? AND kind='content_open'", (student_id,))}
    fresh = [c for c in content if str(c["id"]) not in opened]
    if fresh:
        c = fresh[0]
        items.append({"kind": "read", "priority": 3, "id": c["id"], "title": c["title"], "why": f"new material from {c['class_name']}",
                      "action": {"view": "today", "content": c["id"]}})
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    nxt = model.select([c for c in g.ids if c != "m-arith"], today())
    items.append({"kind": "learn", "priority": 4, "concept_id": nxt, "title": curriculum.BY_ID[nxt]["name"],
                  "why": "the next concept you are ready for", "action": {"view": "lesson", "concept": nxt}})
    items.sort(key=lambda x: x["priority"])
    top = items[:3]
    if hi:
        say = "Aaj ke liye: " + "; ".join(f"{i['title']} ({_why_hi(i)})" for i in top) + ". Kahan se shuru karein?"
    else:
        say = "Today I suggest: " + "; ".join(f"{i['title']} ({i['why']})" for i in top) + ". Where shall we start?"
    return {"items": items, "say": say}


def _why_hi(i: dict) -> str:
    return {"homework": "homework", "revise": "bhool na jao isliye dohrao", "exam": "exam aa raha hai", "read": "nayi padhai",
            "learn": "agla topic"}.get(i["kind"], i["why"])


# --------------------------------------------------------------------------- class trend

def class_trend(db: DB, class_id: str, weeks: int = 6) -> list[dict]:
    ids = [s["id"] for s in store.roster(db, class_id)]
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    since = time.time() - weeks * 7 * 86400
    rows = db.q(f"SELECT ts, correct FROM events WHERE student_id IN ({marks}) AND correct IS NOT NULL AND ts>=?", (*ids, since))
    out = []
    for w in range(weeks):
        a, b = since + w * 7 * 86400, since + (w + 1) * 7 * 86400
        vals = [r["correct"] for r in rows if a <= r["ts"] < b]
        out.append({"week_start": store.today_str(a), "accuracy": round(sum(vals) / len(vals), 3) if vals else None, "answers": len(vals)})
    return out


def student_school_snapshot(db: DB, student_id: str) -> dict:
    """What the parent and student assistants may say about school: homework, attendance, time, exams, feedback, support."""
    hw = assign.for_student(db, student_id)
    st = study_time(db, student_id, 7)
    att = store.attendance_summary(db, student_id, 30)
    r = risk(db, student_id)
    return {
        "classes": [c["name"] for c in store.classes_of_student(db, student_id)],
        "homework": {"pending": [a["title"] for a in hw if a["status"] in ("not_started", "in_progress") and not a["overdue"]],
                     "overdue": [a["title"] for a in hw if a["overdue"]],
                     "completed": [{"title": a["title"], "score_pct": round(a["score"] * 100) if a["score"] is not None else None}
                                   for a in hw if a["status"] in ("graded", "submitted", "needs_review")][:5]},
        "attendance_last_30_days": {"present": att["present"], "absent": att["absent"], "days_marked": att["days_marked"],
                                    "rate_pct": round(att["rate"] * 100) if att["rate"] is not None else None},
        "study_minutes_this_week": st["minutes"], "study_days_this_week": st["days_active"],
        "upcoming_exams": [{"title": e["title"], "day": e["day"]} for e in store.upcoming_exams(db, student_id)[:3]],
        "teacher_feedback": [{"text": n["text"], "from": n["teacher"], "when": store.today_str(n["ts"])} for n in store.notes_for(db, student_id, True)[:3]],
        "needs_extra_support": r["level"] != "low", "support_reasons": r["reasons"][:3],
    }
