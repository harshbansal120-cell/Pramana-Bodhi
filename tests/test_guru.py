"""Guru (Pramāṇa Bodhi): spoken-answer reading, checked problems, diagnosis, the lesson flow and teacher analytics.

No model calls and no network: everything Guru decides is computed, so it is tested directly.
"""
import random
from fractions import Fraction as F

import pytest

from pramana.db import DB
from pramana.guru import diagnosis as D
from pramana.guru import memory, misconceptions as M, problems as P, session as S, simulate as SM, teacher as TS
from pramana.guru.spoken import read


# --------------------------------------------------------------------------- reading spoken answers

@pytest.mark.parametrize("text, expected", [
    ("I think it's 25 because 25 divided by 200 is something like", "25"),
    ("teen bata chaar", "3/4"), ("dedh sau", "150"), ("pachaas hoga", "50"), ("jawab chalis hai", "40"),
    ("three fourths", "3/4"), ("two hundred and fifty", "250"), ("x = 7", "7"), ("saadhe teen", "7/2"),
    ("one and a half", "3/2"), ("२५", "25"), ("तीन बटा चार", "3/4"), ("the answer is 5/6 because 3 plus 2 is 5", "5/6"),
])
def test_reads_numbers_from_english_hindi_and_hinglish(text, expected):
    assert read(text).answer == F(expected)


def test_do_is_two_only_in_a_number_context():
    assert read("do bata paanch").answer == F(2, 5)
    assert read("mujhe do").answer is None          # "give me", not 2
    assert read("I do not know").answer is None


def test_reasoning_steps_are_extracted():
    r = read("I think it's 25 because 25 divided by 200 is something like")
    assert (F(25), "/", F(200)) in r.operations and r.hedged


# --------------------------------------------------------------------------- problems

def test_every_problem_key_differs_from_every_buggy_answer():
    rng = random.Random(0)
    for concept in P.KIND:
        for d in (1, 2, 3):
            for _ in range(15):
                pr = P.make(concept, d, "neutral", "en", rng)
                assert all(F(v) != pr.key for v in pr.bugs.values()), (concept, pr.params)


@pytest.mark.parametrize("m", M.LIBRARY, ids=lambda m: m.id)
def test_follow_up_item_discriminates_its_misconception(m):
    rng = random.Random(1)
    pr = P.make(m.concept, 2, "neutral", "en", rng, probe_for=m.id)
    target = F(pr.bugs[m.id])
    assert target != pr.key
    assert [k for k, v in pr.bugs.items() if F(v) == target] == [m.id]   # no other rule gives the same wrong answer
    assert M.remedy(m, pr.params, "en") and M.remedy(m, pr.params, "hinglish")
    assert "answer" in m.conflict(pr.params)


def test_retelling_keeps_the_numbers():
    pr = P.make("m-pct", 1, "neutral", "en", random.Random(3))
    told = P.retell(pr, "cricket", "en")
    assert told.answer == pr.answer and told.context == "cricket" and str(pr.params["n"]) in told.text


def test_hint_does_not_give_the_answer_away():
    rng = random.Random(5)
    for concept in ("m-pct", "m-lin-eq", "m-frac-add", "m-frac-div"):
        pr = P.make(concept, 2, "neutral", "en", rng)
        assert P.solution(pr, "en").count(str(pr.answer)) >= 1
        assert f"= {pr.answer}" not in P.hint(pr, "en")


# --------------------------------------------------------------------------- diagnosis

def _pct(p=25, n=200, probe_for=None):
    params = {"p": p, "n": n}
    return P.Problem("m-pct", "pct", params, 1, "neutral", str(F(n * p, 100)), "", {k: str(v) for k, v in P.bug_outputs("pct", params).items()}, probe_for)


def test_one_matching_answer_raises_a_hypothesis_but_never_a_diagnosis():
    diag = D.Diagnoser()
    pr = _pct()
    ev = D.classify(pr, "I think it's 25 because 25 divided by 200 is something like")
    assert ev.kind == "misconception" and "pct-reverse-division" in ev.reasoning
    diag.update(pr, ev)
    assert diag.h["pct-reverse-division"].status == "suspected"
    assert D.next_move(ev, diag, "m-pct")["action"] == "probe"


def test_two_items_confirm_and_correct_follow_ups_rule_out():
    diag = D.Diagnoser()
    a, b = _pct(25, 200), _pct(20, 150, probe_for="pct-reverse-division")
    diag.update(a, D.classify(a, "1/8"))
    diag.update(b, D.classify(b, "2/15"))
    assert diag.h["pct-reverse-division"].status == "confirmed"

    other = D.Diagnoser()
    other.update(a, D.classify(a, "1/8"))
    for p, n in ((20, 150), (40, 300)):
        pr = _pct(p, n, probe_for="pct-reverse-division")
        other.update(pr, D.classify(pr, str(F(n * p, 100))))
    assert other.h["pct-reverse-division"].status in ("ruled_out", "open")


def test_a_possibly_misheard_number_is_never_used_as_evidence():
    pr = P.Problem("m-lin-eq", "lin-eq", {"a": 2, "b": 10, "c": 110}, 1, "neutral", "50", "", {}, None)
    ev = D.classify(pr, "fifteen", asr_confidence=0.7, alternatives=["fifty"])
    assert ev.kind == "speech"
    diag = D.Diagnoser()
    assert diag.update(pr, ev) == []
    assert D.next_move(ev, diag, "m-lin-eq")["action"] == "confirm_number"
    assert D.classify(pr, "fifteen").kind != "speech"            # typed input is not second-guessed


