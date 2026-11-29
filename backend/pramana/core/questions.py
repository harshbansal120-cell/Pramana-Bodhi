"""Question intelligence: questions that measure understanding at every level, with full metadata.

For each concept the ladder has six Bloom levels:
    1 remember    "What does per cent mean?"
    2 understand  "Explain why 25% equals one-fourth."
    3 apply       a computed problem ("What is 25% of ₹400?")
    4 analyze     "Ravi wrote 1/2 + 1/3 = 2/5. What went wrong?"  (a real misconception's output)
    5 evaluate    "A says 50, B says 8. Who is right, and why?"
    6 create      "Make your own shopping problem with a percentage, then solve it."

Every item carries: subject, chapter, concept, prerequisites, difficulty, cognitive level, expected answer, common
wrong answers (each with the misconception it signals), misconceptions tested, solution steps and an evaluation rubric.
Difficulty is calibrated from how students actually did, and every item passes the QA engine before use.
"""
from __future__ import annotations

import random
import re
from fractions import Fraction as F

from ..db import DB
from ..guru import curriculum, misconceptions as M, problems as P
from ..guru.spoken import fmt, read
from . import qa
from .teachback import IDEAS

LEVELS = {1: "remember", 2: "understand", 3: "apply", 4: "analyze", 5: "evaluate", 6: "create"}
TERM = {"m-frac-concept": "the denominator of a fraction", "m-frac-equiv": "equivalent fractions", "m-frac-add": "a common denominator",
        "m-frac-mul": "the word 'of' in '1/2 of 6'", "m-frac-div": "the reciprocal of a fraction", "m-pct": "per cent",
        "m-pct-change": "profit percent", "m-lin-eq": "solving an equation", "m-word": "the unknown in a word problem", "m-arith": "multiplication"}
WHY = {"m-frac-concept": "a fraction's pieces must be equal", "m-frac-equiv": "1/2 and 2/4 are the same amount",
       "m-frac-add": "we cannot add 1/2 and 1/3 by adding tops and bottoms", "m-frac-mul": "1/2 × 1/3 is smaller than both",
       "m-frac-div": "dividing by 1/2 doubles a number", "m-pct": "25% equals one-fourth", "m-pct-change": "profit percent is worked out on the cost price",
       "m-lin-eq": "a term changes its sign when it moves across", "m-word": "we name the unknown first", "m-arith": "3 × 4 equals 4 × 3"}
CREATE_CTX = {"m-pct": "shopping discount", "m-pct-change": "a shopkeeper's profit", "m-frac-add": "sharing rotis", "m-frac-mul": "a field of crops",
              "m-frac-div": "filling glasses of milk", "m-lin-eq": "buying notebooks", "m-word": "cricket runs", "m-frac-equiv": "cutting a pizza",
              "m-frac-concept": "a chocolate bar", "m-arith": "buying mangoes"}


def _meta(concept: str, level: int, difficulty: int, **kw) -> dict:
    info = curriculum.BY_ID[concept]
    g = curriculum.graph()
    return {"subject": "Mathematics", "chapter": info.get("ncert"), "concept": concept, "concept_name": info["name"],
            "prerequisites": [curriculum.BY_ID[p]["name"] for p in g.prereqs[concept]], "difficulty": difficulty,
            "bloom_level": level, "cognitive_skill": LEVELS[level], **kw}


