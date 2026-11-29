"""Counterfactual teaching engine: discover which explanation actually works for this student.

When a student needs an explanation (a confirmed misconception, or a worked solution after being
stuck), Guru picks one of several *styles* of explanation:

    visual       a picture on the student's own numbers (fraction strips, a 100-square, a balance)
    analogy      a cricket analogy
    procedural   a step-by-step numerical explanation (Guru's original remedy)
    socratic     a short chain of guiding questions with their answers
    real_world   a shopping example on the same numbers

The style is recorded as a *trial*. Its outcome is NOT whether the student liked it: it is whether
the student answers the next *unseen* item on that concept correctly (a different problem, so it
measures learning rather than recall of the explanation). Each trial also stores what the learner
model expected before the explanation, so the measured quantity is

    lift = outcome - expected

i.e. how much better the student did than the model predicted without knowing which style was used.
Styles are chosen by Thompson sampling over per-student Beta posteriors, lightly informed by the
whole class, after each style has been tried once (procedural first, which keeps Guru's original
behaviour for new students).
"""
from __future__ import annotations

import random
import time
from fractions import Fraction as F
from math import lcm

from ..db import DB
from . import contexts, memory, misconceptions as M, problems as P
from .diagnosis import fingerprint
from .spoken import fmt

STYLES = {
    "visual": {"label": "Visual explanation", "modality": "visual"},
    "analogy": {"label": "Cricket analogy", "modality": "example"},
    "procedural": {"label": "Step-by-step numbers", "modality": "procedural"},
    "socratic": {"label": "Socratic questions", "modality": "verbal"},
    "real_world": {"label": "Real-world shopping", "modality": "example"},
}
EXPLORE_ORDER = ["procedural", "visual", "analogy", "real_world", "socratic"]
CLASS_WEIGHT = 0.25          # how much one classmate's trial counts compared with the student's own


# --------------------------------------------------------------------------- choosing

def stats(db: DB, student_id: str | None = None) -> dict[str, dict]:
    """Trials, successes and mean lift per style (for one student, or the whole class when student_id is None)."""
    memory.ensure(db)
    where, args = ("WHERE outcome IS NOT NULL AND student_id=?", (student_id,)) if student_id else ("WHERE outcome IS NOT NULL", ())
    out = {s: {"style": s, "label": v["label"], "modality": v["modality"], "trials": 0, "successes": 0, "lift": 0.0}
           for s, v in STYLES.items()}
    for r in db.q(f"SELECT style, COUNT(*) AS n, SUM(outcome) AS k, AVG(outcome - expected) AS lift "
                  f"FROM guru_interventions {where} GROUP BY style", args):
        if r["style"] in out:
            out[r["style"]].update(trials=r["n"], successes=int(r["k"] or 0), lift=round(r["lift"] or 0.0, 3))
    return out


def choose(db: DB, student_id: str, rng: random.Random) -> str:
    mine = stats(db, student_id)
    tried = {s for s, v in mine.items() if v["trials"] > 0}
    pending = {r["style"] for r in db.q("SELECT style FROM guru_interventions WHERE student_id=? AND outcome IS NULL", (student_id,))}
    for s in EXPLORE_ORDER:
        if s not in tried and s not in pending:
            return s
    klass = stats(db)

    def sample(s: str) -> float:
        me, cl = mine[s], klass[s]
        others_k, others_n = cl["successes"] - me["successes"], cl["trials"] - me["trials"]
        a = 1 + me["successes"] + CLASS_WEIGHT * others_k
        b = 1 + (me["trials"] - me["successes"]) + CLASS_WEIGHT * (others_n - others_k)
        return rng.betavariate(a, b)
    return max(STYLES, key=sample)


