"""Knowledge transfer test: can the student use a concept somewhere they have never seen it?

Answering another question of the same type in the same story says little about understanding.
The transfer test re-tells a checked problem (same generator, same computed key) in a setting the
student has NOT practised the concept in: learn percentages through discounts, then meet them in
cricket statistics and farm yields.

Transfer score (per concept) = share of correct answers in *unfamiliar* contexts, where a context
is familiar if the student met the concept there during lessons. It is reported next to mastery;
a high mastery with a low transfer score means "do not assume complete mastery yet".
"""
from __future__ import annotations

import random

from ..db import DB
from ..service import load_model, save_updates, today
from . import attempts, contexts, curriculum, problems as P
from .diagnosis import classify
from .spoken import fmt

# Settings that the lesson never uses, so they are guaranteed unfamiliar. {kind: {context: (en, hinglish)}}
TRANSFER_TEMPLATES: dict[str, dict[str, tuple[str, str]]] = {
    "frac-add": {
        "school": ("A class spends {a}/{b} of an hour on reading and {c}/{d} of an hour on games. What fraction of an hour is that?",
                   "Class {a}/{b} ghanta padhai aur {c}/{d} ghanta khel mein lagati hai. Kul kitna ghanta?"),
        "travel": ("A bus covers {a}/{b} of a route before lunch and {c}/{d} of it after lunch. What fraction of the route is covered?",
                   "Bus lunch se pehle raaste ka {a}/{b} aur baad mein {c}/{d} tay karti hai. Kul kitna raasta tay hua?"),
        "science": ("A beaker has {a}/{b} litre of water and you pour in {c}/{d} litre more. How much water is in it now?",
                    "Beaker mein {a}/{b} litre paani hai, aapne {c}/{d} litre aur daala. Ab kitna paani hai?"),
    },
    "frac-mul": {
        "school": ("{c}/{d} of a class are girls, and {a}/{b} of the girls play kabaddi. What fraction of the class are girls who play kabaddi?",
                   "Class ka {c}/{d} hissa ladkiyan hain, unka {a}/{b} kabaddi khelti hain. Class ka kitna hissa?"),
        "travel": ("A train journey is {c}/{d} of a day, and {a}/{b} of the journey is at night. What fraction of a day is spent travelling at night?",
                   "Train ka safar din ka {c}/{d} hai, aur safar ka {a}/{b} raat mein. Din ka kitna hissa raat ka safar?"),
        "science": ("A plant uses {c}/{d} of the water it gets, and {a}/{b} of that goes to the leaves. What fraction of the water reaches the leaves?",
                    "Paudha mile paani ka {c}/{d} use karta hai, uska {a}/{b} pattiyon tak jaata hai. Paani ka kitna hissa pattiyon tak?"),
    },
    "frac-div": {
        "school": ("A ribbon {a}/{b} metre long is cut into badges each {c}/{d} metre long. How many badges?",
                   "{a}/{b} metre ribbon se {c}/{d} metre ke badge kaate. Kitne badge bane?"),
        "science": ("{a}/{b} litre of solution is poured into test tubes of {c}/{d} litre each. How many test tubes are filled?",
                    "{a}/{b} litre ghol {c}/{d} litre ki test tubes mein bhara. Kitni test tubes bhari?"),
    },
    "frac-equiv": {
        "school": ("{a} of every {b} students in a class wear glasses. In a group of {d} students at the same rate, how many wear glasses?",
                   "Class mein har {b} mein se {a} chashma pehente hain. Usi dar se {d} bachchon mein kitne?"),
    },
    "frac-concept": {
        "school": ("A test has {b} questions and you got {a} right. What fraction did you get right?",
                   "Test mein {b} sawaal the aur aapne {a} sahi kiye. Kitna hissa sahi kiya?"),
    },
    "pct": {
        "school": ("A school has {n} students and {p}% of them walk to school. How many students walk?",
                   "School mein {n} bachche hain aur unme se {p}% paidal aate hain. Kitne bachche paidal aate hain?"),
        "science": ("A {n} ml bottle of juice is {p}% mango pulp. How many ml of mango pulp is in it?",
                    "{n} ml juice ki bottle mein {p}% aam ka gooda hai. Kitne ml gooda hai?"),
        "travel": ("A journey is {n} km long and {p}% of it is on a highway. How many km is on the highway?",
                   "Safar {n} km ka hai aur uska {p}% highway par hai. Highway par kitne km?"),
    },
    "pct-change": {
        "school": ("A school had {cost} students last year and {sell} this year. By what percent did the number of students increase?",
                   "School mein pichhle saal {cost} bachche the aur is saal {sell}. Kitne pratishat badhe?"),
        "science": ("A seedling was {cost} mm tall and grew to {sell} mm. By what percent did its height increase?",
                    "Paudha {cost} mm ka tha aur {sell} mm ka ho gaya. Lambai kitne pratishat badhi?"),
    },
    "lin-eq": {
        "school": ("A teacher buys {a} identical boxes of chalk and a duster for ₹{b}, paying ₹{c} in all. If one box costs ₹x, what is x?",
                   "Teacher ne {a} ek jaise chalk ke dibbe aur ₹{b} ka duster kharida, kul ₹{c}. Ek dibba ₹x ka hai, x kya hai?"),
        "travel": ("An auto charges ₹{b} to start and ₹x per km. A {a} km ride costs ₹{c}. What is x?",
                   "Auto ₹{b} shuru mein aur ₹x prati km leta hai. {a} km ka kiraya ₹{c}. x kya hai?"),
    },
    "word": {
        "school": ("Riya reads the same number of pages on each of {a} days and {b} more pages on Sunday: {c} pages in all. How many pages a day?",
                   "Riya {a} din har din barabar panne padhti hai aur Sunday ko {b} aur: kul {c}. Roz kitne panne?"),
        "travel": ("A cyclist rides the same distance on each of {a} days and {b} km more on the last day: {c} km in all. How far each day?",
                   "Cyclist {a} din barabar doori chalata hai aur aakhri din {b} km aur: kul {c} km. Roz kitni doori?"),
    },
    "arith": {
        "school": ("Each bench seats {b} students. How many students fit on {a} benches?", "Ek bench par {b} bachche. {a} bench par kitne?"),
    },
}
LABELS = {"school": "School", "travel": "Travel", "science": "Science lab"}