def ladder(concept: str, lang: str = "en", seed: int | None = None) -> list[dict]:
    if concept not in curriculum.BY_ID:
        raise KeyError(concept)
    rng = random.Random(seed)
    ideas = IDEAS.get(concept, [("the main idea", [])])
    pr = P.make(concept, 2, "neutral", lang, rng)
    bugs = {mid: v for mid, v in pr.bugs.items() if v != pr.answer and mid in M.BY_ID}
    wrong = [{"answer": fmt(F(v)), "misconception": M.BY_ID[mid].name} for mid, v in bugs.items()]
    items = [
        _meta(concept, 1, 1, question=f"What does {TERM[concept]} mean?", expected=ideas[0][0], answer_type="explain",
              rubric={"ideas": [ideas[0][0]]}, common_wrong_answers=[], misconceptions_tested=[], solution_steps=[curriculum.BY_ID[concept]["summary"]]),
        _meta(concept, 2, 2, question=f"Explain why {WHY[concept]}.", expected="; ".join(i for i, _ in ideas), answer_type="explain",
              rubric={"ideas": [i for i, _ in ideas]}, common_wrong_answers=[], misconceptions_tested=[], solution_steps=[curriculum.BY_ID[concept]["summary"]]),
        _meta(concept, 3, pr.difficulty, question=pr.text, expected=fmt(pr.key), answer_type="number", problem=pr.to_dict(),
              rubric={"key": pr.answer}, common_wrong_answers=wrong, misconceptions_tested=[w["misconception"] for w in wrong],
              solution_steps=[P.solution(pr, lang)]),
    ]
    if bugs:
        mid, v = next(iter(bugs.items()))
        m = M.BY_ID[mid]
        items.append(_meta(concept, 4, 3, question=f"Ravi solved this: “{pr.text}” and got {fmt(F(v))}. What went wrong, and what is the right answer?",
                           expected=f"{fmt(pr.key)}; the mistake: {m.name.lower()}", answer_type="analyze", problem=pr.to_dict(),
                           rubric={"key": pr.answer, "mistake_words": [w for w in re.findall(r"[a-z]+", m.name.lower()) if len(w) > 3]},
                           common_wrong_answers=[], misconceptions_tested=[m.name], solution_steps=[M.remedy(m, pr.params, lang)]))
        first_right = rng.random() < 0.5
        a, b = (fmt(pr.key), fmt(F(v))) if first_right else (fmt(F(v)), fmt(pr.key))
        items.append(_meta(concept, 5, 3, question=f"For “{pr.text}”, Asha says {a} and Kabir says {b}. Who is right, and why?",
                           expected=("Asha" if first_right else "Kabir") + f" ({fmt(pr.key)})", answer_type="choose", problem=pr.to_dict(),
                           rubric={"right": "asha" if first_right else "kabir", "key": pr.answer}, common_wrong_answers=[],
                           misconceptions_tested=[m.name], solution_steps=[P.solution(pr, lang)]))
    items.append(_meta(concept, 6, 3, question=f"Make up your own problem about {CREATE_CTX[concept]} that uses {curriculum.BY_ID[concept]['name'].lower()}, then solve it.",
                       expected="a clear question with numbers, and its solution", answer_type="create",
                       rubric={"needs": ["numbers", "question"]}, common_wrong_answers=[], misconceptions_tested=[], solution_steps=[]))
    for it in items:
        checks = qa.text(it["question"], curriculum.BY_ID[concept]["grade"] + 1)
        if it.get("problem"):
            checks += qa.problem(P.Problem.from_dict(it["problem"]))
        it["qa"] = qa.report(checks)
    return items


def grade(item: dict, response: str) -> dict:
    """Score a response to a ladder item (0..1) with a short reason."""
    low = f" {(response or '').lower()} "
    t = item["answer_type"]
    if t == "number":
        r = read(response)
        ok = r.answer is not None and r.answer == F(item["rubric"]["key"])
        return {"score": 1.0 if ok else 0.0, "reason": "correct" if ok else f"the answer is {item['expected']}"}
    if t == "explain":
        ideas = {i: w for i, w in IDEAS.get(item["concept"], [])}
        hit = [i for i in item["rubric"]["ideas"] if any(re.search(rf"(?<!\w){re.escape(x)}(?!\w)", low) for x in ideas.get(i, []))]
        sc = len(hit) / max(1, len(item["rubric"]["ideas"]))
        return {"score": round(sc, 2), "reason": f"covered {len(hit)} of {len(item['rubric']['ideas'])} key ideas"}
    if t == "analyze":
        r = read(response)
        right = r.answer is not None and r.answer == F(item["rubric"]["key"])
        named = any(w in low for w in item["rubric"]["mistake_words"])
        return {"score": 0.5 * right + 0.5 * named, "reason": ("right answer" if right else "answer missing or wrong") + (", mistake named" if named else ", mistake not named")}
    if t == "choose":
        ok = item["rubric"]["right"] in low
        why = any(k in low for k in ("because", "kyunki", "since", "so ")) or read(response).answer is not None
        return {"score": 0.7 * ok + 0.3 * (ok and why), "reason": "picked the right student" + (" and gave a reason" if why else "") if ok else "picked the wrong student"}
    nums = len(re.findall(r"\d+", response or ""))
    q = "?" in (response or "") or any(w in low for w in ("how many", "how much", "kitna", "kitne", "what is", "find"))
    return {"score": 0.5 * (nums >= 2) + 0.5 * q, "reason": "has numbers and a question" if nums >= 2 and q else "needs numbers and a clear question"}


def calibration(db: DB, concept: str | None = None) -> list[dict]:
    """How students actually did at each difficulty: flags items that are too easy or too hard to measure anything."""
    sql = "SELECT concept_id, difficulty, COUNT(*) AS n, AVG(correct) AS p FROM guru_attempts"
    args = ()
    if concept:
        sql += " WHERE concept_id=?"
        args = (concept,)
    out = []
    for r in db.q(sql + " GROUP BY concept_id, difficulty ORDER BY concept_id, difficulty", args):
        p = r["p"] or 0
        out.append({"concept_id": r["concept_id"], "name": curriculum.BY_ID.get(r["concept_id"], {}).get("name", r["concept_id"]),
                    "difficulty": r["difficulty"], "answers": r["n"], "p_correct": round(p, 3),
                    "flag": "too easy" if p > 0.92 and r["n"] >= 10 else "too hard" if p < 0.25 and r["n"] >= 10 else "ok"})
    return out
