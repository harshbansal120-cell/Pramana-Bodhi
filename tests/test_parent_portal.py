"""Parent Learning & Engagement Portal, parent voice commands, the parents' phone line, and talking-style adaptation.

No network: the LLM is absent. Data comes from the same tables the student and teacher portals use.
"""
import random

import pytest

from pramana import llm
from pramana.agent import brain, messages as MSG, users
from pramana.core import family as F, family_voice as FV
from pramana.db import DB
from pramana.guru import misconceptions as M, simulate as SM, style as STY
from pramana.school import ivr, ivr_parent, store


@pytest.fixture()
def no_llm(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda role="generator": False)


@pytest.fixture()
def db(tmp_path):
    d = DB(tmp_path / "p.sqlite")
    users.ensure(d)
    d.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s1','Aarav','beginner','hinglish',0)")
    d.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s2','Riya','beginner','en',0)")
    return d


@pytest.fixture()
def learned(db):
    """Aarav has a real (simulated) lesson with a misconception, so there is evidence to report."""
    bug = next(m for m in M.BY_ID.values() if m.concept == "m-frac-add")
    st = SM.SimStudent("s1", "s1", [bug.id], style="digits", lang="en", rng=random.Random(1), learn_rate=0.3)
    SM.converse(db, st, "m-frac-add", 8)
    return db


def parent(db, kids=("s1",), lang="en"):
    return users.create(db, "Meena", "parent", lang, list(kids))


# ---- the views (one data system, plain words, evidence kept apart from guesses)

def test_portal_views_on_an_empty_child_never_invent_data(db, no_llm):
    for fn in (F.overview, F.journey, F.attendance, F.homework, F.achievements, F.compare_tests):
        r = fn(db, "s1", "en")
        assert r["say"]
    j = F.journey(db, "s1", "en")
    assert not j["understood"] and not j["struggling"] and not j["mistakes"]
    assert "not practised yet" in {c["words"] for cs in j["chapters"].values() for c in cs}


def test_journey_separates_observed_from_possible(learned, no_llm):
    j = F.journey(learned, "s1", "en")
    labels = {m["status"] for m in j["mistakes"]}
    assert labels <= {"observed", "fixed", "possible"}
    assert "might be" in j["evidence_note"].lower()
    why = F.why_struggling(learned, "s1", "en")
    assert "not a lack of ability" in why or "No clear difficulty" in why
    for bad in ("lazy", "stupid", "slow learner", "unintelligent"):
        assert bad not in why.lower()


def test_home_learning_needs_no_device_and_targets_the_difficulty(learned, no_llm):
    h = F.home_learning(learned, "s1", "en")
    assert h["cards"] and all(c["no_device"] for c in h["cards"])
    assert any(c["concept_id"] == "m-frac-add" for c in h["cards"])
    assert "roti" in " ".join(a for c in h["cards"] for a in c["activities"]).lower()
    assert "No phone" in h["note"]


def test_attendance_and_absence_from_school_records(db, no_llm):
    store.ensure(db)
    c = store.create_class(db, "8", "maths", "A")
    store.enroll(db, c["id"], ["s1"])
    store.mark_attendance(db, c["id"], {"s1": "absent"}, day=store.today_str())
    a = F.attendance(db, "s1", "en")
    assert a["absences"] == [store.today_str()] and "absent 1" in a["say"]
    assert "absent 1 day" in F.absence_info(db, "s1", "en")


def test_weekly_briefing_is_stored_and_spoken(learned, no_llm):
    b = F.briefing(learned, "s1", "hinglish")
    assert b["say"].startswith("Aarav ki is hafte ki report") and "Ghar par" in b["say"]
    assert "teacher_intervention" in b and F.past_briefings(learned, "s1")[0]["week"] == b["week"]


def test_compare_tests_needs_two_marked_tests(db, no_llm):
    assert "two marked tests" in F.compare_tests(db, "s1", "en")["say"]


# ---- linking a child is authorised