def familiar_contexts(db: DB, student_id: str, concept: str) -> set[str]:
    return {r["context"] for r in attempts.rows(db, student_id, concept, "lesson")} or {"neutral"}


def candidate_contexts(kind: str, familiar: set[str]) -> list[str]:
    """Unfamiliar settings for this problem type: lesson stories not yet met first, then the transfer-only ones."""
    lesson = [c for c in contexts.TEMPLATES.get(kind, {}) if c not in familiar and c != "neutral"]
    return lesson + [c for c in TRANSFER_TEMPLATES.get(kind, {}) if c not in familiar]


def make(concept: str, context: str, difficulty: int, lang: str, rng: random.Random, avoid: list[dict] | None = None) -> P.Problem:
    """A checked problem told in `context` (a lesson context or a transfer-only one)."""
    kind = P.KIND[concept]
    tt = TRANSFER_TEMPLATES.get(kind, {}).get(context)
    pr = P.make(concept, difficulty, context if not tt else "neutral", lang, rng, avoid=avoid)
    if tt:
        pr.text = (tt[1] if lang in ("hi", "hinglish") else tt[0]).format(**pr.params)
        pr.context = context
    return pr


def is_transfer_context(context: str) -> bool:
    return any(context in v for v in TRANSFER_TEMPLATES.values())


