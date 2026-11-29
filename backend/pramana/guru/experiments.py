"""AI-generated visual experiments: small interactive labs Guru builds when words are not enough.

    fraction_bar     recut a strip and shade it to show a target fraction (equivalence, adding)
    percent_grid     shade p% of a 100-square, then say what that part of the whole is worth
    balance          an equation as a balance scale: undo operations on BOTH pans to find x
    dice             predict a probability, then roll thousands of dice and compare
    angles           change a triangle's angles and discover what stays the same

Guru generates the task from checked parameters and keeps the expected result on the server.
The frontend sends back the student's interaction log (final state plus every move); that log is
evidence: a direct, efficient solution counts more than one reached by trial and error, and an
invalid move (taking 3 off only one pan of the balance) is recorded as such.
"""
from __future__ import annotations

import json
import random
import time
import uuid
from fractions import Fraction as F

from ..db import DB
from ..service import load_model, save_updates, today
from . import curriculum, memory

TYPES = {
    "fraction_bar": {"label": "Fraction bar", "concepts": ["m-frac-concept", "m-frac-equiv", "m-frac-add"]},
    "percent_grid": {"label": "Percent grid", "concepts": ["m-pct", "m-pct-change"]},
    "balance": {"label": "Equation balance", "concepts": ["m-lin-eq", "m-word"]},
    "dice": {"label": "Dice probability lab", "concepts": []},
    "angles": {"label": "Triangle angles", "concepts": []},
}
FOR_CONCEPT = {c: t for t, v in TYPES.items() for c in v["concepts"]}
FOR_CONCEPT.update({"m-frac-mul": "fraction_bar", "m-frac-div": "fraction_bar", "m-arith": "dice"})


def _key(student_id: str, exp_id: str) -> str:
    return f"guru:experiment:{student_id}:{exp_id}"


