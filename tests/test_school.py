"""School layer: classes, rosters, attendance, homework and grading, interventions, and the three roles' voice commands.

Runs without any model key: the agent brain's rules fallback is used, and maths items have computed keys.
"""
import time

import pytest

from pramana.agent import brain, users
from pramana.db import DB
from pramana.guru import memory, problems as P
from pramana.school import assign, insight, store, voice as SV


@pytest.fixture()
def db(tmp_path, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    d = DB(tmp_path / "s.sqlite")
    memory.ensure(d)
    store.ensure(d)
    return d


@pytest.fixture()
def teacher(db):
    return users.create(db, "Sunita", "teacher", "en")


def _class_with_roster(db, teacher):
    c = store.create_class(db, "8", "maths", "B", teacher_id=teacher["id"])
    res = store.onboard(db, c["id"], store.parse_roster("roll, name, parent\n1, Aarav Sharma, Suresh Sharma\n2, Diya Patel\n3, Kabir Rao"))
    return c, res


def test_bulk_onboarding_reuses_records_and_links_parents(db, teacher):
    c, res = _class_with_roster(db, teacher)
    assert res["created"] == 3 and res["parents_linked"] == 1 and len(res["class"]["students"]) == 3
    aarav = next(s for s in res["class"]["students"] if s["name"] == "Aarav Sharma")
    parent = next(u for u in users.list_users(db, "parent") if u["name"] == "Suresh Sharma")
    assert users.is_child(db, parent["id"], aarav["id"])
    again = store.onboard(db, c["id"], store.parse_roster("Aarav Sharma"))
    assert again["created"] == 0 and again["existing"] == 1


def test_attendance_and_summary(db, teacher):
    c, res = _class_with_roster(db, teacher)
    ids = [s["id"] for s in res["class"]["students"]]
    day = store.mark_attendance(db, c["id"], {ids[0]: "present", ids[1]: "absent", ids[2]: "present"})
    assert day["counts"]["present"] == 2 and day["counts"]["absent"] == 1
    assert store.attendance_summary(db, ids[1])["absent"] == 1


def test_homework_flow_grades_maths_and_feeds_diagnosis(db, teacher):
    c, res = _class_with_roster(db, teacher)
    sid = res["class"]["students"][0]["id"]
    a = assign.create(db, c["id"], "Fractions", concept_ids=["m-frac-add"], n=3, due=time.time() + 86400, seed=1,
                      subjective=[{"prompt": "Explain why we need a common denominator.", "model_answer": "Pieces must be the same size."}])
    assert a["status"] == "draft" and len(a["items"]) == 4
    a = assign.edit(db, a["id"], remove=[2])
    assert len(a["items"]) == 3
    assign.publish(db, a["id"])
    assert assign.for_student(db, sid)[0]["status"] == "not_started"
    items = assign.get(db, a["id"])["items"]
    pr = P.Problem.from_dict(items[1]["problem"])
    wrong = pr.bugs.get("add-across")
    answers = {"0": items[0]["answer"], "1": str(wrong) if wrong else "0", "2": "Because the pieces must be equal in size."}
    sub = assign.submit(db, a["id"], sid, answers)
    assert sub["status"] == "needs_review"                        # the written answer waits for the teacher
    assert sub["results"]["0"]["correct"] is True and sub["results"]["1"]["correct"] is False
    if wrong:
        assert "add-across" in sub["results"]["1"]["misconceptions"]
        assert memory.load_diagnoser(db, sid).h["add-across"].posterior > 0.12
    assert "correct answer" in assign.explain(db, a["id"], sid, 1).lower()
    done = assign.review(db, a["id"], sid, {"2": 1.0}, "Good explanation")
    assert done["status"] == "graded" and done["score"] == pytest.approx(2 / 3, abs=0.01)
    an = assign.class_analytics(db, c["id"])
    assert an["assignments"] == 1 and an["frequently_misunderstood"]
    assert assign.harder(db, a["id"], 0)["difficulty"] >= items[0]["difficulty"]


def test_today_plan_puts_due_homework_first(db, teacher):
    c, res = _class_with_roster(db, teacher)
    sid = res["class"]["students"][0]["id"]
    a = assign.create(db, c["id"], "Percentages", concept_ids=["m-pct"], n=2, due=time.time() + 3600)
    assign.publish(db, a["id"])
    plan = insight.today_plan(db, sid)
    assert plan["items"][0]["kind"] == "homework" and "Percentages" in plan["say"]


def test_risk_explains_itself_and_notify_goes_to_the_parent(db, teacher):
    c, res = _class_with_roster(db, teacher)
    aarav = next(s for s in res["class"]["students"] if s["name"] == "Aarav Sharma")
    for title in ("One", "Two"):
        a = assign.create(db, c["id"], title, concept_ids=["m-pct"], n=1, due=time.time() - 86400)
        assign.publish(db, a["id"])
    days = [store.today_str(time.time() - i * 86400) for i in range(4)]
    for d in days:
        store.mark_attendance(db, c["id"], {aarav["id"]: "absent"}, day=d)
    r = insight.risk(db, aarav["id"])
    assert r["level"] == "high" and any("overdue" in x for x in r["reasons"]) and any("attendance" in x for x in r["reasons"])
    rows = insight.interventions(db, c["id"])
    row = next(x for x in rows if x["student_id"] == aarav["id"])
    out = insight.review_intervention(db, row["key"], aarav["id"], "notify", teacher["id"])
    assert out["status"] == "notified" and out["message"]["direction"] == "to_parent"
    assert not any(x["student_id"] == aarav["id"] for x in insight.interventions(db, c["id"]))


def test_due_date_parsing():
    now = time.mktime(time.strptime("2026-11-30 10:00", "%Y-%m-%d %H:%M"))      # a Monday
    assert time.strftime("%Y-%m-%d", time.localtime(SV.parse_due("due friday", now))) == "2026-12-04"
    assert time.strftime("%Y-%m-%d", time.localtime(SV.parse_due("kal tak", now))) == "2026-12-01"
    assert SV.parse_due("no date here", now) is None


# --------------------------------------------------------------------------- voice, through the real brain

def _say(db, role, uid, text, **kw):
    return brain.handle(db, role, uid, text, **kw)


def test_teacher_creates_class_and_enrols_by_voice(db, teacher):
    for n in ("Asha", "Ravi", "Meena"):
        db.x("INSERT INTO students(id, name, level, language, created_at) VALUES(?,?,?,?,?)", (f"s-{n}", n, "beginner", "en", time.time()))
    r = _say(db, "teacher", teacher["id"], "Create a new Class 8 Mathematics section and add these students")
    assert "Class 8 Maths" in r["say"] and "found 3 student records" in r["say"]
    r = _say(db, "teacher", teacher["id"], "yes")
    assert "now has 3 students" in r["say"]


def test_teacher_attendance_and_homework_by_voice(db, teacher):
    c, res = _class_with_roster(db, teacher)
    r = _say(db, "teacher", teacher["id"], "Mark everyone present except Diya for class 8 maths")
    assert "absent: Diya Patel" in r["say"]
    _say(db, "teacher", teacher["id"], "haan")
    assert store.attendance_day(db, c["id"])["counts"]["absent"] == 1
    r = _say(db, "teacher", teacher["id"], "Give homework on percentages to class 8, 5 questions, due Friday")
    assert "drafted 5 questions" in r["say"] and r["navigate"] == {"view": "classroom"}
    _say(db, "teacher", teacher["id"], "yes")
    assert assign.for_class(db, c["id"])[0]["status"] == "published"


def test_parent_hears_homework_attendance_and_time(db, teacher):
    c, res = _class_with_roster(db, teacher)
    aarav = next(s for s in res["class"]["students"] if s["name"] == "Aarav Sharma")
    parent = next(u for u in users.list_users(db, "parent") if u["name"] == "Suresh Sharma")
    a = assign.create(db, c["id"], "Fractions homework", concept_ids=["m-frac-add"], n=2, due=time.time() + 86400)
    assign.publish(db, a["id"])
    store.mark_attendance(db, c["id"], {aarav["id"]: "present"})
    r = _say(db, "parent", parent["id"], "Has he completed his homework?")
    assert "Fractions homework" in r["say"]
    r = _say(db, "parent", parent["id"], "Is his attendance okay?")
    assert "attended 1 of 1" in r["say"].lower()


def test_student_asks_what_to_study_today(db, teacher):
    c, res = _class_with_roster(db, teacher)
    sid = res["class"]["students"][0]["id"]
    r = _say(db, "student", sid, "आज मुझे क्या पढ़ना चाहिए?")
    assert r["navigate"] == {"view": "today"} and r["say"]


def test_continue_resumes_an_interrupted_reply(db, teacher):
    brain.interrupted(db, "teacher", teacher["id"], "Photosynthesis is how plants make food using sunlight and chlorophyll.", 30)
    r = _say(db, "teacher", teacher["id"], "Okay, continue")
    assert r.get("resumed") and "sunlight and chlorophyll" in r["say"]
    assert not _say(db, "teacher", teacher["id"], "Okay, continue").get("resumed")      # nothing left to resume
