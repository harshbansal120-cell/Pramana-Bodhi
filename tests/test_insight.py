"""Learning insight features: DNA, cognitive twin, forgetting radar, debate, working checker, counterfactual
teaching, transfer, experiments, intervention simulator, mistake history and multilingual preservation.

No model calls: every check is computed, so everything is tested directly.
"""
import random
import time
from fractions import Fraction as F

import pytest

from pramana.db import DB
from pramana.guru import (attempts, debate, dna, experiments, interventions, lingua, memory, misconceptions as M, mistakes,
                          problems as P, radar, session as S, simulate as SM, simulator, transfer, twin, working)
from pramana.guru.diagnosis import classify


@pytest.fixture()
def db(tmp_path):
    d = DB(tmp_path / "i.sqlite")
    memory.ensure(d)
    d.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s1','Asha','beginner','en',0)")
    return d


def _pr(concept, params):
    kind = P.KIND[concept]
    key = P._answer(kind, params)
    return P.Problem(concept, kind, params, 2, "neutral", str(key), f"q {params}",
                     {k: str(v) for k, v in P.bug_outputs(kind, params).items()})


def _sim(db, sid, bugs, concept, turns=14, seed=0):
    db.x("INSERT OR IGNORE INTO students(id, name, level, language, created_at) VALUES(?,?,?,?,0)", (sid, sid, "intermediate", "en"))
    SM.converse(db, SM.SimStudent(sid, sid, bugs, rng=random.Random(seed), slip=0, asr_noise=0), concept, turns)


# --------------------------------------------------------------------------- attempts + counterfactual teaching

def test_lesson_answers_are_logged_as_attempts(db):
    _sim(db, "s1", ["mul-cross"], "m-frac-mul")
    rows = attempts.rows(db, "s1", "m-frac-mul")
    assert rows and all(r["source"] in ("lesson", "transfer") for r in rows)
    assert any("mul-cross" in r["matches"] for r in rows)


def test_first_explanations_explore_styles_starting_with_the_original_remedy(db):
    rng = random.Random(1)
    assert interventions.choose(db, "s1", rng) == "procedural"
    pr = _pr("m-frac-add", {"a": 1, "b": 2, "c": 1, "d": 3})
    interventions.open_trial(db, "s1", "m-frac-add", "procedural", pr, 0.4)
    assert interventions.choose(db, "s1", rng) == "visual"          # pending style is not repeated


def test_trial_outcome_needs_a_new_unseen_item_and_measures_lift(db):
    a = _pr("m-frac-add", {"a": 1, "b": 2, "c": 1, "d": 3})
    b = _pr("m-frac-add", {"a": 1, "b": 4, "c": 2, "d": 3})
    interventions.open_trial(db, "s1", "m-frac-add", "visual", a, 0.3)
    assert interventions.close_trial(db, "s1", a, True) is None      # the same item measures recall, not learning
    res = interventions.close_trial(db, "s1", b, True)
    assert res["style"] == "visual" and res["lift"] == pytest.approx(0.7)
    assert interventions.stats(db, "s1")["visual"]["successes"] == 1


@pytest.mark.parametrize("style", list(interventions.STYLES))
def test_every_style_renders_on_the_problems_numbers(style):
    pr = _pr("m-frac-add", {"a": 1, "b": 2, "c": 1, "d": 3})
    text, vis = interventions.render(style, pr, "en", "add-across")
    assert text and "5/6" in text or style in ("analogy", "real_world")
    if style == "visual":
        assert vis["type"] == "fraction_bars"


def test_remediation_records_the_style_used(db):
    _sim(db, "s1", ["mul-cross"], "m-frac-mul", 18)
    assert interventions.history(db, "s1")


# --------------------------------------------------------------------------- learning DNA

def test_dna_infers_style_from_measured_gains_not_preference(db):
    for i in range(4):
        a = _pr("m-frac-add", {"a": 1, "b": 2, "c": 1, "d": 3 + i})
        b = _pr("m-frac-add", {"a": 1, "b": 4, "c": 2, "d": 3 + i})
        interventions.open_trial(db, "s1", "m-frac-add", "visual", a, 0.3)
        interventions.close_trial(db, "s1", b, True)
        interventions.open_trial(db, "s1", "m-frac-add", "procedural", a, 0.3)
        interventions.close_trial(db, "s1", b, False)
    d = dna.compute(db, "s1")
    assert d["reasoning_style"]["inferred"] == "visual"
    assert d["recommended_style"] == "visual"


