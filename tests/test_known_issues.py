"""Regression tests for the 10 previously reported Pramāṇa problems (docs/ENGINEERING_AUDIT.md §4).

Each was reproduced against the code before the fix. These run on the rules path (no AI key), which is what a
deployment falls back to whenever the model is unavailable.
"""
import pytest

from pramana import llm
from pramana.agent import brain, messages as MSG, users
from pramana.db import DB
from pramana.guru import session as S
from pramana.guru.spoken import read
from pramana.school import store


@pytest.fixture()
def no_llm(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda role="generator": False)


@pytest.fixture()
def db(tmp_path):
    d = DB(tmp_path / "k.sqlite")
    users.ensure(d)
    d.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s1','Aarav','beginner','hinglish',0)")
    return d


def say(db, role, uid, text, **kw):
    return brain.handle(db, role, uid, text, **kw)


# 1 ------------------------------------------------------------------------------------------------------------------
def test_1_teacher_adding_five_students_starts_enrolment_and_asks_for_what_is_missing(db, no_llm):
    t = users.create(db, "Sunita", "teacher", "hinglish")
    r = say(db, "teacher", t["id"], "मुझे पाँच नए students add करने हैं")
    assert r["understood"]["action"] == "enrol_students"
    assert "no student records" not in r["say"].lower() and "class" in r["say"].lower()     # offers to create the class first
    say(db, "teacher", t["id"], "Class 8 Maths section B banao")
    r = say(db, "teacher", t["id"], "मुझे पाँच नए students add करने हैं")
    assert "5" in r["say"] and "naam" in r["say"].lower()
    r = say(db, "teacher", t["id"], "Riya, Kabir, Asha, Dev aur Meena")
    assert "Riya" in r["say"] and "Meena" in r["say"]
    cid = store.list_classes(db, t["id"])[0]["id"]
    assert store.roster(db, cid) == []                                  # nothing created before the yes
    say(db, "teacher", t["id"], "haan")
    assert sorted(s["name"] for s in store.roster(db, cid)) == ["Asha", "Dev", "Kabir", "Meena", "Riya"]


# 2 ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", ["मुझे content add करना है", "I want to upload notes for my class", "study material daalna hai"])
def test_2_teacher_add_content_guides_to_the_upload_workflow(db, no_llm, text):
    t = users.create(db, "Sunita", "teacher", "hinglish")
    store.create_class(db, "8", "maths", "B", teacher_id=t["id"])
    r = say(db, "teacher", t["id"], text)
    assert r["understood"]["action"] == "add_content"
    assert r["navigate"]["view"] == "classroom" and r["navigate"]["section"] == "content"
    assert "lesson yet" not in r["say"]


# 3 ------------------------------------------------------------------------------------------------------------------
def test_3_how_do_i_think_separates_evidence_from_unknowns_and_offers_a_diagnostic(db, no_llm):
    r = say(db, "student", "s1", "मैं सोचता कैसे हूँ और कहाँ-कहाँ गलतियाँ करता हूँ?")
    assert r["understood"]["action"] == "thinking_profile"
    ev = r["data"]["evidence"]
    assert ev["enough"] is False and ev["not_assessed"]                 # nothing practised: unknown stays unknown
    assert "diagnostic" in r["say"].lower()
    for claim in ("visual learner", "intelligent", "lazy", "personality type"):
        assert claim not in r["say"].lower()


# 4 ------------------------------------------------------------------------------------------------------------------
def test_4_asking_for_simpler_again_changes_the_teaching_approach(db, no_llm):
    say(db, "student", "s1", "fractions add karna sikhao")
    first = say(db, "student", "s1", "samajh nahi aaya, aur aasaan karke samjhao")
    second = say(db, "student", "s1", "phir bhi samajh nahi aaya, aur simple karo")
    assert first["understood"]["action"] == second["understood"]["action"] == "simpler"
    assert "alag tarike" in second["say"] or "different way" in second["say"]
    assert S.Lesson(db, "s1").s["explain_chain"]["m-frac-add"] >= 2        # moved along analogy -> picture -> worked example


