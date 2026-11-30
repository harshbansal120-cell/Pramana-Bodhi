"""Build the Demo Mode dataset: a fictional school, produced by the REAL Pramāṇa engine, snapshotted to JSON.

    python scripts/build_demo_data.py            -> frontend/src/demo/data.json

How it works (docs/DEMO_MODE_ARCHITECTURE.md):
  1. A fresh, temporary data folder is seeded with fictional people (never the developer or production database).
     Lessons are real simulated conversations through the Guru engine, so mastery, misconceptions, interventions,
     briefings and parent wording are genuine engine output.
  2. Every GET endpoint the demo screens call is requested in-process (FastAPI TestClient) with all AI and voice
     provider keys removed and access rules off (the snapshot is taken by this script, not by a visitor).
  3. The responses are saved as fixtures keyed by "GET /api/..". The browser-only demo answers from them, so a
     student's progress is identical on the student, teacher and parent screens: it is the same snapshot.

All names, schools and records are fictional.
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(tempfile.mkdtemp(prefix="pramana-demo-build-"))
os.environ.update(PRAMANA_DATA=str(DATA), PRAMANA_AUTH="off")
for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GNANI_API_KEY"):
    os.environ[k] = ""                                   # no provider can be reached while the snapshot is built
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from pramana.agent import messages as MSG, users  # noqa: E402
from pramana.db import get_db  # noqa: E402
from pramana.guru import simulate as SM  # noqa: E402
from pramana.school import assign, ivr, store  # noqa: E402

OUT = ROOT / "frontend" / "src" / "demo" / "data.json"
SCHOOL = "Gyan Jyoti Government School (fictional)"
ROSTER = [  # name, misconceptions given to the simulated learner, topics practised
    ("Asha Verma", ["pct-is-amount"], ["m-frac-add", "m-pct"]),
    ("Kabir Singh", [], ["m-frac-add", "m-pct"]),
    ("Diya Patel", ["add-across"], ["m-frac-add"]),
    ("Rohan Yadav", [], ["m-frac-add"]),
    ("Meera Iyer", ["add-across"], ["m-frac-add", "m-pct"]),
    ("Arjun Das", [], ["m-pct"]),
    ("Fatima Khan", [], []),
    ("Ishaan Gupta", [], []),
]


def seed(db):
    users.ensure(db)
    store.ensure(db)
    t = users.create(db, "Sunita Sharma", "teacher", "hinglish")
    c = store.create_class(db, "8", "maths", "B", teacher_id=t["id"])
    store.onboard(db, c["id"], [{"name": n, "roll_no": str(i + 1), "parent": None, "language": None} for i, (n, _, _) in enumerate(ROSTER)])
    ids = {s["name"]: s["id"] for s in store.roster(db, c["id"])}
    for i, (name, bugs, topics) in enumerate(ROSTER):
        st = SM.SimStudent(ids[name], ids[name], bugs, style="digits", lang="hinglish", rng=random.Random(100 + i), learn_rate=0.35)
        for concept in topics:
            SM.converse(db, st, concept, 8)
    day = 86400
    for back in range(6, -1, -1):                          # a week of attendance; Rohan was away twice
        d = store.today_str(time.time() - back * day)
        store.mark_attendance(db, c["id"], {sid: ("absent" if (n == "Rohan Yadav" and back in (2, 5)) else "present") for n, sid in ids.items()},
                              day=d, teacher_id=t["id"])
    hw = assign.create(db, c["id"], "Fractions practice", kind="homework", concept_ids=["m-frac-add"], n=4, teacher_id=t["id"], seed=7)
    assign.publish(db, hw["id"])
    for name in ("Kabir Singh", "Meera Iyer", "Arjun Das"):
        a = assign.get(db, hw["id"], reveal=True)
        answers = {str(i): (str(it.get("answer", "")) if name != "Meera Iyer" or i else "2/7") for i, it in enumerate(a["items"])}
        assign.submit(db, hw["id"], ids[name], answers)
    pct_hw = assign.create(db, c["id"], "Percentages: shopping problems", kind="homework", concept_ids=["m-pct"], n=4, teacher_id=t["id"], seed=8)
    assign.publish(db, pct_hw["id"])
    store.add_exam(db, c["id"], "Unit test: fractions and percentages", store.today_str(time.time() + 10 * day), ["m-frac-add", "m-pct"])
    store.add_note(db, ids["Asha Verma"], "Asha explained her fraction steps clearly in class today. Shabaash!", teacher_id=t["id"])
    store.add_content(db, c["id"], "notes", "Chapter 7: Comparing Quantities (percentages)", chapter="7", concept_ids=["m-pct"],
                      body="Percent means per hundred. 25% of 200 is 50 because 25 out of every 100 is taken twice.")
    p = users.create(db, "Meena Verma", "parent", "hinglish", [ids["Asha Verma"]])
    MSG.send(db, student_id=ids["Asha Verma"], parent_id=p["id"], direction="to_parent", teacher_id=t["id"],
             text="Asha did well in today's fractions activity. Please practise percentages with her at home this week.", lang="en")
    ivr.ensure(db)
    return {"teacher": t, "class": c, "students": ids, "parent": p, "homework": [hw["id"], pct_hw["id"]]}


def snapshot(client, ids):
    sid, tid, pid, cid = ids["students"]["Asha Verma"], ids["teacher"]["id"], ids["parent"]["id"], ids["class"]["id"]
    urls = ["/api/status", "/api/agent/status", "/api/agent/brain-health", "/api/guru/curriculum", "/api/students",
            "/api/agent/users?role=student", "/api/agent/users?role=teacher", "/api/agent/users?role=parent",
            # student (Asha)
            f"/api/agent/greet?role=student&user_id={sid}", f"/api/school/students/{sid}/today", f"/api/guru/students/{sid}/state",
            *[f"/api/core/students/{sid}/{v}" for v in ("journey", "state", "ledger", "revision", "catch-up", "remedial", "weekly", "style")],
            f"/api/core/students/{sid}/journey?seen=true",
            # teacher (Sunita)
            f"/api/agent/greet?role=teacher&user_id={tid}", f"/api/school/classes?teacher_id={tid}", "/api/school/classes", f"/api/school/classes/{cid}",
            "/api/school/interventions", f"/api/school/interventions?class_id={cid}", "/api/family/link-requests", "/api/guru/teacher/overview",
            "/api/agent/messages/teacher", f"/api/core/classes/{cid}/copilot", "/api/core/calibration", "/api/guru/teacher/sources",
            *[f"/api/guru/teacher/students/{s}" for s in ids["students"].values()],
            *[f"/api/school/assignments/{h}" for h in ids["homework"]],
            *[f"/api/school/assignments/{h}/student/{sid}" for h in ids["homework"]],
            # parent (Meena, mother of Asha)
            f"/api/agent/greet?role=parent&user_id={pid}", f"/api/agent/parent/{pid}/children", f"/api/agent/parent/{pid}/children/{sid}",
            f"/api/family/{pid}/status", f"/api/agent/messages/parent/{pid}", f"/api/agent/messages/parent/{pid}?student_id={sid}", f"/api/core/parent/{pid}/weekly/{sid}",
            f"/api/school/students/{sid}/parent-view?parent_id={pid}",
            *[f"/api/family/{pid}/child/{sid}/{v}" for v in ("overview", "journey", "attendance", "homework", "home-learning", "achievements",
                                                             "compare-tests", "communication", "briefing", "why", "absence")]]
    fixtures, failed = {}, []
    for u in urls:
        r = client.get(u)
        if r.status_code == 200:
            fixtures[f"GET {u}"] = r.json()
        else:
            failed.append((u, r.status_code))
    return fixtures, failed


def _turn(client, role, uid, text, view, child=None):
    r = client.post("/api/agent/turn", json={"role": role, "user_id": uid, "text": text, "view": view, "child_id": child})
    r.raise_for_status()
    return r.json()


def _student_answer(res: dict, n_p: list) -> tuple[str, bool]:
    """What Asha says next in the scripted lesson, worked out from Guru's actual question (the engine picks numbers)."""
    say = res.get("say", "")
    pr = (res.get("problem") or {}).get("text", "")
    m = re.search(r"(\d+)\D+?(\d+)%", pr)
    if m:
        n_p[:] = [int(m.group(1)), int(m.group(2))]
    n, p = n_p
    ans = n * p // 100
    split = re.search(r"(\d+) rupaye ko (\d+) barabar", say)
    if split:                                                   # Guru's cognitive-conflict question
        return str(int(split.group(1)) // int(split.group(2))), False
    if re.search(r"apne shabdon mein|in your own words", say, re.I):    # teach-back: explain it like to a friend
        return "Percent matlab har sau mein. Isliye number ko sau se bhaag karte hain, phir percent se guna karte hain.", False
    if re.search(r"kaise nikala|steps batao|how did you", say, re.I):
        return f"{n} ko 100 se bhaag kiya, phir {p} se guna kiya. {ans} aaya.", False
    return str(ans), True


def conversations(client, ids):
    """The demo's voice conversations, captured from the REAL agent (rules brain, no AI keys).

    Run after the snapshot, so nothing here changes the screens' fixtures. The visitor sees exactly what the engine
    said; only the person's words are scripted. Numbers in the lesson are the engine's own: Asha's replies are worked
    out from each question (her first answer follows her known misconception, "p% of N = p").
    """
    out = {}
    # ---- student: a replay of Asha's first percentages lesson (a fresh lesson profile with her name and language)
    lesson = client.post("/api/students", json={"name": "Asha Verma", "level": "beginner", "language": "hinglish"}).json()
    turns, n_p = [], [0, 0]
    for text in ("Guruji, mujhe percentage samjhao", "Cricket wala example do"):
        turns.append({"user": text, "res": _turn(client, "student", lesson["id"], text, "lesson")})
    n_p_text = (turns[-1]["res"].get("problem") or {}).get("text", "")
    m = re.search(r"(\d+)\D+?(\d+)%", n_p_text)
    n_p[:] = [int(m.group(1)), int(m.group(2))]
    text = str(n_p[1])                                          # the misconception: "p% of N is p"
    corrects = 0
    for _ in range(8):
        res = _turn(client, "student", lesson["id"], text, "lesson")
        turns.append({"user": text, "res": res})
        if (res.get("evidence") or {}).get("kind") == "correct":
            corrects += 1
        if "seekh liya" in res.get("say", "") or "you've learned" in res.get("say", "").lower():
            break
        text, _ = _student_answer(res, n_p)
    out["student"] = {"user_id": lesson["id"], "view": "lesson", "turns": turns}
    # ---- teacher (Sunita): who needs help and why, then homework drafted by voice and sent only after a spoken yes.
    # (Enrolling students by voice needs the AI model; the demo shows enrolment on the Classroom screen instead.)
    tid = ids["teacher"]["id"]
    out["teacher"] = {"view": "home", "turns": [{"user": t, "res": _turn(client, "teacher", tid, t, "home")} for t in (
        "Kamzor bachche kaun hain?",
        "Percentage ka homework banao",
        "Haan",
    )]}
    # ---- parent (Meena, Asha's mother): this week, then a message to the teacher with a read-back and a spoken yes
    pid, sid = ids["parent"]["id"], ids["students"]["Asha Verma"]
    out["parent"] = {"view": "home", "turns": [{"user": t, "res": _turn(client, "parent", pid, t, "home", sid)} for t in (
        "Is hafte Asha ne kya seekha?",
        "Teacher ko bata dijiye ki Asha shukravaar ko school nahi aa payegi",
        "Haan",
    )]}
    return out


def main():
    db = get_db()
    ids = seed(db)
    from pramana.api import app
    client = TestClient(app)
    fixtures, failed = snapshot(client, ids)
    convs = conversations(client, ids)
    users_by_role = {r: client.get(f"/api/agent/users?role={r}").json() for r in ("teacher", "parent")}
    student = next(s for s in client.get("/api/students").json() if s["id"] == ids["students"]["Asha Verma"])
    data = {
        "meta": {"school": SCHOOL, "class": ids["class"]["name"], "generated_at": time.strftime("%Y-%m-%d"),
                 "note": "Fictional people and records, produced by the real Pramana engine with no AI keys. Regenerate: python scripts/build_demo_data.py"},
        "ids": {"student": ids["students"]["Asha Verma"], "teacher": ids["teacher"]["id"], "parent": ids["parent"]["id"], "class": ids["class"]["id"],
                "students": ids["students"], "homework": ids["homework"]},
        "users": {"student": {**student, "role": "student"},
                  "teacher": next(u for u in users_by_role["teacher"] if u["id"] == ids["teacher"]["id"]),
                  "parent": next(u for u in users_by_role["parent"] if u["id"] == ids["parent"]["id"])},
        "fixtures": fixtures,
        "conversations": convs,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(fixtures)} fixtures, {OUT.stat().st_size // 1024} KB")
    if failed:
        print("not captured:", failed)


if __name__ == "__main__":
    main()