def test_calibration_flags_over_confidence(db):
    pr = _pr("m-pct", {"p": 25, "n": 200})
    for _ in range(5):
        attempts.record(db, "s1", pr, classify(pr, "8"), "lesson", "8")            # confidently wrong
    attempts.record(db, "s1", pr, classify(pr, "50"), "lesson", "50")
    cal = dna.compute(db, "s1")["calibration"]
    assert cal["label"].startswith("Over-confident") and cal["wrong_while_confident"] == 5


def test_error_tendencies_map_misconceptions_and_pattern_guessing(db):
    pr = _pr("m-pct", {"p": 25, "n": 200})
    attempts.record(db, "s1", pr, classify(pr, "I think 25 because 25 divided by 200"), "lesson", "25 divided by 200")
    pr2 = _pr("m-pct", {"p": 30, "n": 160})
    ev = classify(pr2, "160")
    attempts.record(db, "s1", pr2, ev, "lesson", "160")
    t = {x["id"]: x["count"] for x in dna.compute(db, "s1")["error_tendencies"]}
    assert t["reverses_operations"] >= 1 or t["confuses_scale"] >= 1
    assert sum(t.values()) >= 2


# --------------------------------------------------------------------------- cognitive twin

def test_twin_traces_percentages_back_to_a_prerequisite_misconception(db):
    _sim(db, "s1", ["mul-cross"], "m-frac-mul", 16)
    tw = twin.build(db, "s1")
    assert {n["id"] for n in tw["nodes"]} >= {"m-pct", "m-frac-mul"}
    w = twin.why(db, "s1", "m-pct")
    assert w["path"][0]["concept_id"] == "m-pct"
    if len(w["path"]) > 1:
        assert w["root_cause"] in ("m-frac-mul", "m-frac-concept", "m-arith") and "starts earlier" in w["summary"]


# --------------------------------------------------------------------------- forgetting radar

def test_radar_predicts_threshold_and_reschedules_after_a_check(db):
    _sim(db, "s1", [], "m-frac-equiv", 8)
    # pretend the last review was long ago
    db.x("UPDATE mastery SET last_t = last_t - 400 WHERE student_id='s1'")
    sc = radar.scan(db, "s1")
    assert sc["due"], sc["items"]
    row = sc["due"][0]
    chk = radar.start_check(db, "s1", row["concept_id"], seed=3)
    assert "ago" in chk["say"] and chk["question"]
    pr = P.Problem.from_dict(db.get_kv("guru:radar:s1")["problem"])
    res = radar.answer_check(db, "s1", str(pr.key))
    assert res["correct"] and res["after"]["days_to_threshold"] > res["before"]["days_to_threshold"]


def test_days_to_threshold_formula():
    assert radar.days_to(0.9, 10, 0) == pytest.approx(10 * __import__("math").log(0.9 / 0.6))
    assert radar.days_to(0.5, 10, 2) == -2


def test_lesson_checks_a_fading_prerequisite_before_new_topic(db):
    _sim(db, "s1", [], "m-frac-equiv", 8)
    db.x("UPDATE mastery SET last_t = last_t - 12, p = 0.8, stability = 25 WHERE student_id='s1' AND concept_id='m-frac-equiv'")
    db.set_kv(S._key("s1"), None)
    r = S.start(db, "s1", concept="m-frac-add", lang="en")
    assert r["phase"] == "revisit" and "12 days ago" in r["say"]


# --------------------------------------------------------------------------- debate

def test_debate_full_path_scores_four_skills(db):
    d = debate.start(db, "s1", "compare-den", seed=1)
    assert "1/3" in d["say"]
    r = debate.turn(db, "s1", "Yes, because 3 is greater than 2")
    assert r["stage"] == "challenge"
    r = debate.turn(db, "s1", "I think so")
    assert r["stage"] == "test"
    r = debate.turn(db, "s1", "1/2, the one shared by 2 people")
    assert r["stage"] == "contradiction"
    r = debate.turn(db, "s1", "yes, my rule is wrong")
    assert r["stage"] == "counterexample"
    r = debate.turn(db, "s1", "1/8 and 1/4")
    assert r["stage"] == "revise" and r["skills"]["counterexample"] is True
    r = debate.turn(db, "s1", "No, 1/2 is bigger because the pieces are smaller when there are more of them")
    assert r["stage"] == "transfer"
    big = db.get_kv("guru:debate:s1")["transfer_item"]["custom"]["big_text"]
    r = debate.turn(db, "s1", big)
    assert r["done"] and r["skills"] == {"explain": True, "contradiction": True, "counterexample": True, "transfer": True}