def preferred(db: DB, student_id: str, min_trials: int = 3) -> str | None:
    """The style with the best measured lift, once there is enough evidence to say so."""
    st = [v for v in stats(db, student_id).values() if v["trials"] >= 1]
    if sum(v["trials"] for v in st) < min_trials or not st:
        return None
    best = max(st, key=lambda v: (v["lift"] * v["trials"] / (v["trials"] + 1), v["trials"]))
    return best["style"] if best["lift"] > 0 else None


# --------------------------------------------------------------------------- trials

def open_trial(db: DB, student_id: str, concept: str, style: str, trigger: P.Problem, expected: float,
               misconception: str | None = None) -> int:
    memory.ensure(db)
    # an older trial on this concept that never got an outcome is closed as unmeasured
    db.x("DELETE FROM guru_interventions WHERE student_id=? AND concept_id=? AND outcome IS NULL", (student_id, concept))
    return db.x("INSERT INTO guru_interventions(student_id, ts, concept_id, misconception_id, style, trigger_fp, expected) "
                "VALUES(?,?,?,?,?,?,?)", (student_id, time.time(), concept, misconception, style, fingerprint(trigger), expected))


def close_trial(db: DB, student_id: str, pr: P.Problem, correct: bool) -> dict | None:
    """Record the outcome of a pending trial if `pr` is a new, unseen item on the same concept."""
    memory.ensure(db)
    row = db.one("SELECT * FROM guru_interventions WHERE student_id=? AND concept_id=? AND outcome IS NULL ORDER BY id DESC LIMIT 1",
                 (student_id, pr.concept))
    fp = fingerprint(pr)
    if not row or row["trigger_fp"] == fp:
        return None
    db.x("UPDATE guru_interventions SET outcome=?, outcome_ts=?, outcome_fp=? WHERE id=?", (int(correct), time.time(), fp, row["id"]))
    return {"style": row["style"], "label": STYLES[row["style"]]["label"], "outcome": int(correct),
            "lift": round(int(correct) - row["expected"], 3)}


def history(db: DB, student_id: str, limit: int = 30) -> list[dict]:
    memory.ensure(db)
    out = db.q("SELECT * FROM guru_interventions WHERE student_id=? ORDER BY id DESC LIMIT ?", (student_id, limit))
    for r in out:
        r["label"] = STYLES.get(r["style"], {}).get("label", r["style"])
    return out


# --------------------------------------------------------------------------- rendering

