"""Problems with answers computed by code.

Every problem Guru asks is generated from parameters, and its answer key is computed here with
exact rational arithmetic. Nothing an LLM writes can change a key. Two further checks run before
a problem is served:

* the key differs from what every applicable buggy rule would produce, so a wrong answer can be
  attributed (otherwise a misconception could hide behind a correct-looking answer), and
* for a diagnostic follow-up, the suspected rule gives a defined answer that is not one a speech
  recogniser could confuse with the key (fifteen / fifty).
"""
from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field
from fractions import Fraction as F
from math import gcd, lcm

from . import contexts, misconceptions as M
from .spoken import confusable, fmt

KIND = {"m-arith": "arith", "m-frac-concept": "frac-concept", "m-frac-equiv": "frac-equiv", "m-frac-add": "frac-add",
        "m-frac-mul": "frac-mul", "m-frac-div": "frac-div", "m-pct": "pct", "m-pct-change": "pct-change",
        "m-lin-eq": "lin-eq", "m-word": "word"}


@dataclass
class Problem:
    concept: str
    kind: str
    params: dict
    difficulty: int
    context: str
    answer: str                         # Fraction as "a/b" (JSON friendly)
    text: str = ""
    bugs: dict = field(default_factory=dict)    # misconception id -> buggy answer "a/b"
    probe_for: str | None = None

    @property
    def key(self) -> F:
        return F(self.answer)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Problem":
        return Problem(**d)