# 5 ------------------------------------------------------------------------------------------------------------------
def test_5_reading_difficulty_switches_to_read_aloud(db, no_llm):
    r = say(db, "student", "s1", "mujhe padhna nahi aata, main padh nahi sakta")
    assert r["understood"]["action"] == "reading_help"
    assert r["data"]["accessibility"]["read_aloud"] is True
    assert brain.speed_of(db, "student", "s1") < 1.0                       # slower voice from now on
    assert "hint" not in r["say"].lower()


# 6 ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,value", [("एक सौ बीस", 120), ("पंद्रह", 15), ("पचास", 50), ("साढ़े तीन सौ", 350)])
def test_6_spoken_hindi_numbers(text, value):
    assert read(text).answer == value


# 7 ------------------------------------------------------------------------------------------------------------------
def test_7_mock_exam_request_mid_lesson_starts_a_test_not_an_answer(db, no_llm):
    say(db, "student", "s1", "fractions add karna sikhao")
    r = say(db, "student", "s1", "mujhe mock exam dena hai")
    assert r["understood"]["action"] == "start_assessment"
    assert r.get("evidence") is None                                       # not marked as an answer
    assert r["navigate"]["view"] in ("practice", "journey")
    assert r["data"].get("recovery_check") or r["data"].get("assessment")


def test_7b_with_a_course_loaded_the_real_practice_workflow_is_opened(db, no_llm):
    db.x("INSERT INTO concepts(id, name) VALUES('c1','Probability')")
    r = say(db, "student", "s1", "mujhe mock exam dena hai")
    assert r["navigate"] == {"view": "practice", "mode": "mock", "autostart": True}


# 8 ------------------------------------------------------------------------------------------------------------------
def test_8_parent_message_is_previewed_in_full_and_needs_a_yes(db, no_llm):
    p = users.create(db, "Meena", "parent", "hinglish", ["s1"])
    msg = "Sir ko bata dijiye ki Aarav kal se bimaar hai, isliye homework nahi kar paaya, aur parso ke test ke liye thoda samay chahiye"
    r = say(db, "parent", p["id"], msg, child_id="s1")
    assert "parso ke test ke liye thoda samay chahiye" in r["say"] and not MSG.for_teacher(db)
    say(db, "parent", p["id"], "haan", child_id="s1")
    assert "parso ke test ke liye thoda samay chahiye" in MSG.for_teacher(db)[0]["text"]


# 9 ------------------------------------------------------------------------------------------------------------------
def test_9_parent_thinking_pattern_question_gets_no_unsupported_label(db, no_llm):
    p = users.create(db, "Meena", "parent", "hinglish", ["s1"])
    r = say(db, "parent", p["id"], "mera bachcha kaise sochta hai? uska learning style kya hai?", child_id="s1")
    assert r["understood"]["action"] == "child_thinking"
    assert "label nahi" in r["say"] or "won't give a label" in r["say"]


def test_9b_a_low_mastery_is_never_called_the_best(db, no_llm):
    from pramana.agent import tools
    snap = {"child": "Aarav", "days_practised_this_week": 1, "mistake_patterns": [],
            "topics": [{"topic": "Fractions", "mastery_pct": 9}, {"topic": "Percent", "mastery_pct": 4}]}
    for lang in ("en", "hinglish"):
        s = tools.parent_sentence(snap, lang)
        assert "Strongest" not in s and "Sabse accha" not in s


# 10 -----------------------------------------------------------------------------------------------------------------
def test_10_detailed_report_navigates_to_the_real_report(db, no_llm):
    p = users.create(db, "Meena", "parent", "hinglish", ["s1"])
    r = say(db, "parent", p["id"], "mujhe detailed report dikhao", child_id="s1")
    assert r["navigate"] == {"view": "report", "child": "s1"}


def test_8b_english_word_order_dictation_is_also_a_message(db, no_llm):
    p = users.create(db, "Kavita", "parent", "en", ["s1"])
    r = say(db, "parent", p["id"], "Please tell the teacher that Aarav will miss school on Friday for a wedding", child_id="s1")
    assert r["understood"]["action"] == "message_teacher" and "Friday for a wedding" in r["say"]
    assert not MSG.for_teacher(db)
    say(db, "parent", p["id"], "yes", child_id="s1")
    assert "Friday for a wedding" in MSG.for_teacher(db)[0]["text"]
