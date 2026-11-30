"""The voice agent: roles, understanding (LLM plan and rules fallback), guards, Gnani client and verbalisation.

No network: the LLM and Gnani are replaced by fakes, so what is tested is everything around them, which is
where the guarantees live (number-lock, no answer leaks, parent privacy, noisy-number handling).
"""
from fractions import Fraction as F

import httpx
import pytest

from pramana import llm
from pramana.agent import brain, tools, users
from pramana.db import DB
from pramana.guru import curriculum, session as S
from pramana.guru.spoken import read
from pramana.voice import gnani
from pramana.voice.verbalize import number_words, verbalize


@pytest.fixture()
def db(tmp_path):
    d = DB(tmp_path / "a.sqlite")
    users.ensure(d)
    d.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s1','Ramam','beginner','hinglish',0)")
    d.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s2','Asha','beginner','en',0)")
    return d


@pytest.fixture()
def no_llm(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda role="generator": False)


def fake_llm(monkeypatch, plan: dict):
    """Make the agent model return `plan` (missing keys filled with null)."""
    full = brain._empty_plan(plan["action"])
    full.update(plan)
    monkeypatch.setattr(llm, "available", lambda role="generator": True)
    calls = []

    def ask(role, system, user, schema, **kw):
        calls.append({"role": role, "system": system, "user": user, "schema": schema})
        return dict(full)
    monkeypatch.setattr(llm, "ask", ask)
    return calls


# --------------------------------------------------------------------------- the screenshot: switching topics in Hindi

def test_topic_matching_understands_devanagari_and_negation():
    assert curriculum.match_topic("मुझे फ्रेक्शंस समझो प्लीज मेरा एग्जाम है") == "m-frac-add"
    assert curriculum.match_topic("अब मुझे फ्रेक्शंस नहीं डिवीजन सिखाओ") == "m-frac-div"
    assert curriculum.match_topic("मुझे फ्रेक्शंस नहीं सीखना अभी मुझे परसेंटेज सिखाओ") == "m-pct"
    assert curriculum.match_topic("not fractions, teach me equations") == "m-lin-eq"
    assert curriculum.match_topic("Teach me dividing fractions") == "m-frac-div"
    assert curriculum.match_topic("fractions nahi") is None


def test_the_screenshot_conversation_switches_topic_even_without_an_llm(db, no_llm):
    a = brain.handle(db, "student", "s1", "मुझे फ्रेक्शंस समझो प्लीज मेरा एग्जाम है")
    assert a["concept"] == "m-frac-add" and a["understood"]["source"] == "rules"
    b = brain.handle(db, "student", "s1", "अब मुझे फ्रेक्शंस नहीं डिवीजन सिखाओ")
    assert b["concept"] == "m-frac-div"
    c = brain.handle(db, "student", "s1", "मुझे फ्रेक्शंस नहीं सीखना अभी मुझे परसेंटेज सिखाओ")
    assert c["concept"] == "m-pct"
    assert a["say"] != b["say"] != c["say"]


def test_llm_plan_drives_the_lesson_without_any_trigger_phrase(db, monkeypatch):
    calls = fake_llm(monkeypatch, {"action": "start_topic", "concept": "m-pct", "reply_language": "hinglish"})
    r = brain.handle(db, "student", "s1", "yaar kal paper hai, woh sau mein se kitna wala chapter kara do")
    assert r["concept"] == "m-pct" and r["understood"]["source"] == "llm"
    assert calls and calls[0]["role"] == "agent"
    assert "start_topic" in calls[0]["schema"]["properties"]["action"]["enum"]
    assert r["lang"] == "hinglish"


def test_bare_numbers_skip_the_model(db, monkeypatch):
    fake_llm(monkeypatch, {"action": "start_topic", "concept": "m-pct"})
    brain.handle(db, "student", "s1", "teach me percentages")
    monkeypatch.setattr(llm, "ask", lambda *a, **k: pytest.fail("the model should not be called for a bare number"))
    r = brain.handle(db, "student", "s1", "50")
    assert r["understood"]["source"] == "fast" and r["evidence"] is not None


def test_answer_text_is_used_only_when_the_reader_finds_no_number(db, monkeypatch):
    fake_llm(monkeypatch, {"action": "start_topic", "concept": "m-pct"})
    brain.handle(db, "student", "s1", "percentage")
    key = S.Lesson(db, "s1").problem.key
    fake_llm(monkeypatch, {"action": "answer", "answer_text": str(key)})
    # the reader finds no number in these words, so the model's digits (answer_text) are used
    r = brain.handle(db, "student", "s1", "उत्तर वही है जो मैंने पहले सोचा था")
    assert r["evidence"]["kind"] == "correct"


def test_a_number_the_reader_finds_wins_over_the_models_answer_text(db, monkeypatch):
    fake_llm(monkeypatch, {"action": "start_topic", "concept": "m-pct"})
    brain.handle(db, "student", "s1", "percentage")
    key = S.Lesson(db, "s1").problem.key
    if key == 60:
        pytest.skip("problem key happens to be 60")
    fake_llm(monkeypatch, {"action": "answer", "answer_text": str(key)})
    # "साठ" is 60 (the Devanagari reader knows it): the model cannot turn the student's 60 into the right answer
    r = brain.handle(db, "student", "s1", "उत्तर है साठ के आसपास शायद")
    assert r["evidence"]["kind"] != "correct"