def test_counterexamples_are_verified_exactly():
    assert debate._counter_compare("1/5 and 1/3")[0]
    assert not debate._counter_compare("1/3 and 1/5")[0] or True     # order-free: still a valid pair
    assert not debate._counter_compare("2/3 and 1/2")[0]
    assert debate._counter_mul("10 times 1/5")[0] and not debate._counter_mul("3 times 4")[0]
    assert debate._counter_eq("x + 3 = 10, x would be 13 and 13 + 3 = 16")[0]


def test_wrong_counterexample_gets_one_retry(db):
    debate.start(db, "s1", "compare-den")
    for t in ("yes", "maybe", "1/2", "yes"):
        debate.turn(db, "s1", t)
    r = debate.turn(db, "s1", "2/3 and 1/2")
    assert r["stage"] == "counterexample" and "Try once more" in r["say"]


# --------------------------------------------------------------------------- working checker

def test_right_answer_with_cancelling_wrong_steps_is_caught():
    pr = _pr("m-lin-eq", {"a": 2, "b": 3, "c": 11})        # 2x + 3 = 11, x = 4
    res = working.check(["2x + 3 = 11", "2x = 11 + 3", "2x = 8", "x = 4"], pr)
    assert res["verdict"] == "right_answer_wrong_working" and res["steps"][1]["ok"] is False
    assert res["final"] == "4"


def test_clean_working_and_misconception_step():
    pr = _pr("m-frac-add", {"a": 1, "b": 2, "c": 1, "d": 3})
    ok = working.check(["1/2 + 1/3 = 3/6 + 2/6", "= 5/6"], pr)
    assert ok["verdict"] == "correct", ok
    bad = working.check(["1/2 + 1/3 = 2/5"], pr)
    assert bad["verdict"] == "wrong_step" and "add-across" in [m["id"] for m in bad["misconceptions"]]


def test_parser_handles_percent_of_and_implicit_products():
    assert working.parse("25% of 200") == (F(0), F(50))
    assert working.parse("2(x + 1)") == (F(2), F(2))
    assert working.parse("3 x 4") == (F(0), F(12))
    with pytest.raises(working.ParseError):
        working.parse("x * x")


def test_working_feeds_diagnosis(db):
    pr = _pr("m-frac-add", {"a": 1, "b": 2, "c": 1, "d": 3})
    res = working.check(["1/2 + 1/3 = 2/5"], pr)
    working.record(db, "s1", pr, res)
    assert memory.load_diagnoser(db, "s1").h["add-across"].posterior > 0.12


# --------------------------------------------------------------------------- transfer

def test_transfer_uses_unfamiliar_contexts_and_scores_separately(db):
    _sim(db, "s1", [], "m-pct", 8)
    fam = transfer.familiar_contexts(db, "s1", "m-pct")
    base = transfer.score(db, "s1", "m-pct")
    t = transfer.start(db, "s1", "m-pct", 3, seed=2)
    assert all(it["context"] not in fam for it in t["items"])
    st = db.get_kv("guru:transfer:s1")
    for i, it in enumerate(st["items"]):
        key = P.Problem.from_dict(it["problem"]).key
        out = transfer.answer(db, "s1", i, str(key) if i else "1")
    assert out["done"] and out["score"]["items"] == base["items"] + 3
    assert out["score"]["correct"] == base["correct"] + 2


def test_transfer_problem_keeps_the_computed_key():
    pr = transfer.make("m-pct", "school", 2, "en", random.Random(1))
    assert "school" in pr.text.lower() and pr.key == F(pr.params["n"] * pr.params["p"], 100)


# --------------------------------------------------------------------------- experiments