def visual(pr: P.Problem) -> dict | None:
    """A drawable description of the problem on its own numbers (rendered by the frontend)."""
    p, k = pr.params, pr.kind
    if k in ("frac-add", "frac-mul", "frac-div"):
        bars = [{"num": p["a"], "den": p["b"]}, {"num": p["c"], "den": p["d"]}]
        if k == "frac-add":
            L = lcm(p["b"], p["d"])
            bars += [{"num": p["a"] * L // p["b"], "den": L, "label": f"{p['a']}/{p['b']} recut"},
                     {"num": p["c"] * L // p["d"], "den": L, "label": f"{p['c']}/{p['d']} recut"}]
        return {"type": "fraction_bars", "op": {"frac-add": "+", "frac-mul": "×", "frac-div": "÷"}[k], "bars": bars}
    if k in ("frac-concept", "frac-equiv"):
        bars = [{"num": p["a"], "den": p["b"]}]
        if k == "frac-equiv":
            bars.append({"num": p["a"] * p["d"] // p["b"], "den": p["d"]})
        return {"type": "fraction_bars", "op": "=", "bars": bars}
    if k == "pct":
        return {"type": "hundred_grid", "percent": p["p"], "whole": p["n"]}
    if k == "pct-change":
        return {"type": "hundred_grid", "percent": int(F(p["sell"] - p["cost"], p["cost"]) * 100), "whole": p["cost"]}
    if k in ("lin-eq", "word"):
        return {"type": "balance", "a": p["a"], "b": p["b"], "c": p["c"]}
    return None


def _visual_text(pr: P.Problem, hi: bool) -> str:
    p, k = pr.params, pr.kind
    if k == "frac-add":
        L = lcm(p["b"], p["d"])
        a2, c2 = p["a"] * L // p["b"], p["c"] * L // p["d"]
        return (f"Socho do barabar patti hain. Pehli ko {p['b']} tukdon mein kaato aur {p['a']} rango; doosri ko {p['d']} mein, {p['c']} rango. "
                f"Tukde alag size ke hain, isliye dono ko {L} tukdon mein dobara kaato: ab {a2} aur {c2} rangeen hain, kul {a2 + c2} tukde {L} mein se."
                if hi else
                f"Picture two strips the same length. Cut the first into {p['b']} pieces and shade {p['a']}; cut the second into {p['d']} and shade {p['c']}. "
                f"The pieces are different sizes, so recut both strips into {L} pieces: now {a2} and {c2} are shaded, {a2 + c2} pieces out of {L} in all.")
    if k == "frac-mul":
        return (f"Ek patti ka {p['c']}/{p['d']} rango. Ab us rangeen hisse ko {p['b']} mein baanto aur {p['a']} lo. Poori patti {p['b'] * p['d']} chhote tukdon mein bati, "
                f"aur {p['a'] * p['c']} tukde dono baar rangeen hain." if hi else
                f"Shade {p['c']}/{p['d']} of a strip. Now split that shaded part into {p['b']} and keep {p['a']}. The whole strip is now cut into {p['b'] * p['d']} "
                f"small pieces, and {p['a'] * p['c']} of them are shaded twice: that is the answer, {p['a'] * p['c']}/{p['b'] * p['d']}.")
    if k == "frac-div":
        return (f"{p['a']}/{p['b']} ki patti par {p['c']}/{p['d']} ke tukde rakho aur gino kitni baar fit hote hain." if hi else
                f"Lay pieces of size {p['c']}/{p['d']} along a strip of length {p['a']}/{p['b']} and count how many fit. "
                f"Counting how many fit is the same as multiplying by {p['d']}/{p['c']}.")
    if k in ("pct", "pct-change"):
        whole = p.get("n", p.get("cost"))
        pc = p["p"] if k == "pct" else int(F(p["sell"] - p["cost"], p["cost"]) * 100)
        return (f"100 khaanon ka ek grid socho jo poore {whole} ke barabar hai. Har khaana {fmt(F(whole, 100))} ka. {pc} khaane rango." if hi else
                f"Picture a grid of 100 squares standing for the whole {whole}. Each square is worth {fmt(F(whole, 100))}. Shade {pc} squares: "
                f"{pc} × {fmt(F(whole, 100))} is the shaded amount.")
    if k in ("lin-eq", "word"):
        return (f"Taraazu socho: baayein palde mein {p['a']} band thaile (har ek mein x) aur {p['b']} khule sikke, daayein mein {p['c']} sikke. "
                f"Dono taraf se {p['b']} sikke hatao, phir bache {p['c'] - p['b']} ko {p['a']} thailon mein baanto." if hi else
                f"Picture a balance: on the left, {p['a']} closed bags (each holds x) and {p['b']} loose coins; on the right, {p['c']} coins. "
                f"Take {p['b']} coins off both pans, then share the remaining {p['c'] - p['b']} coins equally among the {p['a']} bags.")
    if k == "frac-equiv":
        return (f"Ek patti ko {p['b']} mein kaat kar {p['a']} rango. Wahi patti {p['d']} mein kaato: har purana tukda {p['d'] // p['b']} naye tukde ban jaata hai." if hi else
                f"Cut a strip into {p['b']} and shade {p['a']}. Recut the same strip into {p['d']}: every old piece becomes {p['d'] // p['b']} new pieces.")
    if k == "frac-concept":
        return (f"Ek roti ke {p['b']} barabar tukde socho, {p['a']} rangeen." if hi else
                f"Picture one roti cut into {p['b']} equal pieces with {p['a']} of them shaded.")
    return ""


def _socratic_text(pr: P.Problem, hi: bool) -> str:
    p, k = pr.params, pr.kind
    if k == "frac-add":
        L = lcm(p["b"], p["d"])
        return (f"Khud se poochho: kya 1/{p['b']} aur 1/{p['d']} ek size ke tukde hain? Nahi. Kaunsa size dono mein fit hota hai? 1/{L}. "
                f"{p['a']}/{p['b']} mein kitne 1/{L} hain? {p['a'] * L // p['b']}. Aur {p['c']}/{p['d']} mein? {p['c'] * L // p['d']}. To kul? "
                if hi else
                f"Ask yourself: are 1/{p['b']} and 1/{p['d']} pieces the same size? No. What size fits into both? 1/{L}. "
                f"How many 1/{L}s are in {p['a']}/{p['b']}? {p['a'] * L // p['b']}. And in {p['c']}/{p['d']}? {p['c'] * L // p['d']}. So how many altogether? ") + \
               f"{p['a'] * L // p['b'] + p['c'] * L // p['d']}/{L}."
    if k == "pct":
        return (f"'Percent' ka matlab? Har sau mein. {p['n']} mein kitne sau hain? {fmt(F(p['n'], 100))}. Har sau mein se {p['p']} lo: {p['p']} × {fmt(F(p['n'], 100))} = {fmt(pr.key)}."
                if hi else
                f"What does 'per cent' mean? Per hundred. How many hundreds are in {p['n']}? {fmt(F(p['n'], 100))}. Take {p['p']} from each hundred: "
                f"{p['p']} × {fmt(F(p['n'], 100))} = {fmt(pr.key)}.")
    if k in ("lin-eq", "word"):
        return (f"x ke saath kya hua? {p['a']} se guna, phir {p['b']} joda. Ulta karne ke liye pehle kya hatayein? {p['b']}. Phir? {p['a']} se bhaag. x = {fmt(pr.key)}."
                if hi else
                f"What was done to x? Multiplied by {p['a']}, then {p['b']} added. To undo it, what comes off first? The {p['b']}: {p['a']}x = {p['c'] - p['b']}. "
                f"Then? Divide by {p['a']}: x = {fmt(pr.key)}.")
    return ("Khud se poochho: pehla step kya hai? " if hi else "Ask yourself: what is the first step? ") + P.hint(pr, "hinglish" if hi else "en") + " " + P.solution(pr, "hinglish" if hi else "en")


def render(style: str, pr: P.Problem, lang: str, misconception: str | None = None) -> tuple[str, dict | None]:
    """The explanation text for `pr` in one style, plus an optional visual for the frontend."""
    hi = lang in ("hi", "hinglish")
    m = M.BY_ID.get(misconception) if misconception else None
    procedural = M.remedy(m, pr.params, lang) if m else P.solution(pr, lang)
    if style == "procedural":
        return procedural, None
    if style == "visual":
        txt = _visual_text(pr, hi)
        return (txt + " " + P.solution(pr, lang)).strip() if txt else procedural, visual(pr)
    if style == "analogy":
        an = contexts.analogy(pr.concept, "cricket", lang) or contexts.analogy(pr.concept, "neutral", lang) or ""
        cricket = P.retell(pr, "cricket", lang)
        tail = (("Cricket mein: " if hi else "In cricket terms: ") + cricket.text + " " if cricket.context == "cricket" else "")
        return " ".join(x for x in (an, tail + P.solution(pr, lang)) if x), None
    if style == "real_world":
        shop = P.retell(pr, "market", lang)
        an = contexts.analogy(pr.concept, "market", lang) or ""
        lead = (("Dukaan par socho: " if hi else "Think of it at the shop: ") + shop.text) if shop.context == "market" else an
        return " ".join(x for x in (lead, an if lead != an else "", P.solution(pr, lang)) if x), None
    if style == "socratic":
        return _socratic_text(pr, hi), None
    return procedural, None