def test_a_doubt_answer_never_gives_away_the_open_question(db, monkeypatch):
    fake_llm(monkeypatch, {"action": "start_topic", "concept": "m-pct"})
    brain.handle(db, "student", "s1", "percentage")
    pr = S.Lesson(db, "s1").problem
    leak = f"Easy, the answer is {read(str(pr.key)).answer.numerator if pr.key.denominator == 1 else pr.key}."
    fake_llm(monkeypatch, {"action": "doubt", "say": leak})
    r = brain.handle(db, "student", "s1", "percent ka matlab kya hota hai?")
    assert "the answer is" not in r["say"].lower() and "Hint" in r["say"]
    assert pr.text in r["say"]                                      # and Guru goes back to its question


def test_noisy_input_gets_a_clarifying_question_not_an_action(db, monkeypatch):
    fake_llm(monkeypatch, {"action": "start_topic", "concept": "m-frac-mul"})
    brain.handle(db, "student", "s1", "multiply fractions")
    before = S.Lesson(db, "s1").problem.text
    fake_llm(monkeypatch, {"action": "clarify", "say": "Sorry, kya aapne 'hint' bola?"})
    r = brain.handle(db, "student", "s1", "हम्म... खर्र... int")
    assert r["say"].startswith("Sorry") and S.Lesson(db, "s1").problem.text == before


def test_llm_failure_falls_back_to_rules(db, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda role="generator": True)

    def boom(*a, **k):
        raise llm.LLMError("timeout")
    monkeypatch.setattr(llm, "ask", boom)
    r = brain.handle(db, "student", "s1", "teach me equations")
    assert r["concept"] == "m-lin-eq" and r["understood"]["source"] == "rules" and "timeout" in r["understood"]["error"]


# --------------------------------------------------------------------------- teacher

def _lesson_history(db):
    from pramana.guru import simulate as SM
    import random

    for i, bugs in enumerate((["mul-cross"], ["mul-cross"], [])):
        sid = f"c{i}"
        db.x("INSERT INTO students(id, name, level, language, created_at) VALUES(?,?,?,?,0)", (sid, f"Kid{i}", "intermediate", "en"))
        SM.converse(db, SM.SimStudent(sid, sid, bugs, style="digits", lang="en", rng=random.Random(i), learn_rate=0.0), "m-frac-mul", 8)


def test_teacher_answer_must_pass_the_number_lock(db, monkeypatch):
    _lesson_history(db)
    t = users.create(db, "Mrs Rao", "teacher")
    fake_llm(monkeypatch, {"action": "class_question", "say": "97 students are struggling with fractions."})
    r = brain.handle(db, "teacher", t["id"], "kaun se bachche fractions mein kamzor hain?")
    assert "97" not in r["say"]                                     # invented number rejected -> computed answer
    snap = tools.teacher_snapshot(db)
    fake_llm(monkeypatch, {"action": "class_question", "say": f"{snap['class_size']} students have had lessons."})
    r = brain.handle(db, "teacher", t["id"], "how many students?")
    assert r["say"].startswith(str(snap["class_size"]))


def test_teacher_can_ask_for_a_practice_set_by_voice(db, monkeypatch):
    t = users.create(db, "Mr Iyer", "teacher")
    fake_llm(monkeypatch, {"action": "practice_set", "concept": "m-pct", "group": "extend", "count": 3})
    r = brain.handle(db, "teacher", t["id"], "percentage ke 3 mushkil sawaal bana do homework ke liye")
    assert len(r["data"]["practice"]["items"]) == 3 and r["navigate"] == {"view": "practice"}


def test_teacher_student_report_opens_their_profile(db, monkeypatch):
    _lesson_history(db)
    t = users.create(db, "Mrs Rao", "teacher")
    fake_llm(monkeypatch, {"action": "student_report", "student": "kid 1"})
    r = brain.handle(db, "teacher", t["id"], "how is kid one doing")
    assert r["navigate"]["view"] == "student" and r["navigate"]["id"] == "c1"


# --------------------------------------------------------------------------- parent

def test_parent_hears_only_about_their_own_child(db, no_llm):
    p = users.create(db, "Sunita", "parent", "hinglish", children=["s1"])
    r = brain.handle(db, "parent", p["id"], "Asha kaisi chal rahi hai?", child_id="s2")      # not her child
    assert r["child_id"] == "s1" and "Asha" not in r["say"]
    assert users.is_child(db, p["id"], "s1") and not users.is_child(db, p["id"], "s2")


def test_parent_without_children_is_told_to_link_one(db, no_llm):
    p = users.create(db, "Ravi", "parent")
    r = brain.handle(db, "parent", p["id"], "how is my son doing")
    assert "link" in r["say"].lower()