def test_slip_signatures():
    assert D.slip_signature(F(-12), F(12)) == "sign"
    assert D.slip_signature(F(1200), F(12)) == "power_of_ten"
    assert D.slip_signature(F(52), F(50)) == "near_miss"
    assert D.slip_signature(F(4, 7), F(5, 7)) == "numerator_off_by_one"


def test_right_answer_with_a_buggy_step_is_flagged():
    pr = _pct(50, 100)
    ev = D.classify(pr, "50 because 50 divided by 100 is half so 50")
    assert ev.kind == "correct" and ev.shaky_reasoning


# --------------------------------------------------------------------------- lesson flow

@pytest.fixture()
def db(tmp_path):
    d = DB(tmp_path / "g.sqlite")
    memory.ensure(d)
    d.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s1','Asha','beginner','en',0)")
    return d


def _force(db, pr, phase="answer"):
    lesson = S.Lesson(db, "s1")
    lesson._set_problem(pr)
    lesson.s["phase"] = phase
    db.set_kv(S._key("s1"), lesson.s)


def test_the_briefs_percentage_example(db):
    S.start(db, "s1", concept="m-pct", lang="en")
    _force(db, _pct())
    r = S.turn(db, "s1", "I think it's 25 because 25 divided by 200 is something like")
    assert r["phase"] == "conflict" and "You divided 25 by 200" in r["say"] and "200 rupees" in r["say"]
    assert all(h["status"] != "confirmed" for h in r["hypotheses"])
    r = S.turn(db, "s1", "I would divide 200 into four equal parts. 50 rupees")
    assert r["say"].startswith("Correct!") and "25% of 200 is 50" in r["say"] and r["phase"] == "probe"
    assert r["problem"]["probe_for"] == "pct-reverse-division"


def test_requests_repeat_simplify_context_and_language(db):
    first = S.start(db, "s1", concept="m-frac-add", lang="en")
    assert S.turn(db, "s1", "can you repeat that")["say"] == first["say"]
    assert S.turn(db, "s1", "simpler please")["problem"]["difficulty"] == 1
    r = S.turn(db, "s1", "explain this using a cricket example")
    assert r["context"] == "cricket" and "over" in r["say"].lower()
    assert S.turn(db, "s1", "hindi mein batao")["lang"] == "hinglish"


def test_number_lock_rejects_changed_numbers():
    assert S.number_lock("25% of 200 is 50.", "So, 25 percent... of 200 is 50!".replace(" percent", "%"))
    assert not S.number_lock("25% of 200 is 50.", "25% of 200 is 40.")


def test_memory_revisits_an_earlier_misconception(db):
    diag = D.Diagnoser()
    a = P.Problem("m-frac-add", "frac-add", {"a": 1, "b": 2, "c": 1, "d": 3}, 2, "neutral", "5/6", "",
                  {k: str(v) for k, v in P.bug_outputs("frac-add", {"a": 1, "b": 2, "c": 1, "d": 3}).items()})
    b = P.Problem("m-frac-add", "frac-add", {"a": 1, "b": 4, "c": 2, "d": 3}, 2, "neutral", "11/12", "",
                  {k: str(v) for k, v in P.bug_outputs("frac-add", {"a": 1, "b": 4, "c": 2, "d": 3}).items()})
    diag.update(a, D.classify(a, "2/5"))
    diag.update(b, D.classify(b, "3/7"))
    memory.save_diagnoser(db, "s1", diag)
    r = S.start(db, "s1", concept="m-lin-eq", lang="en")
    assert r["phase"] == "revisit" and "adding and subtracting fractions" in r["say"]


# --------------------------------------------------------------------------- simulated students and the teacher

def test_simulated_class_feeds_the_teacher_studio(db):
    for i, bugs in enumerate([["mul-cross"], ["mul-cross"], [], ["div-no-flip"]]):
        sid = f"t{i}"
        db.x("INSERT INTO students(id, name, level, language, created_at) VALUES(?,?,?,?,0)", (sid, f"S{i}", "intermediate", "en"))
        SM.converse(db, SM.SimStudent(sid, sid, bugs, rng=random.Random(i), slip=0, asr_noise=0), M.BY_ID[bugs[0]].concept if bugs else "m-frac-mul", 14)
    ov = TS.overview(db)
    assert ov["students"] == 4
    names = {m["misconception_id"]: m for m in ov["misconceptions"]}
    assert names["mul-cross"]["confirmed"] + names["mul-cross"]["resolved"] >= 1
    clean = next(s for s in ov["roster"] if s["id"] == "t2")
    assert clean["confirmed"] == []                       # no false diagnosis for the student without a misconception
    ans = TS.ask(db, "What misconceptions do you see?")
    assert ans["answer"].startswith("Out of 4 students") and "cross-multiplies" in ans["answer"]
    sets = TS.practice_set(db, "m-frac-mul", "support", 3, seed=1)
    assert len(sets["items"]) == 3 and all(it["answer"] for it in sets["items"])