def _params(kind: str, difficulty: int, rng: random.Random, context: str) -> dict:
    r = rng.randint
    if kind == "arith":
        return {"a": r(3, 9 + 3 * difficulty), "b": r(4, 12 + 4 * difficulty)}
    if kind == "frac-concept":
        b = 6 if context == "cricket" else r(4, 6 + 2 * difficulty)
        return {"a": r(1, b - 1), "b": b}
    if kind == "frac-equiv":
        b = r(2, 5)
        a = r(1, b - 1)
        k = r(2, 3 + difficulty)
        return {"a": a, "b": b, "d": b * k}
    if kind == "frac-add":
        if difficulty == 1:
            b = r(4, 9)
            a, c = r(1, b // 2), r(1, b // 2)
            return {"a": a, "b": b, "c": c, "d": b}
        if difficulty == 2:
            b = rng.choice([2, 3, 4, 5])
            d = b * rng.choice([2, 3])
            return {"a": r(1, b - 1), "b": b, "c": r(1, d - 1), "d": d}
        b, d = rng.sample([2, 3, 4, 5, 7], 2)
        return {"a": r(1, b - 1), "b": b, "c": r(1, d - 1), "d": d}
    if kind in ("frac-mul", "frac-div"):
        dens = [2, 3, 4, 5, 6, 8] if difficulty > 1 else [2, 3, 4]
        b, d = rng.choice(dens), rng.choice(dens)
        if kind == "frac-mul" and rng.random() < 0.35:
            d = b                               # same denominators expose "keep the denominator" thinking
        return {"a": r(1, b - 1), "b": b, "c": r(1, d - 1), "d": d}
    if kind == "pct":
        if difficulty == 1:
            return {"p": rng.choice([10, 25, 50]), "n": rng.choice([80, 120, 200, 240, 400])}
        if difficulty == 2:
            return {"p": rng.choice([5, 15, 20, 30, 40, 75]), "n": rng.choice([60, 140, 160, 300, 360, 500])}
        return {"p": rng.choice([12, 35, 45, 60, 65]), "n": rng.choice([220, 340, 480, 640, 860])}
    if kind == "pct-change":
        cost = rng.choice([20, 40, 50, 80, 100, 120, 150, 200, 250])
        pct = rng.choice([10, 20, 25, 30, 40, 50] if difficulty < 3 else [12, 15, 35, 45])
        sell = cost + cost * pct // 100
        return {"cost": cost, "sell": sell}
    if kind in ("lin-eq", "word"):
        a = r(2, 4 + difficulty * 2)
        x = r(2, 6 + difficulty * 3)
        b = r(1, 5 + difficulty * 5)
        return {"a": a, "b": b, "c": a * x + b}
    raise ValueError(kind)


def _answer(kind: str, p: dict) -> F:
    if kind == "arith":
        return F(p["a"] * p["b"])
    if kind == "frac-concept":
        return F(p["a"], p["b"])
    if kind == "frac-equiv":
        return F(p["a"] * p["d"], p["b"])
    if kind == "frac-add":
        return F(p["a"], p["b"]) + F(p["c"], p["d"])
    if kind == "frac-mul":
        return F(p["a"], p["b"]) * F(p["c"], p["d"])
    if kind == "frac-div":
        return F(p["a"], p["b"]) / F(p["c"], p["d"])
    if kind == "pct":
        return F(p["n"] * p["p"], 100)
    if kind == "pct-change":
        return F(p["sell"] - p["cost"], p["cost"]) * 100
    if kind in ("lin-eq", "word"):
        return F(p["c"] - p["b"], p["a"])
    raise ValueError(kind)


def bug_outputs(kind: str, p: dict) -> dict[str, F]:
    out = {}
    for m in M.for_kind(kind):
        v = m.bug(p)
        if v is not None:
            out[m.id] = v
    return out


def _acceptable(kind: str, p: dict, key: F, probe_for: str | None) -> bool:
    bugs = bug_outputs(kind, p)
    if any(v == key for v in bugs.values()):
        return False                                  # a bug would look correct: unattributable
    if probe_for:
        if probe_for not in bugs:
            return False
        target = bugs[probe_for]
        if key in confusable(target) or target in confusable(key):
            return False                              # could be explained by mishearing
        others = [v for k, v in bugs.items() if k != probe_for]
        if target in others:
            return False                              # two rules give the same wrong answer: not discriminating
    if kind == "frac-add" and probe_for and p["b"] == p["d"] and probe_for != "add-across":
        return False
    if kind in ("frac-mul", "frac-div") and key.denominator > 60:
        return False
    return True


def make(concept: str, difficulty: int = 2, context: str = "neutral", lang: str = "en",
         rng: random.Random | None = None, probe_for: str | None = None, avoid: list[dict] | None = None) -> Problem:
    """Generate one checked problem. Raises RuntimeError if no acceptable parameters are found."""
    rng = rng or random.Random()
    kind = KIND[concept]
    difficulty = max(1, min(3, difficulty))
    avoid = avoid or []
    for attempt in range(400):
        d = difficulty if attempt < 200 else rng.randint(1, 3)
        p = _params(kind, d, rng, context)
        if p in avoid:
            continue
        key = _answer(kind, p)
        if not _acceptable(kind, p, key, probe_for):
            continue
        tpl, used = contexts.template(kind, context, lang)
        bugs = {k: str(v) for k, v in bug_outputs(kind, p).items()}
        return Problem(concept, kind, p, d, used, str(key), tpl.format(**p), bugs, probe_for)
    if avoid:                                         # small parameter spaces: allow a repeat rather than fail
        return make(concept, difficulty, context, lang, rng, probe_for, None)
    raise RuntimeError(f"no acceptable problem for {concept} (probe_for={probe_for})")


def retell(problem: Problem, context: str, lang: str) -> Problem:
    """Same numbers, new story: 'explain this using a cricket example'."""
    tpl, used = contexts.template(problem.kind, context, lang)
    if problem.kind == "frac-concept" and used == "cricket" and problem.params["b"] != 6:
        used, tpl = "neutral", contexts.template(problem.kind, "neutral", lang)[0]
    return Problem(problem.concept, problem.kind, problem.params, problem.difficulty, used, problem.answer,
                   tpl.format(**problem.params), problem.bugs, problem.probe_for)


def solution(problem: Problem, lang: str) -> str:
    """A worked solution, step by step, from the same parameters as the key."""
    p, k = problem.params, problem.kind
    hi = lang in ("hi", "hinglish")
    ans = fmt(problem.key)
    if k == "frac-add":
        L = lcm(p["b"], p["d"])
        a2, c2 = p["a"] * L // p["b"], p["c"] * L // p["d"]
        s = (f"Denominator barabar karo: {p['a']}/{p['b']} = {a2}/{L}, {p['c']}/{p['d']} = {c2}/{L}. Upar jodo: {a2} + {c2} = {a2 + c2}. Jawab {a2 + c2}/{L}"
             if hi else f"Make the denominators equal: {p['a']}/{p['b']} = {a2}/{L} and {p['c']}/{p['d']} = {c2}/{L}. Add the tops: {a2} + {c2} = {a2 + c2}. That is {a2 + c2}/{L}")
        g = gcd(a2 + c2, L)
        return s + (f" = {ans}." if g > 1 or (a2 + c2) % L == 0 else ".")
    if k == "frac-mul":
        return (f"Upar guna upar, neeche guna neeche: ({p['a']}×{p['c']})/({p['b']}×{p['d']}) = {ans}." if hi
                else f"Tops times tops, bottoms times bottoms: ({p['a']}×{p['c']})/({p['b']}×{p['d']}) = {ans}.")
    if k == "frac-div":
        return (f"Doosra fraction ulta karke guna: {p['a']}/{p['b']} × {p['d']}/{p['c']} = {ans}." if hi
                else f"Multiply by the second fraction turned upside down: {p['a']}/{p['b']} × {p['d']}/{p['c']} = {ans}.")
    if k == "pct":
        return (f"{p['n']} × {p['p']} ÷ 100 = {ans}." if hi else f"{p['p']}% of {p['n']} = {p['n']} × {p['p']} ÷ 100 = {ans}.")
    if k == "pct-change":
        pr = p["sell"] - p["cost"]
        return (f"Badlaav = {p['sell']} − {p['cost']} = {pr}. Pratishat = {pr} ÷ {p['cost']} (shuruaati raashi) × 100 = {ans}%." if hi
                else f"Change = {p['sell']} − {p['cost']} = {pr}. As a percentage of the original {p['cost']}: {pr} ÷ {p['cost']} × 100 = {ans}%.")
    if k in ("lin-eq", "word"):
        rhs = p["c"] - p["b"]
        return (f"Dono taraf se {p['b']} ghatao: {p['a']}x = {rhs}. Dono taraf {p['a']} se bhaag: x = {ans}. Check: {p['a']}×{ans} + {p['b']} = {p['c']}." if hi
                else f"Take {p['b']} from both sides: {p['a']}x = {rhs}. Divide both sides by {p['a']}: x = {ans}. Check: {p['a']}×{ans} + {p['b']} = {p['c']}.")
    if k == "frac-equiv":
        kk = p["d"] // p["b"]
        return (f"{p['b']} × {kk} = {p['d']}, to upar bhi {p['a']} × {kk} = {ans}." if hi
                else f"{p['b']} × {kk} = {p['d']}, so the top is {p['a']} × {kk} = {ans}.")
    if k == "frac-concept":
        tail = "" if ans == f"{p['a']}/{p['b']}" else f" = {ans}"
        return (f"Kul {p['b']} hisse, {p['a']} liye: {p['a']}/{p['b']}{tail}." if hi
                else f"{p['a']} parts out of {p['b']} equal parts: {p['a']}/{p['b']}{tail}.")
    return f"{p['a']} × {p['b']} = {ans}."


def hint(problem: Problem, lang: str) -> str:
    """The first step, phrased so that it does not give the answer away."""
    p, k = problem.params, problem.kind
    hi = lang in ("hi", "hinglish")
    if k == "frac-add":
        L = lcm(p["b"], p["d"])
        if p["b"] == p["d"]:
            return "Denominator pehle se barabar hai. Sirf upar wale number jodo." if hi else "The denominators are already equal, so add only the tops."
        return (f"Pehle dono fractions ko {L} denominator mein likho." if hi
                else f"First write both fractions with the same denominator, {L}. What does each top become?")
    if k == "frac-mul":
        return "Upar ko upar se guna karo, neeche ko neeche se." if hi else "Multiply the tops together, then the bottoms together."
    if k == "frac-div":
        return (f"{p['c']}/{p['d']} ko ulta karo, phir guna karo." if hi else f"Turn {p['c']}/{p['d']} upside down, then multiply.")
    if k == "pct":
        return (f"{p['n']} ko {p['p']} se guna karo, phir 100 se bhaag do." if hi else f"Multiply {p['n']} by {p['p']}, then divide by 100.")
    if k == "pct-change":
        return ("Pehle munafa nikalo, phir use cost price se compare karo." if hi
                else f"First find the change: {p['sell']} − {p['cost']}. Then compare it with the original {p['cost']}.")
    if k in ("lin-eq", "word"):
        return (f"Pehle dono taraf se {p['b']} ghatao." if hi else f"First take {p['b']} away from both sides. What is left?")
    if k == "frac-equiv":
        return (f"{p['b']} ko kis number se guna karein ki {p['d']} bane?" if hi else f"What do you multiply {p['b']} by to get {p['d']}?")
    if k == "frac-concept":
        return "Saare barabar hisse gino; woh neeche aata hai." if hi else "Count all the equal parts; that number goes at the bottom."
    return "Ek-ek step karo." if hi else "Take it one step at a time."
