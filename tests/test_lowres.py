"""Low-Resource Learning Mode (classroom, shared device, offline, phone) and the conversation fixes. No model, no network."""
import time

import pytest

from pramana.agent import brain, lang as LANG, users
from pramana.db import DB
from pramana.guru import curriculum, memory, problems as P, session as S, teach
from pramana.school import devices, ivr, live_class, offline, store


@pytest.fixture()
def db(tmp_path, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GNANI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    d = DB(tmp_path / "l.sqlite")
    memory.ensure(d)
    devices.ensure(d)
    offline.ensure(d)
    ivr.ensure(d)
    return d


@pytest.fixture()
def klass(db):
    t = users.create(db, "Sunita", "teacher", "en")
    c = store.create_class(db, "6", "maths", teacher_id=t["id"])
    store.onboard(db, c["id"], store.parse_roster("Aarav Sharma\nDiya Patel\nKabir Rao\nMeena Iyer"))
    return t, store.get_class(db, c["id"])


# --------------------------------------------------------------------------- language, rules, explainer

@pytest.mark.parametrize("text, code", [("मुझे फ्रैक्शन समझाओ", "hi"), ("mujhe fractions samjhao", "hinglish"),
                                        ("please explain fractions to me", "en"), ("எனக்கு பின்னங்களை விளக்கு", "ta"), ("25", None)])
def test_language_is_detected_per_utterance(text, code):
    assert LANG.detect(text) == code


def test_parent_message_strips_the_instruction_in_devanagari(db):
    plan = brain._rules_plan("parent", "मेरे बेटे की teacher को बता दीजिए कि उसकी कल तबीयत खराब थी", {})
    assert plan["action"] == "message_teacher" and plan["message"].startswith("उसकी कल तबीयत")


def test_screen_actions_are_matched_by_meaning_words_without_a_model():
    acts = [{"id": "upload", "label": "Upload material", "keywords": ["upload", "chapter", "pdf"]},
            {"id": "publish", "label": "Publish homework", "keywords": ["publish", "bhej"]}]
    assert brain._rules_plan("teacher", "please upload the chapter pdf", {"screen_actions": acts})["ui_action"] == "upload"


@pytest.mark.parametrize("concept", [c["id"] for c in curriculum.CONCEPTS if c["id"] != "m-arith"])
def test_every_concept_has_a_pictured_explanation(concept):
    card = teach.designed(concept, "en", "kitchen", seed=1)
    assert len(card["steps"]) >= 3 and card["steps"][0]["say"]
    assert any(s["visual"] for s in card["steps"])
    assert teach.designed(concept, "hinglish", "cricket", seed=1)["steps"][0]["say"]


def test_explainer_addresses_a_held_misconception():
    card = teach.designed("m-frac-add", "en", misconception="add-across", seed=2)
    assert "rule" in card["steps"][0]["say"].lower()


def test_lesson_teaches_before_asking_and_explains_again_on_request(db):
    db.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s1','Asha','beginner','en',0)")
    r = S.start(db, "s1", concept="m-frac-add", lang="en")
    assert r["teach"] and r["teach"]["steps"] and "Try this one" in r["say"]
    r2 = brain.handle(db, "student", "s1", "I still don't get it, explain it again with a picture")
    assert r2["understood"]["action"] == "explain" and r2.get("teach")


# --------------------------------------------------------------------------- classroom mode

def test_classroom_mode_by_voice_records_each_student_separately(db, klass):
    t, c = klass
    r = brain.handle(db, "teacher", t["id"], "Aaj class 6 ko fractions padhana hai")
    assert r["understood"]["action"] == "classroom_live" and r["navigate"] == {"view": "classmode"}
    live = live_class.get(db, t["id"])
    pr = P.Problem.from_dict(live["problem"])
    bug = next((v for k, v in pr.bugs.items() if v != pr.answer), None)
    brain.handle(db, "teacher", t["id"], f"Aarav says {pr.answer}")
    if bug:
        brain.handle(db, "teacher", t["id"], f"Diya ne kaha {bug}")
    brain.handle(db, "teacher", t["id"], f"group 2 says {pr.answer}")
    r = brain.handle(db, "teacher", t["id"], "answers dikhao")
    assert "got it right" in r["say"] or "sahi" in r["say"]
    t2 = live_class.tally(live_class.get(db, t["id"]))
    assert t2["answered"] == (3 if bug else 2) and t2["correct"] == 2
    aarav = next(s for s in c["students"] if s["name"] == "Aarav Sharma")
    rows = db.q("SELECT * FROM guru_attempts WHERE student_id=? AND source='classroom'", (aarav["id"],))
    assert len(rows) == 1 and rows[0]["correct"] == 1
    r = brain.handle(db, "teacher", t["id"], "agla sawaal")
    assert live_class.get(db, t["id"])["round"] == 2
    r = brain.handle(db, "teacher", t["id"], "class khatam karo")
    assert live_class.get(db, t["id"]) is None and ("ended" in r["say"] or "khatam" in r["say"].lower())


@pytest.mark.parametrize("text, who, ans", [("Aarav ne kaha teen bata chaar", "Aarav", "teen bata chaar"), ("group 2 says 50", "group 2", "50"),
                                             ("Diya and Kabir say 3/5", "Diya and Kabir", "3/5"), ("Meena: 7", "Meena", "7")])
def test_split_answer(text, who, ans):
    assert live_class.split_answer(text) == (who, ans)


# --------------------------------------------------------------------------- shared device

def test_shared_device_switches_students_by_voice_and_keeps_records_apart(db, klass):
    t, c = klass
    d = devices.register(db, "Tablet 1", c["id"])
    a = devices.switch(db, d["id"], text="Main Diya hoon")
    assert a["name"] == "Diya Patel"
    b = devices.switch(db, d["id"], text="ab Kabir ki baari")
    assert b["name"] == "Kabir Rao"
    nxt = devices.switch(db, d["id"], text="next student")
    assert nxt["name"] != "Kabir Rao"
    info = devices.get(db, d["id"])
    assert info["current_student"] == nxt["id"] and len(info["recent"]) == 3
    assert sum(1 for r in info["recent"] if r["ended_at"] is None) == 1


# --------------------------------------------------------------------------- offline

def test_offline_pack_checks_locally_and_sync_is_idempotent(db, klass):
    t, c = klass
    sid = c["students"][0]["id"]
    pk = offline.pack(db, student_id=sid, concepts=["m-frac-add", "m-pct"], per_concept=4, seed=3)
    assert len(pk["concepts"]) == 2 and len(pk["concepts"][0]["problems"]) == 4 and pk["concepts"][0]["card"]["steps"]
    item = pk["concepts"][0]["problems"][0]
    assert item["key"] and item["solution"] and all("remedy" in b for b in item["bugs"].values())
    resp = [{"id": "r1", "student_id": sid, "problem": item["problem"], "answer": item["key"], "ts": time.time()}]
    assert offline.sync(db, resp)["synced"] == 1
    assert offline.sync(db, resp) == {"synced": 0, "already_synced": 1, "failed": 0}
    assert db.one("SELECT COUNT(*) AS n FROM guru_attempts WHERE student_id=? AND source='offline'", (sid,))["n"] == 1


# --------------------------------------------------------------------------- phone (IVR)

def test_phone_call_with_code_keypad_fraction_and_feedback(db, klass):
    t, c = klass
    sid = c["students"][1]["id"]
    code = ivr.code_for(db, sid)
    s = ivr.step(db, "call1", caller="+91 98765 43210")
    assert "1 dabaiye" in s["say"] and s["expect"]["digits"] == 1
    s = ivr.step(db, "call1", digits="2")
    assert "code" in s["say"].lower()
    s = ivr.step(db, "call1", digits=code)
    assert "Question" in s["say"] and s["expect"]["finish"] == "#"
    pr = P.Problem.from_dict(db.get_kv("ivr:call:call1")["problem"])
    keys = str(pr.answer).replace("/", "*") + "#"
    s = ivr.step(db, "call1", digits=keys)
    assert s["say"].startswith("Correct")
    s = ivr.step(db, "call1", digits="0")
    assert s["end"] and "1 correct" in s["say"]
    assert db.one("SELECT COUNT(*) AS n FROM guru_attempts WHERE student_id=? AND source='ivr'", (sid,))["n"] == 1
    # the phone number is now remembered: the next call skips the code
    s = ivr.step(db, "call2", caller="9876543210")
    s = ivr.step(db, "call2", digits="1")
    assert "Namaste" in s["say"] and "Sawaal" in s["say"]


def test_twiml_rendering():
    xml = ivr.twiml({"say": "Hi", "speak": "Hi & bye", "lang": "en", "expect": {"digits": 4, "speech": False}, "end": False}, "https://x/api/ivr/twilio")
    assert "<Gather" in xml and 'numDigits="4"' in xml and "Hi &amp; bye" in xml
    assert "<Hangup/>" in ivr.twiml({"say": "Bye", "speak": "Bye", "lang": "en", "expect": None, "end": True}, "u")


# --------------------------------------------------------------------------- group practice, joining the class, offline extras

from pramana.school import groups  # noqa: E402


def test_group_practice_takes_turns_and_saves_each_student_separately(db, klass):
    t, c = klass
    roster = c["students"]
    g = groups.handle_utterance(db, "dev1", "Group mein Aarav, Diya aur Kabir hain, fractions practice karo", roster)
    assert [m["name"] for m in g["members"]] == ["Aarav Sharma", "Diya Patel", "Kabir Rao"] and g["current"]["name"] == "Aarav Sharma"
    for expect_next in ("Diya Patel", "Kabir Rao", "Aarav Sharma"):
        pr = P.Problem.from_dict(groups.get(db, "dev1")["problem"])
        r = groups.handle_utterance(db, "dev1", str(pr.answer), roster)
        assert r["current"]["name"] == expect_next and r["correct"]
    for m in roster[:3]:
        n = db.one("SELECT COUNT(*) AS n FROM guru_attempts WHERE student_id=? AND source='group'", (m["id"],))["n"]
        assert n == 1                                    # one answer each, under their own profile
    r = groups.handle_utterance(db, "dev1", "group khatam", roster)
    assert r["ended"] and "own profile" in r["say"]


def test_short_individual_assessment_ends_after_each_student_answers(db, klass):
    t, c = klass
    members = c["students"][:2]
    groups.start(db, "dev2", members, "m-pct", "assessment", per_student=2)
    r = None
    for _ in range(4):
        pr = P.Problem.from_dict(groups.get(db, "dev2")["problem"])
        r = groups.answer(db, "dev2", str(pr.answer))
    assert r["done"] and all(x["score"] == 2 for x in r["summary"])


def test_group_tablet_joins_the_teachers_classroom_session(db, klass):
    t, c = klass
    live = live_class.start(db, t["id"], "m-pct", c["id"])
    joined = live_class.join(db, live["join_code"])
    assert joined["question"] == live["question"]
    pr = P.Problem.from_dict(live_class.get(db, t["id"])["problem"])
    live_class.record(db, t["id"], "group 3", str(pr.answer))
    assert live_class.tally(live_class.get(db, t["id"]))["correct"] == 1
    live_class.end(db, t["id"])
    with pytest.raises(KeyError):
        live_class.join(db, live["join_code"])


def test_offline_pack_has_quiz_cached_doubts_and_roster(db, klass):
    t, c = klass
    pk = offline.pack(db, class_id=c["id"], concepts=["m-frac-div"], per_concept=3, seed=1)
    k = pk["concepts"][0]
    assert len(k["quiz"]) == 5 and k["faq"] and any("why" in f["keys"] for f in k["faq"])
    assert len(pk["roster"]) == 4 and "media" in pk