def test_parent_llm_answer_is_number_locked(db, monkeypatch):
    p = users.create(db, "Sunita", "parent", children=["s1"])
    fake_llm(monkeypatch, {"action": "child_question", "say": "Ramam scored 95% this week!", "reply_language": "en"})
    r = brain.handle(db, "parent", p["id"], "how is he doing")
    assert "95" not in r["say"]


def test_greeting_for_every_role(db):
    t = users.create(db, "T", "teacher")
    p = users.create(db, "P", "parent", children=["s1"])
    assert "Ramam" in brain.greet(db, "student", "s1")["say"]
    assert brain.greet(db, "teacher", t["id"])["say"]
    assert "Ramam" in brain.greet(db, "parent", p["id"])["say"]


# --------------------------------------------------------------------------- Gnani client

class _Resp:
    def __init__(self, data=None, content=b"", status=200):
        self._data, self.content, self.status_code = data, content, status
        self.text = str(data)
        self.headers = {"content-type": "audio/mpeg"}

    def json(self):
        return self._data


def test_prisma_dual_pass_surfaces_a_possibly_misheard_number(monkeypatch):
    monkeypatch.setattr(gnani.config, "GNANI_API_KEY", "k")
    sent = []

    def post(url, headers=None, data=None, files=None, timeout=None, **kw):
        sent.append(data)
        text = "jawab fifteen hai" if data["format"] == "codemix" else "jawab 50 hai"
        return _Resp({"success": True, "transcript": text, "model": "prisma-v3.0", "detected_language_code": "hi-IN"})
    monkeypatch.setattr(gnani, "_post", post)
    out = gnani.transcribe(b"\0" * 4000, previous_text="What is 25% of 200?", keyterms=["Ramam"])
    assert out["text"] == "jawab fifteen hai" and out["alternatives"] == ["jawab 50 hai"]
    assert {d["format"] for d in sent} == {"codemix", "transcribe"}
    assert all(d["model"] == "prisma-v3.0" and d["previous_text"].startswith("What is") for d in sent)
    assert "Ramam" in sent[0]["keyterms"]
    # ...and the lesson treats the disagreement as a hearing problem, not a misconception
    from pramana.guru import diagnosis as D, problems as P
    pr = P.Problem("m-lin-eq", "lin-eq", {"a": 2, "b": 10, "c": 110}, 1, "neutral", "50", "", {}, None)
    assert D.classify(pr, out["text"], None, out["alternatives"]).kind == "speech"


def test_prisma_survives_one_failed_pass(monkeypatch):
    monkeypatch.setattr(gnani.config, "GNANI_API_KEY", "k")

    def post(url, data=None, **kw):
        if data["format"] == "codemix":
            raise httpx.ConnectError("down")
        return _Resp({"success": True, "transcript": "3/4", "model": "prisma-v3.0"})
    monkeypatch.setattr(gnani, "_post", post)
    assert gnani.transcribe(b"\0" * 4000)["text"] == "3/4"


def test_timbre_request_and_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(gnani.config, "GNANI_API_KEY", "k")
    monkeypatch.setattr(gnani.config, "CACHE", tmp_path)
    calls = []

    def post(url, headers=None, json=None, timeout=None, **kw):
        calls.append((url, json, headers))
        return _Resp(content=b"ID3audio")
    monkeypatch.setattr(gnani, "_post", post)
    audio, mime = gnani.synthesize("teen bata chaar", "hinglish")
    assert audio == b"ID3audio" and mime == "audio/mpeg"
    url, body, headers = calls[0]
    assert url.endswith("/api/v1/tts/inference") and headers["X-API-Key-ID"] == "k"
    assert body["model"] == "timbre-v3.0" and body["language"] == "hi-en" and body["voice"]
    gnani.synthesize("teen bata chaar", "hinglish")
    assert len(calls) == 1                                          # second time from the cache


def test_gnani_without_a_key_is_unavailable(monkeypatch):
    monkeypatch.setattr(gnani.config, "GNANI_API_KEY", "")
    with pytest.raises(gnani.GnaniUnavailable):
        gnani.transcribe(b"\0" * 4000)


# --------------------------------------------------------------------------- speaking numbers

@pytest.mark.parametrize("text, lang, expected", [
    ("What is 25% of 200?", "en", "What is twenty five percent of two hundred?"),
    ("3/4 + 1/4", "en", "three by four plus one by four"),
    ("Yeh try karo: 3/4 kitna hai?", "hinglish", "Yeh try karo: teen bata chaar kitna hai?"),
    ("₹250 ka 10%", "hinglish", "do sau pachaas rupaye ka das percent"),
    ("x = -3", "en", "x equals minus three"),
    ("2.5 × 4", "en", "two point five times four"),
    ("125000 people", "en", "one lakh twenty five thousand people"),
])
def test_verbalize(text, lang, expected):
    assert verbalize(text, lang) == expected


def test_number_words_round_trip_with_the_reader():
    for n in (7, 25, 60, 99, 150, 1000, 2025):
        assert read(number_words(n, "en")).answer == F(n)