def create(db: DB, student_id: str, exp_type: str | None = None, concept: str | None = None, lang: str = "en",
           seed: int | None = None) -> dict:
    exp_type = exp_type or FOR_CONCEPT.get(concept or "", "fraction_bar")
    if exp_type not in TYPES:
        raise KeyError(exp_type)
    rng = random.Random(seed)
    hi = lang in ("hi", "hinglish")
    if exp_type == "fraction_bar":
        b = rng.choice([2, 3, 4, 5])
        a = rng.randint(1, b - 1)
        d = b * rng.choice([2, 3])
        params, expected = {"num": a, "den": b, "pieces": d, "max_pieces": 24}, {"shaded": a * d // b, "pieces": d}
        task = (f"Patti ko {d} barabar tukdon mein kaato aur utna rango jitna {a}/{b} hai." if hi else
                f"Cut the bar into {d} equal pieces, then shade exactly as much as {a}/{b}.")
    elif exp_type == "percent_grid":
        p = rng.choice([10, 20, 25, 40, 50, 75])
        n = rng.choice([80, 120, 200, 240, 400])
        params, expected = {"percent": p, "whole": n}, {"shaded": p, "value": str(F(n * p, 100))}
        task = (f"Grid ke {p}% khaane rango. Poora grid ₹{n} ka hai: rangeen hissa kitne ka hai?" if hi else
                f"Shade {p}% of the grid. The whole grid is worth ₹{n}: how much is the shaded part worth?")
    elif exp_type == "balance":
        a, x = rng.randint(2, 6), rng.randint(2, 9)
        b = rng.randint(1, 12)
        params, expected = {"a": a, "b": b, "c": a * x + b}, {"x": x}
        task = (f"Taraazu: {a}x + {b} = {a * x + b}. Dono palde par ek jaisa karke x akela karo." if hi else
                f"The balance shows {a}x + {b} = {a * x + b}. Do the same to both pans until x is alone.")
    elif exp_type == "dice":
        target = rng.choice([7, 6, 8, 2, 12])
        ways = sum(1 for i in range(1, 7) for j in range(1, 7) if i + j == target)
        params, expected = {"target": target, "dice": 2}, {"probability": str(F(ways, 36))}
        task = (f"Do pase phenko. Total {target} aane ki sambhavna kya hai? Pehle andaaza lagao, phir hazaaron baar phenko." if hi else
                f"Roll two dice. What is the chance the total is {target}? Predict first, then roll thousands of times.")
    else:
        a1, a2 = rng.choice([30, 40, 50, 60]), rng.choice([45, 55, 70, 80])
        params, expected = {"a1": a1, "a2": a2}, {"a3": 180 - a1 - a2}
        task = (f"Triangle ke do kon {a1}° aur {a2}° hain. Teesra kon kitna? Kon badal kar dekho kya hamesha same rehta hai." if hi else
                f"A triangle has angles of {a1}° and {a2}°. What is the third angle? Change the angles and see what always stays the same.")
    exp_id = uuid.uuid4().hex[:10]
    spec = {"id": exp_id, "type": exp_type, "label": TYPES[exp_type]["label"], "concept": concept or (TYPES[exp_type]["concepts"] or [None])[0],
            "task": task, "params": params, "lang": lang}
    db.set_kv(_key(student_id, exp_id), {**spec, "expected": expected, "created": time.time()})
    return spec


def _evaluate(spec: dict, inter: dict) -> dict:
    t, exp, p = spec["type"], spec["expected"], spec["params"]
    moves = inter.get("moves") or []
    final = inter.get("final") or {}
    n = len(moves)
    if t == "fraction_bar":
        pieces, shaded = int(final.get("pieces", 0)), len(set(final.get("shaded", [])))
        ok = pieces > 0 and F(shaded, pieces) == F(p["num"], p["den"])
        exact = ok and pieces == exp["pieces"]
        optimal = 1 + exp["shaded"]
        feedback = (f"Yes: {shaded}/{pieces} is the same amount as {p['num']}/{p['den']}." if ok else
                    f"{shaded}/{pieces} is not the same as {p['num']}/{p['den']}: each 1/{p['den']} needs {exp['pieces'] // p['den']} of the small pieces.")
        if ok and not exact:
            feedback += f" (The task asked for {exp['pieces']} pieces, but you found another equivalent fraction, which also works.)"
    elif t == "percent_grid":
        shaded = len(set(final.get("shaded", [])))
        try:
            value = F(str(final.get("value", "")).replace("₹", "").strip() or "-1")
        except (ValueError, ZeroDivisionError):
            value = F(-1)
        ok_grid, ok_val = shaded == exp["shaded"], value == F(exp["value"])
        ok, optimal = ok_grid and ok_val, exp["shaded"] + 1
        grid_note = "right" if ok_grid else "should be " + str(p["percent"])
        val_note = ("₹" + exp["value"] + " is right") if ok_val else ("should be ₹" + exp["value"])
        feedback = ("Both right: " if ok else "") + f"{shaded} squares shaded ({grid_note}); value {val_note}."
    elif t == "balance":
        ops = [m for m in moves if m.get("op")]
        lopsided = [m for m in ops if m.get("side") not in (None, "both")]
        ok = F(str(final.get("x", "-9999"))) == F(exp["x"]) and final.get("solved", True)
        optimal = 2
        feedback = (f"x = {exp['x']}: the pans balance." if ok else f"Not balanced yet: x is {exp['x']}.")
        if lopsided:
            feedback += f" {len(lopsided)} move(s) changed only one pan, which unbalances the scale."
    elif t == "dice":
        try:
            pred = F(str(final.get("prediction", "-1")))
        except (ValueError, ZeroDivisionError):
            pred = F(-1)
        truth = F(exp["probability"])
        ok = abs(pred - truth) <= F(1, 72)
        rolls = int(final.get("rolls", 0))
        optimal = 1
        feedback = (f"The true chance is {truth} (about {float(truth):.3f}). Your prediction {pred} "
                    + ("matches." if ok else "is off; count how many of the 36 pairs give that total.")
                    + (f" After {rolls} rolls the experiment agrees with the count." if rolls >= 1000 else " Roll at least 1000 times to see it settle."))
    else:
        ok = int(final.get("a3", -1)) == exp["a3"]
        optimal = 1
        feedback = f"The third angle is {exp['a3']}°: the three angles of a triangle always add up to 180°." if ok else \
            f"Not quite: {p['a1']} + {p['a2']} + third = 180, so the third angle is {exp['a3']}°."
    strategy = "direct" if n <= optimal + 1 else ("systematic" if n <= optimal * 3 + 2 else "trial_and_error")
    if t == "balance" and any(m.get("side") not in (None, "both") for m in moves if m.get("op")):
        strategy = "invalid_moves"
    return {"success": bool(ok), "strategy": strategy, "moves": n, "feedback": feedback}


def submit(db: DB, student_id: str, exp_id: str, interaction: dict) -> dict:
    spec = db.get_kv(_key(student_id, exp_id))
    if not spec:
        raise KeyError(exp_id)
    memory.ensure(db)
    res = _evaluate(spec, interaction)
    concept = spec.get("concept")
    updates = []
    if concept in curriculum.BY_ID:
        # an interaction is softer evidence than an answered question; trial and error counts less than a direct solution
        w = {"direct": 0.45, "systematic": 0.35, "trial_and_error": 0.2, "invalid_moves": 0.3}[res["strategy"]]
        model = load_model(db, student_id, curriculum.graph())
        ups = model.observe(concept, float(res["success"]), "short", 1, today(), weight=w)
        updates = save_updates(db, student_id, model, ups, "guru_experiment", float(res["success"]), spec["type"])
    db.x("INSERT INTO guru_experiments(student_id, ts, exp_type, concept_id, success, strategy, moves, data) VALUES(?,?,?,?,?,?,?,?)",
         (student_id, time.time(), spec["type"], concept, int(res["success"]), res["strategy"], res["moves"],
          json.dumps({"final": interaction.get("final"), "task": spec["task"]}, ensure_ascii=False)))
    return {**res, "concept": concept, "mastery_updates": [u for u in updates if u["direct"]],
            "evidence_note": "Guru used how you solved it, not only whether you did: direct solutions count more than trial and error."}


def history(db: DB, student_id: str) -> list[dict]:
    memory.ensure(db)
    return db.q("SELECT id, ts, exp_type, concept_id, success, strategy, moves FROM guru_experiments WHERE student_id=? ORDER BY id DESC LIMIT 20",
                (student_id,))