def score(db: DB, student_id: str, concept: str) -> dict:
    """Mastery next to transfer: correct answers in contexts the concept was not learned in."""
    familiar = familiar_contexts(db, student_id, concept)
    rows = [r for r in attempts.rows(db, student_id, concept) if r["context"] not in familiar or r["source"] == "transfer"]
    n, k = len(rows), sum(r["correct"] for r in rows)
    model = load_model(db, student_id, curriculum.graph())
    mastery = model.p_now(concept, today())
    tscore = k / n if n else None
    if n == 0:
        status = "untested"
    elif tscore >= 0.7 and n >= 2:
        status = "transfers"
    elif mastery >= 0.7 and tscore < 0.5:
        status = "context-bound"
    else:
        status = "partial"
    return {"concept_id": concept, "name": curriculum.BY_ID[concept]["name"], "topic": curriculum.BY_ID[concept]["topic"],
            "mastery": round(mastery, 3), "transfer": None if tscore is None else round(tscore, 3), "items": n, "correct": k,
            "familiar": sorted(familiar), "tested_in": sorted({r["context"] for r in rows}), "status": status}


def scores(db: DB, student_id: str) -> list[dict]:
    model = load_model(db, student_id, curriculum.graph())
    return [score(db, student_id, c) for c in curriculum.graph().ids if model.s[c].n > 0]


# --------------------------------------------------------------------------- the stand-alone test

def _key(student_id: str) -> str:
    return f"guru:transfer:{student_id}"


def start(db: DB, student_id: str, concept: str, n: int = 3, lang: str = "en", seed: int | None = None) -> dict:
    if concept not in curriculum.BY_ID:
        raise KeyError(concept)
    rng = random.Random(seed)
    kind = P.KIND[concept]
    ctxs = candidate_contexts(kind, familiar_contexts(db, student_id, concept)) or list(TRANSFER_TEMPLATES.get(kind, {})) or ["neutral"]
    items, avoid = [], []
    for i in range(n):
        ctx = ctxs[i % len(ctxs)]
        pr = make(concept, ctx, 2, lang, rng, avoid)
        avoid.append(pr.params)
        items.append({"problem": pr.to_dict(), "answered": None})
    db.set_kv(_key(student_id), {"concept": concept, "lang": lang, "items": items})
    return _public(db, student_id)


def _public(db: DB, student_id: str) -> dict:
    st = db.get_kv(_key(student_id)) or {}
    out = []
    for i, it in enumerate(st.get("items", [])):
        pr = P.Problem.from_dict(it["problem"])
        row = {"index": i, "question": pr.text, "context": pr.context,
               "context_label": LABELS.get(pr.context) or contexts.CONTEXTS.get(pr.context, {}).get("label", pr.context)}
        if it["answered"]:
            row.update(it["answered"])
        out.append(row)
    concept = st.get("concept")
    return {"concept": concept, "concept_name": curriculum.BY_ID[concept]["name"] if concept else None, "items": out,
            "done": bool(out) and all(it.get("result") for it in out), "score": score(db, student_id, concept) if concept else None}


def answer(db: DB, student_id: str, index: int, text: str, confidence: float | None = None) -> dict:
    st = db.get_kv(_key(student_id))
    if not st or not (0 <= index < len(st["items"])):
        raise KeyError("transfer item")
    it = st["items"][index]
    pr = P.Problem.from_dict(it["problem"])
    ev = classify(pr, text)
    if ev.kind in ("no_number",):
        return {**_public(db, student_id), "error": "I could not find a number in that answer."}
    model = load_model(db, student_id, curriculum.graph())
    score_v = 1.0 if ev.kind == "correct" else 0.0
    ups = model.observe(pr.concept, score_v, "numeric", pr.difficulty, today(), weight=0.6)
    save_updates(db, student_id, model, ups, "guru_transfer", score_v, text)
    attempts.record(db, student_id, pr, ev, "transfer", text, st.get("lang", "en"), confidence)
    it["answered"] = {"result": "correct" if ev.kind == "correct" else "wrong", "said": text, "answer": fmt(pr.key),
                      "solution": P.solution(pr, st.get("lang", "en")), "evidence": ev.kind, "matches": ev.matches}
    db.set_kv(_key(student_id), st)
    return _public(db, student_id)