def test_link_with_code_is_instant_and_name_alone_waits_for_teacher(db, no_llm):
    ivr.ensure(db)
    code = ivr.code_for(db, "s1")
    p = parent(db, kids=())
    assert F.request_link(db, p["id"], "Riya", code)["status"] == "name_mismatch"
    assert F.request_link(db, p["id"], "Aarav", code)["status"] == "linked"
    assert [k["id"] for k in users.children_of(db, p["id"])] == ["s1"]
    r = F.request_link(db, p["id"], "Riya")
    assert r["status"] == "pending" and not users.is_child(db, p["id"], "s2")
    req = F.pending_requests(db)[0]
    F.decide_request(db, req["id"], True, None, "s2")
    assert users.is_child(db, p["id"], "s2")


def test_parent_without_child_is_guided_to_link_by_voice(db, no_llm):
    ivr.ensure(db)
    code = ivr.code_for(db, "s1")
    p = parent(db, kids=())
    r = brain.handle(db, "parent", p["id"], "how is my son doing")
    assert "link" in r["say"].lower()
    r = brain.handle(db, "parent", p["id"], f"mera beta Aarav hai, code {code}")
    assert "linked" in r["say"].lower() or "jud gaya" in r["say"]
    assert users.is_child(db, p["id"], "s1")


# ---- parent voice commands

@pytest.mark.parametrize("text,action", [
    ("why is he struggling in maths", "why_struggling"), ("what happened when he was absent", "absence_info"),
    ("compare his last two tests", "compare_tests"), ("is hafte ki report sunao", "weekly_briefing"),
    ("how can I help him at home", "home_learning"), ("teacher se milna hai", "talk_to_teacher"),
])
def test_parent_phrases_reach_portal_actions(db, no_llm, text, action):
    p = parent(db)
    r = brain.handle(db, "parent", p["id"], text, child_id="s1")
    assert r["understood"]["action"] == action, r["understood"]


def test_talk_to_teacher_then_message_then_yes(db, no_llm):
    p = parent(db)
    r = brain.handle(db, "parent", p["id"], "I want to talk to his maths teacher", child_id="s1")
    assert r["navigate"]["view"] == "messages" and "what should i tell" in r["say"].lower()
    r = brain.handle(db, "parent", p["id"], "Aarav was sick on Monday so he missed the test", child_id="s1")
    assert "shall i send" in r["say"].lower()
    assert not MSG.for_teacher(db)                                  # nothing sent before the yes
    brain.handle(db, "parent", p["id"], "yes", child_id="s1")
    sent = MSG.for_teacher(db)
    assert sent and "sick on Monday" in sent[0]["text"]


def test_meeting_request_is_a_meeting_message(db, no_llm):
    p = parent(db)
    r = brain.handle(db, "parent", p["id"], "I want to meet the teacher that I can come on Saturday morning", child_id="s1")
    assert "meeting" in r["say"].lower()
    brain.handle(db, "parent", p["id"], "haan", child_id="s1")
    assert MSG.for_teacher(db)[0]["kind"] == "meeting"


def test_teacher_approves_link_request_by_voice(db, no_llm):
    p = parent(db, kids=())
    F.request_link(db, p["id"], "Riya")
    t = users.create(db, "Sunita", "teacher")
    r = brain.handle(db, "teacher", t["id"], "approve Meena")
    assert "Riya" in r["say"]
    brain.handle(db, "teacher", t["id"], "yes")
    assert users.is_child(db, p["id"], "s2")


# ---- parents' phone line

def test_parent_phone_line_code_menu_and_message(db, no_llm):
    ivr.ensure(db)
    code = ivr.code_for(db, "s1")
    p = parent(db)
    call = "c1"
    ivr_parent.step(db, call, caller="+91 98765 43210")
    r = ivr_parent.step(db, call, digits="2")
    assert "4-digit" in r["say"]
    r = ivr_parent.step(db, call, digits=code)
    assert "this week's report" in r["say"]
    r = ivr_parent.step(db, call, digits="1")
    assert "Aarav's week" in r["say"]
    ivr_parent.step(db, call, digits="5")
    r = ivr_parent.step(db, call, speech="He will be absent tomorrow")
    assert "Press 1 to send" in r["say"]
    ivr_parent.step(db, call, digits="1")
    assert MSG.for_teacher(db)[0]["text"] == "He will be absent tomorrow"
    assert F.parent_by_phone(db, "9876543210") == p["id"]           # recognised by phone next time
    r = ivr_parent.step(db, "c2", caller="9876543210")
    r = ivr_parent.step(db, "c2", digits="2")
    assert "About Aarav" in r["say"]


