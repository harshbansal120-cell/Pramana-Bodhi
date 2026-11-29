"""Pramana Intelligence Core: the 20 systems and their synchronisation. No model, no network."""
import random
import time

import pytest

from pramana.agent import brain, users
from pramana.core import (copilot, events, ledger, lesson_plan, materials, motivation, outcomes, parent, paths, peer, qa, questions, recovery,
                          revision, state, store as cstore, teachback)
from pramana.db import DB
from pramana.guru import attempts, curriculum, memory, problems as P, session as S, simulate as SM
from pramana.guru.diagnosis import classify
from pramana.school import assign, live_class, store


@pytest.fixture()
def db(tmp_path, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GNANI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    d = DB(tmp_path / "c.sqlite")
    memory.ensure(d)
    store.ensure(d)
    cstore.ensure(d)
    return d


@pytest.fixture()
def klass(db):
    t = users.create(db, "Sunita", "teacher", "en")
    c = store.create_class(db, "7", "maths", teacher_id=t["id"])
    store.onboard(db, c["id"], store.parse_roster("Aarav Sharma, Suresh Sharma\nDiya Patel\nKabir Rao\nMeena Iyer"))
    return t, store.get_class(db, c["id"])


def _answer(db, sid, concept, right=True, source="lesson", seed=0, d=2):
    pr = P.make(concept, d, "neutral", "en", random.Random(seed))
    wrong = next((v for v in pr.bugs.values() if v != pr.answer), "999")
    ev = classify(pr, pr.answer if right else wrong)
    diag = memory.load_diagnoser(db, sid)
    diag.update(pr, ev, pr.answer if right else wrong)
    memory.save_diagnoser(db, sid, diag)
    from pramana.service import load_model, save_updates, today
    m = load_model(db, sid, curriculum.graph())
    save_updates(db, sid, m, m.observe(concept, 1.0 if right else 0.0, "numeric", d, today()), "lesson", 1.0 if right else 0.0)
    attempts.record(db, sid, pr, ev, source, pr.answer if right else wrong)
    return pr


# --------------------------------------------------------------------------- 1, 12: student intelligence and evidence ledger

def test_ledger_separates_demonstrated_difficulty_and_suspected(db, klass):
    t, c = klass
    sid = c["students"][0]["id"]
    for i in range(4):
        _answer(db, sid, "m-frac-concept", True, seed=i)
    _answer(db, sid, "m-frac-add", False, seed=9)
    st = {s["concept_id"]: s for s in ledger.standing(db, sid)}
    assert st["m-frac-concept"]["standing"] == "demonstrated"
    assert st["m-frac-add"]["standing"] in ("suspected", "difficulty", "partly demonstrated")
    assert st["m-lin-eq"]["standing"] == "not assessed"
    ent = ledger.entries(db, sid)
    assert any(e["kind"] == "demonstrated" and "Correctly answered" in e["observation"] for e in ent)


def test_gaps_include_rapid_improvement_and_next_step(db, klass):
    t, c = klass
    sid = c["students"][1]["id"]
    for i in range(5):
        _answer(db, sid, "m-pct", True, seed=i)
    g = state.gaps(db, sid)
    assert any(x["concept_id"] == "m-pct" for x in g["rapid_improvement"])
    assert state.build(db, sid)["next"]["kind"] in ("repair", "revise", "learn")


# --------------------------------------------------------------------------- 2: teach-back and the explanation chain

def test_teach_back_rewards_real_understanding_and_flags_misconceptions(db, klass):
    t, c = klass
    sid = c["students"][0]["id"]
    good = teachback.evaluate(db, sid, "m-frac-add", "First the pieces must be the same size, so we make a common denominator, then add the numerators and keep the denominator same.")
    assert good["understands"] == "yes"
    bad = teachback.evaluate(db, sid, "m-frac-add", "you just add the denominators and add the tops together")
    assert bad["understands"] != "yes" and bad["misconception_phrases"]
    assert db.one("SELECT 1 FROM core_milestones WHERE student_id=? AND kind='explained'", (sid,))


def test_explanations_change_approach_each_time_and_offer_an_experiment(db):
    db.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s1','Asha','beginner','en',0)")
    S.start(db, "s1", concept="m-pct", lang="en")
    approaches = [S.Lesson(db, "s1").explain()["approach"] for _ in range(3)]
    assert approaches == ["analogy", "visual", "procedural"]
    r = S.Lesson(db, "s1").explain()
    assert r["approach"] == "analogy" and r.get("experiment")


def test_lesson_asks_for_teach_back_after_mastery(db):
    db.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s2','Ravi','advanced','en',0)")
    SM.converse(db, SM.SimStudent("s2", "s2", [], rng=random.Random(3), slip=0, asr_noise=0), "m-frac-concept", 20)
    turns = db.q("SELECT meta FROM guru_turns WHERE student_id='s2' AND role='guru'")
    assert any('"teach_back"' in t["meta"] for t in turns)


def test_stated_confidence_is_read_from_the_answer():
    assert S._stated_confidence("I'm sure it's 50") == 0.9
    assert S._stated_confidence("I'm not sure, 25?") == 0.35
    assert S._stated_confidence("guessing... 100") == 0.25


# --------------------------------------------------------------------------- 13, 17: questions and quality assurance

def test_bloom_ladder_has_metadata_and_passes_qa():
    items = questions.ladder("m-pct", seed=2)
    assert [i["bloom_level"] for i in items] == [1, 2, 3, 4, 5, 6]
    apply = items[2]
    assert apply["expected"] and apply["common_wrong_answers"] and apply["solution_steps"] and apply["prerequisites"]
    assert all(i["qa"]["passed"] for i in items)
    assert questions.grade(apply, apply["expected"])["score"] == 1.0
    assert questions.grade(items[4], items[4]["expected"].split()[0] + " because the answer is right")["score"] >= 0.7


def test_qa_catches_a_wrong_answer_key():
    pr = P.make("m-frac-add", 2, "neutral", "en", random.Random(1))
    pr.answer = "99/100"
    assert not qa.report(qa.problem(pr))["passed"]
    assert not qa.report(qa.text("This is a gun."))["passed"]


# --------------------------------------------------------------------------- 5, 6: revision and materials

def test_revision_plan_and_interleaved_practice(db, klass):
    t, c = klass
    sid = c["students"][0]["id"]
    for i, cpt in enumerate(["m-frac-add", "m-pct", "m-lin-eq"]):
        for j in range(3):
            _answer(db, sid, cpt, True, seed=10 * i + j)
    assert revision.plan(db, sid)
    m = revision.mixed(db, sid, n=6, seed=1)
    assert len(m["items"]) == 6
    st = db.get_kv(f"core:mixed:{sid}")
    concepts = {P.Problem.from_dict(it["problem"]).concept for it in st["items"]}
    assert len(concepts) >= 2                                     # interleaved, not one concept repeated
    r = revision.answer(db, sid, 0, P.Problem.from_dict(st["items"][0]["problem"]).answer)
    assert r["items"][0]["result"] == "correct"


def test_material_pack_and_explain_at_level(db):
    pk = materials.pack(db, "m-frac-equiv")
    for k in ("simplified", "illustrated_notes", "concept_map", "flashcards", "worksheets", "real_life", "summary", "oral_quiz", "revision_sheet"):
        assert pk[k]
    assert set(pk["worksheets"]) == {"foundation", "intermediate", "advanced"}
    card = materials.at_level("m-pct", 5)
    assert card["grade"] == 5 and card["qa"]["passed"]


# --------------------------------------------------------------------------- 8: motivation (synchronised through events)

def test_mastery_creates_a_milestone_through_the_event_hub(db, klass):
    t, c = klass
    sid = c["students"][2]["id"]
    for i in range(6):
        _answer(db, sid, "m-frac-concept", True, seed=i)
    j = motivation.journey(db, sid)
    assert any(m["kind"] == "mastered" for m in j["milestones"]) and j["next_goal"]
    motivation.mark_seen(db, sid)
    assert not motivation.journey(db, sid)["new_milestones"]


def test_engagement_flags_repeated_dont_know(db, klass):
    t, c = klass
    sid = c["students"][3]["id"]
    pr = P.make("m-pct", 1, "neutral", "en", random.Random(1))
    for _ in range(5):
        attempts.record(db, sid, pr, classify(pr, "I don't know"), "lesson", "I don't know")
    e = motivation.engagement(db, sid)
    assert e["level"] != "engaged" and e["recommendation"]


# --------------------------------------------------------------------------- 10, 16: recovery and catch-up

def test_remedial_path_goes_back_to_foundations(db, klass):
    t, c = klass
    sid = c["students"][0]["id"]
    for i in range(3):
        _answer(db, sid, "m-frac-add", False, seed=i)
    p = recovery.remedial_path(db, sid, "m-lin-eq")
    names = [s["concept_id"] for s in p["steps"]]
    assert "m-frac-add" in names and names[-1] == "m-lin-eq" and p["foundational"]
    chk = recovery.recovery_check(db, sid, ["m-frac-add"])
    st = db.get_kv(f"core:recovery:{sid}")
    r = recovery.answer_recovery(db, sid, 0, P.Problem.from_dict(st["items"][0]["problem"]).answer)
    assert r["done"] and r["passed"] and chk["items"]


def test_catch_up_lists_what_an_absent_student_missed(db, klass):
    t, c = klass
    present, absent = c["students"][0], c["students"][1]
    live_class.start(db, t["id"], "m-frac-equiv", c["id"])
    pr = P.Problem.from_dict(live_class.get(db, t["id"])["problem"])
    live_class.record(db, t["id"], present["name"], pr.answer)
    store.mark_attendance(db, c["id"], {present["id"]: "present", absent["id"]: "absent"})
    live_class.end(db, t["id"])
    a = assign.create(db, c["id"], "Equivalent fractions", concept_ids=["m-frac-equiv"], n=2)
    assign.publish(db, a["id"])
    cu = recovery.catch_up(db, absent["id"])
    assert cu["absent_days"] and cu["missed_lessons"] and cu["missed_homework"]
    assert cu["plan"][0]["concept_id"] == "m-frac-equiv"
    assert not recovery.catch_up(db, present["id"])["absent_days"]


# --------------------------------------------------------------------------- 7, 11, 18: copilot and lesson planning

def test_lesson_plan_uses_class_mastery_and_adapts_live(db, klass):
    t, c = klass
    for s in c["students"]:
        for i in range(2):
            _answer(db, s["id"], "m-frac-equiv", False, seed=i)
    p = lesson_plan.plan(db, "m-frac-add", 40, c["id"], ["projector", "tablets"])
    titles = [s["title"] for s in p["sections"]]
    assert any("Repair the prerequisite" in x for x in titles) and p["class"]["students"] == 4
    assert any("Classroom Mode" in s["do"] for s in p["sections"] if s["title"] == "Activity")
    adv = lesson_plan.adapt({"concept": "m-frac-add", "tally": {"answered": 10, "correct": 2}})
    assert adv["advice"] == "revisit_prerequisite" and adv["concept_id"] == "m-frac-equiv"


def test_copilot_recommends_actions_and_drafts_need_confirmation(db, klass):
    t, c = klass
    for s in c["students"]:
        _answer(db, s["id"], "m-frac-equiv", False, seed=1)
        _answer(db, s["id"], "m-frac-equiv", False, seed=2)
    recs = copilot.recommendations(db, c["id"])
    assert recs and "equivalent fractions" in recs[0]["text"].lower() and "visual" in recs[0]["text"]
    drafts = copilot.parent_drafts(db, c["id"])
    sendable = [d for d in drafts if d["can_send"]]
    assert sendable and db.one("SELECT COUNT(*) AS n FROM parent_messages")["n"] == 0 if db.one("SELECT name FROM sqlite_master WHERE name='parent_messages'") else True
    assert copilot.send_drafts(db, sendable, t["id"])["sent"] == len(sendable)
    assert copilot.weekly_report(db, c["id"])["summary"]


def test_participation_and_effectiveness_from_class_sessions(db, klass):
    t, c = klass
    live_class.start(db, t["id"], "m-pct", c["id"])
    pr = P.Problem.from_dict(live_class.get(db, t["id"])["problem"])
    live_class.record(db, t["id"], "Aarav", pr.answer)
    live_class.end(db, t["id"])
    part = copilot.participation(db, c["id"])
    assert part["sessions"] == 1 and "Diya Patel" in part["not_participated"] and "Aarav Sharma" not in part["not_participated"]
    assert copilot.effectiveness(db, c["id"])["lessons"]


# --------------------------------------------------------------------------- 15, 19, 20, 14

def test_peer_pairs_and_teach_your_friend(db, klass):
    t, c = klass
    for i in range(4):
        _answer(db, c["students"][0]["id"], "m-pct", True, seed=i)
    pr = peer.pairs(db, c["id"], "m-pct")
    assert pr["groups"][0]["explainer"]["name"] == "Aarav Sharma" and pr["groups"][0]["partners"]
    r = peer.teach_your_friend(db, c["students"][0]["id"], c["students"][1]["id"], "m-pct",
                               "Per cent means out of 100, so 25% of 200 means multiply 200 by 25 and divide by 100; 25% is like a quarter.")
    assert r["understands"] == "yes" and "explained" in r["for_teacher"]


def test_parent_weekly_bridge_with_no_device_activities(db, klass):
    t, c = klass
    sid = c["students"][0]["id"]
    _answer(db, sid, "m-frac-add", False, seed=1)
    w = parent.weekly(db, sid, "hinglish")
    assert "Is hafte" in w["say"] and w["home_activities"] and "roti" in w["home_activities"][0]["activity"].lower()
    parent_user = next(u for u in users.list_users(db, "parent") if u["name"] == "Suresh Sharma")
    r = brain.handle(db, "parent", parent_user["id"], "Mera bachcha is hafte kya seekha?")
    assert r["understood"]["action"] == "weekly_summary" and "Is hafte" in r["say"]


def test_outcomes_and_cohorts(db, klass):
    t, c = klass
    for s in c["students"][:2]:
        for i in range(3):
            _answer(db, s["id"], "m-pct", True, seed=i)
    o = outcomes.compute(db, c["id"])
    assert o["metrics"]["mastery_improvement"]["value"] is not None and o["metrics"]["participation_equity"]["value"] is not None
    outcomes.tag_cohort(db, [c["students"][0]["id"]], "pilot")
    assert outcomes.compare(db)["pilot"]["students"] == 1


def test_learning_path_compiler(db, klass):
    t, c = klass
    comp = paths.compile("m-pct")
    for k in ("objectives", "prerequisites", "explanations", "activities", "questions", "assessments", "remediation"):
        assert comp[k]
    pp = paths.personal(db, c["students"][0]["id"], "m-word")
    assert pp["steps"][-1]["concept_id"] == "m-word" and pp["remaining"] >= 1


# --------------------------------------------------------------------------- voice across roles

def test_core_voice_commands(db, klass):
    t, c = klass
    r = brain.handle(db, "teacher", t["id"], "Make a 40 minute lesson plan for adding fractions with the projector")
    assert r["understood"]["action"] == "lesson_plan" and r["data"]["lesson_plan"]["sections"]
    r = brain.handle(db, "teacher", t["id"], "Give me this week's report")
    assert r["understood"]["action"] == "weekly_report"
    sid = c["students"][0]["id"]
    r = brain.handle(db, "student", sid, "show me my learning journey")
    assert r["understood"]["action"] == "my_journey" and r["navigate"] == {"view": "journey"}