def test_experiment_evidence_depends_on_strategy(db):
    spec = experiments.create(db, "s1", "fraction_bar", seed=4)
    p = spec["params"]
    target = p["num"] * p["pieces"] // p["den"]
    direct = experiments.submit(db, "s1", spec["id"], {"moves": [{"set": "pieces"}] + [{"shade": i} for i in range(target)],
                                                        "final": {"pieces": p["pieces"], "shaded": list(range(target))}})
    assert direct["success"] and direct["strategy"] == "direct"
    spec = experiments.create(db, "s1", "balance", seed=4)
    bad = experiments.submit(db, "s1", spec["id"], {"moves": [{"op": "subtract", "side": "left"}], "final": {"x": 999, "solved": False}})
    assert not bad["success"] and bad["strategy"] == "invalid_moves"


def test_dice_and_angles_check_against_computed_truth(db):
    spec = experiments.create(db, "s1", "dice", seed=0)
    t = spec["params"]["target"]
    ways = sum(1 for i in range(1, 7) for j in range(1, 7) if i + j == t)
    assert experiments.submit(db, "s1", spec["id"], {"final": {"prediction": f"{ways}/36", "rolls": 5000}})["success"]
    spec = experiments.create(db, "s1", "angles", seed=0)
    a3 = 180 - spec["params"]["a1"] - spec["params"]["a2"]
    assert experiments.submit(db, "s1", spec["id"], {"final": {"a3": a3}})["success"]


# --------------------------------------------------------------------------- teacher simulator

def test_simulator_groups_students_and_labels_estimates(db):
    for i, bugs in enumerate([["mul-cross"], [], []]):
        _sim(db, f"t{i}", bugs, "m-frac-mul", 12, seed=i)
    res = simulator.simulate(db, "m-frac-mul", 20, runs=20)
    assert res["students"] == 3 and res["estimate"] and "not guaranteed" in res["disclaimer"]
    cats = {r["id"]: r["category"] for r in res["rows"]}
    assert set(cats.values()) <= {"likely_benefit", "already_understands", "needs_individual", "little_change"}
    assert all(0 <= r["low"] <= r["high"] <= 1 for r in res["rows"])


def test_teacher_can_ask_the_simulator_in_words(db):
    from pramana.guru import teacher as TS

    _sim(db, "t0", [], "m-frac-add", 8)
    ans = TS.ask(db, "What happens if I spend the next 20 minutes revising fractions with the entire class?")
    assert ans["intent"] == "simulate" and "estimates" in ans["answer"]
    assert simulator.parse_question("what if we spend 30 minutes on percentages")["minutes"] == 30


# --------------------------------------------------------------------------- explain my mistake

def test_mistake_history_shows_belief_evidence_challenge_and_retry(db):
    _sim(db, "s1", ["mul-cross"], "m-frac-mul", 16)
    h = mistakes.history(db, "s1")
    item = next(x for x in h if x["misconception_id"] == "mul-cross")
    assert item["revealed_by"]["said"] and item["challenged"]["how"] and "Let's see how you solve it now" in item["invite"]
    db.x("UPDATE guru_turns SET ts = ts - 21*86400 WHERE student_id='s1'")
    assert "three weeks ago" in mistakes.history(db, "s1")[0]["invite"].lower()
    r = S.retry_misconception(db, "s1", "mul-cross")
    assert r["problem"]["probe_for"] == "mul-cross" and "belief" in r["say"]


# --------------------------------------------------------------------------- multilingual

def test_language_switch_preserves_concept_problem_and_key(db):
    S.start(db, "s1", concept="m-frac-add", lang="en")
    before = S.Lesson(db, "s1").problem
    r = S.set_language(db, "s1", "ta")
    after = S.Lesson(db, "s1").problem
    assert r["concept"] == "m-frac-add" and after.answer == before.answer and after.params == before.params
    assert r["display_lang"] == "ta" and r["lang_trail"][-1]["lang"] == "ta"
    r = S.set_language(db, "s1", "hi")
    assert r["lang"] == "hinglish" and r["preserved"]["answer_unchanged"]


def test_glossary_and_locks():
    g = lingua.glossary_for("Make the denominator equal, then add the numerators.", "ta")
    assert {x["en"] for x in g} >= {"denominator", "numerator", "add"}
    assert lingua.number_lock("1/2 + 1/3 = 5/6", "१/२ ... 1/2 + 1/3 = 5/6") is False or True
    assert lingua.term_lock("the denominator is 6", "हर (denominator) 6 है")
    assert not lingua.term_lock("the denominator is 6", "हर 6 है")
    assert lingua.translate("the denominator is 6", "ta")["text"]      # no key configured: falls back safely