# ---- talking-style adaptation

def test_style_learns_casual_friend_register(db):
    for t in ("yaar ye sawaal bahut tough hai", "bro batao na kaise karte hain", "mast yaar samajh aa gaya!", "acha yaar next do"):
        STY.observe(db, "s1", t)
    s = STY.summary(STY.get(db, "s1"))
    assert s["register"] == "casual" and "yaar" in s["fillers"] and s["address"] == "tum"
    out = STY.apply("Bilkul sahi! Ab agla sawaal boliye.", s, "hinglish", seed="x")
    assert "boliye" not in out and "bolo" in out


def test_style_follows_polite_students_and_never_mirrors_rude_words(db):
    for t in ("sir aap please samjhaiye", "ji aap dobara bataiye", "aapka bahut dhanyavaad sir"):
        STY.observe(db, "s2", t)
    s = STY.summary(STY.get(db, "s2"))
    assert s["register"] == "polite" and s["address"] == "aap"
    assert "kijiye" in STY.apply("Ek baar phir koshish karo.", s, "hinglish")
    STY.observe(db, "s1", "ye bc sawaal hai yaar")
    assert "bc" not in STY.get(db, "s1")["fillers"]


def test_style_never_changes_numbers(db):
    for t in ("yaar mast", "bro cool yaar", "yaar acha"):
        STY.observe(db, "s1", t)
    s = STY.summary(STY.get(db, "s1"))
    out = STY.apply("Bilkul sahi! 3/4 + 1/8 = 7/8. Ab aap 2/3 + 1/6 kijiye.", s, "hinglish", seed="n")
    assert "3/4 + 1/8 = 7/8" in out and "2/3 + 1/6" in out


def test_student_can_ask_for_friend_or_formal_style(db, no_llm):
    r = brain.handle(db, "student", "s1", "mujhse dost ki tarah baat karo")
    assert r["data"]["talking_style"]["register"] == "casual"
    r = brain.handle(db, "student", "s1", "formal raho please")
    assert r["data"]["talking_style"]["register"] == "formal"
    r = brain.handle(db, "student", "s1", "jaise pehle baat karo")
    assert r["data"]["talking_style"]["override"] is None


# ---- UX refinement: parents read plain words, never the teacher's diagnostics -----------------------------------------

@pytest.mark.parametrize("lang", ["en", "hinglish"])
def test_parent_reasons_are_plain_language(lang):
    raw = ["a misconception persisted after re-teaching: Adds numerators and adds denominators: persisted after 1 remediation(s).",
           "2 overdue assignments (HW1, HW2)", "attendance 60% over the last 10 marked days", "accuracy fell from 80% to 40% this week",
           "needs hints for most answers in percentages", "no learning activity in the last 7 days"]
    out = F.parent_reasons(raw, "Asha", lang)
    assert len(out) == len(raw)
    joined = " ".join(out).lower()
    for jargon in ("remediation", "misconception", "persisted", "marked days", "accuracy", "re-teaching"):
        assert jargon not in joined, jargon
    assert all("asha" in o.lower() for o in out)


def test_briefing_and_overview_carry_no_teacher_jargon(learned, no_llm):
    learned.x("INSERT INTO users(id, name, role, language, created_at) VALUES('pp','Meena','parent','en',0)")
    for lang in ("en", "hinglish"):
        b = F.briefing(learned, "s1", lang)
        o = F.overview(learned, "s1", lang)
        text = (b["say"] + " ".join(b["teacher_intervention"]["reasons"]) + " ".join(o["intervention"]["reasons"])).lower()
        assert "remediation" not in text and "persisted after" not in text
