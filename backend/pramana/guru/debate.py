"""Socratic debate mode: the student has to defend, test and revise their own reasoning.

    Guru:    Is 1/3 greater than 1/2?
    Student: Yes, because 3 is greater than 2.
    Guru:    Interesting. If the denominator gets larger, does the fraction always get larger?
    Student: I think so.
    Guru:    Let's test it: 1/2 of a roti or 1/10 of the same roti, which is more?
    ...      recognise the contradiction, build your own counterexample, revise, transfer.

Every check is mechanical: a counterexample is verified with exact fractions, a test case has a
computed answer and the transfer item comes from the checked problem generator. Four skills are
scored, beyond answer correctness:

    explain         can say WHY an answer is right
    contradiction   recognises that the test case contradicts their rule
    counterexample  constructs a valid counterexample of their own
    transfer        applies the corrected idea to a new problem
"""
from __future__ import annotations

import json
import random
import re
import time
from dataclasses import dataclass, field
from fractions import Fraction as F
from typing import Callable

from ..db import DB
from ..service import load_model, save_updates, today
from . import attempts, curriculum, memory, problems as P
from .diagnosis import classify
from .spoken import fmt, read

SKILLS = ("explain", "contradiction", "counterexample", "transfer")

YES = r"\b(yes|yeah|yep|haan|han|ha|haa|ji|true|right|sahi|correct|of course|bilkul|always|hamesha|i think so|ho jata)\b"
NO = r"\b(no|nope|nahi|nahin|nai|false|not|never|galat|wrong|kabhi nahi)\b"


# --------------------------------------------------------------------------- reading answers

_FRAC = re.compile(r"(\d+)\s*(?:/|by|over|upon|bata|baata|out of)\s*(\d+)", re.I)


def raw_fractions(text: str) -> list[tuple[int, int]]:
    """Fractions as written, unreduced: '2/4 and 1/3' -> [(2, 4), (1, 3)]."""
    return [(int(a), int(b)) for a, b in _FRAC.findall(text) if int(b) != 0]


def values(text: str) -> list[F]:
    """Every number in the text in order of appearance, fractions kept whole."""
    out: list[tuple[int, F]] = []
    taken = []
    for m in _FRAC.finditer(text):
        if int(m.group(2)):
            out.append((m.start(), F(int(m.group(1)), int(m.group(2)))))
            taken.append((m.start(), m.end()))
    for m in re.finditer(r"\d+(?:\.\d+)?", text):
        if not any(a <= m.start() < b for a, b in taken):
            out.append((m.start(), F(m.group())))
    if not out:                                   # spoken numbers: "one half and one tenth"
        for i, seg in enumerate(re.split(r"\band\b|\baur\b|,|\bor\b|\bvs\b|\bthan\b|\bse\b", text.lower())):
            r = read(seg)
            if r.answer is not None:
                out.append((i, r.answer))
    return [v for _, v in sorted(out, key=lambda x: x[0])]


def yesno(text: str) -> bool | None:
    low = f" {text.lower()} "
    n, y = re.search(NO, low), re.search(YES, low)
    if n and (not y or n.start() <= y.start()):
        return False
    return True if y else None


def _has(text: str, words: list[str]) -> bool:
    low = text.lower()
    return any(w in low for w in words)


def _first_is(text: str, good: F, bad: F, good_words: list[str] = ()) -> bool:
    vals = values(text)
    if good in vals and (bad not in vals or vals.index(good) < vals.index(bad)):
        return not _has(text, ["smaller", "less", "kam", "chhota"]) or bad in vals
    return bad not in vals and _has(text, list(good_words))


# --------------------------------------------------------------------------- claims

@dataclass
class Claim:
    id: str
    concept: str
    title: str
    question: tuple[str, str]
    correct: bool                       # the right answer to `question` (yes = True)
    explain_words: list[str]
    challenge: tuple[str, str]
    test: tuple[str, str]
    test_check: Callable[[str], bool]
    test_answer: tuple[str, str]
    contradiction: tuple[str, str]
    counter_prompt: tuple[str, str]
    counter_check: Callable[[str], tuple[bool, str]]
    revise: tuple[str, str]
    revise_check: Callable[[str], bool]
    truth: tuple[str, str]
    misconception: str | None = None
    transfer: Callable[[random.Random, str], dict] | None = field(default=None)


def _counter_compare(text: str) -> tuple[bool, str]:
    pairs = raw_fractions(text)
    for i in range(len(pairs)):
        for j in range(len(pairs)):
            (a, b), (c, d) = pairs[i], pairs[j]
            if i != j and b > d and F(a, b) < F(c, d):
                return True, f"Yes: {a}/{b} has the bigger denominator, yet it is smaller than {c}/{d}."
    return False, "I need two fractions where the one with the BIGGER denominator is the SMALLER fraction, like 1/5 and 1/3."


def _counter_mul(text: str) -> tuple[bool, str]:
    vals = [v for v in values(text) if v > 0]
    for i in range(len(vals)):
        for j in range(i + 1, len(vals)):
            a, b = vals[i], vals[j]
            if a * b < max(a, b):
                return True, f"Yes: {fmt(a)} × {fmt(b)} = {fmt(a * b)}, which is smaller than {fmt(max(a, b))}."
    return False, "I need a multiplication whose answer is smaller than the number you started with, like 10 × 1/5."


def _counter_add(text: str) -> tuple[bool, str]:
    pairs = raw_fractions(text)
    for i in range(len(pairs)):
        for j in range(i + 1, len(pairs)):
            (a, b), (c, d) = pairs[i], pairs[j]
            med = F(a + c, b + d)
            if med < max(F(a, b), F(c, d)):
                return True, (f"Yes: the rule gives {a + c}/{b + d}, which is smaller than {fmt(max(F(a, b), F(c, d)))}. "
                              f"Adding something should make it bigger, so the rule must be wrong.")
    return False, "Give me two different fractions, like 1/2 and 1/3, and I will check what the rule does to them."


def _counter_pct(text: str) -> tuple[bool, str]:
    vals = [v for v in values(text) if v > 0]
    for n in vals:
        if n * F(3, 4) in vals and n * F(3, 4) != n:
            return True, f"Yes: {fmt(n)} goes up to {fmt(n * F(3, 2))} and back down to {fmt(n * F(3, 4))}, not {fmt(n)}."
    if vals:
        n = vals[0]
        return False, f"Check it: {fmt(n)} up 50% is {fmt(n * F(3, 2))}; 50% of that is {fmt(n * F(3, 4))} off. Where does it end?"
    return False, "Pick a starting price, take it up 50%, then down 50%, and tell me both numbers."


def _counter_eq(text: str) -> tuple[bool, str]:
    vals = values(text)
    for i in range(min(3, len(vals))):
        for j in range(i + 1, min(4, len(vals))):
            a, c = vals[i], vals[j]
            if a + c in vals[j + 1:] and a != 0:
                return True, f"Yes: keeping the sign gives x = {fmt(a + c)}, and {fmt(a + c)} + {fmt(a)} = {fmt(2 * a + c)}, not {fmt(c)}."
    return False, "Make an equation like x + 3 = 10, then show what x would be if the 3 kept its sign, and check it."


def _gen(concept: str) -> Callable[[random.Random, str], dict]:
    def make(rng: random.Random, lang: str) -> dict:
        pr = P.make(concept, 2, "neutral", lang, rng)
        return {"problem": pr.to_dict(), "text": pr.text}
    return make


def _compare_transfer(rng: random.Random, lang: str) -> dict:
    k = rng.choice([2, 3])
    d1, d2 = sorted(rng.sample([4, 5, 6, 7, 8, 9], 2))
    big, small = F(k, d1), F(k, d2)
    en = f"New one: Meena gets {k}/{d2} of a pizza and Ravi gets {k}/{d1} of the same pizza. Which fraction is bigger?"
    hi = f"Naya sawaal: Meena ko pizza ka {k}/{d2} aur Ravi ko usi pizza ka {k}/{d1} mila. Kaunsa fraction bada hai?"
    return {"custom": {"big": str(big), "small": str(small), "big_text": f"{k}/{d1}"}, "text": hi if lang in ("hi", "hinglish") else en}


CLAIMS: dict[str, Claim] = {c.id: c for c in [
    Claim("compare-den", "m-frac-concept", "Bigger denominator, bigger fraction?",
          ("Is 1/3 greater than 1/2? Answer, and tell me why.", "Kya 1/3, 1/2 se bada hai? Jawab do aur kyun, yeh bhi batao."),
          False, ["piece", "tukde", "tukda", "share", "more people", "divided into more", "smaller", "chhota", "less"],
          ("Interesting. If the denominator gets larger, does the fraction always get larger?",
           "Dilchasp. Agar denominator bada ho jaaye, to kya fraction hamesha bada ho jaata hai?"),
          ("Let's test it. One roti shared equally by 2 people, or the same roti shared by 10 people. Who gets more: the person with 1/2 or the person with 1/10?",
           "Chalo aazmaate hain. Ek roti 2 logon mein barabar baati, ya wahi roti 10 logon mein. Kisko zyada mila: 1/2 wale ko ya 1/10 wale ko?"),
          lambda t: _first_is(t, F(1, 2), F(1, 10), ["half", "aadha", "aadhi", "first", "pehle", "2 people", "two people", "2 log"]),
          ("The person with 1/2 gets more.", "1/2 wale ko zyada milta hai."),
          ("So 1/2 is bigger than 1/10, even though 10 is bigger than 2. Your rule said a bigger denominator gives a bigger fraction. Do you see the contradiction?",
           "To 1/2, 1/10 se bada hai, jabki 10, 2 se bada hai. Aapka rule kehta tha bada denominator matlab bada fraction. Kya aapko virodh dikh raha hai?"),
          ("Now you build one. Give me two fractions where the one with the BIGGER denominator is the SMALLER fraction.",
           "Ab aap banao. Do fractions batao jahan BADE denominator wala fraction CHHOTA ho."),
          _counter_compare,
          ("Back to the start: is 1/3 greater than 1/2? Give your new answer and the reason.",
           "Shuru wale sawaal par wapas: kya 1/3, 1/2 se bada hai? Naya jawab aur kaaran batao."),
          lambda t: yesno(t) is False or _first_is(t, F(1, 2), F(1, 3)),
          ("With the same numerator, a bigger denominator cuts the whole into more pieces, so each piece is smaller.",
           "Upar ka number same ho to bada denominator matlab zyada tukde, isliye har tukda chhota."),
          None, _compare_transfer),
    Claim("mul-bigger", "m-frac-mul", "Does multiplying always make it bigger?",
          ("Does multiplying always make a number bigger? For example, is 8 × 1/2 bigger than 8?",
           "Kya guna karne se number hamesha bada hota hai? Jaise, kya 8 × 1/2, 8 se bada hai?"),
          False, ["half", "part", "less than 1", "less than one", "smaller than 1", "fraction", "aadha", "hissa", "1 se kam"],
          ("Think about it: whenever you multiply by a number, does the answer always grow?",
           "Socho: jab bhi kisi number se guna karte ho, kya jawab hamesha badhta hai?"),
          ("Let's test it. What is 8 × 1/2? Think of half of 8 rotis.", "Aazmaate hain. 8 × 1/2 kitna hai? 8 roti ka aadha socho."),
          lambda t: F(4) in values(t),
          ("8 × 1/2 = 4.", "8 × 1/2 = 4."),
          ("So 8 × 1/2 = 4, which is smaller than 8. But the rule said multiplying always makes it bigger. Do you see the contradiction?",
           "To 8 × 1/2 = 4, jo 8 se chhota hai. Par rule kehta tha guna se hamesha bada hota hai. Virodh dikha?"),
          ("Your turn: give me a multiplication where the answer is smaller than the number you started with, like '10 times 1/5'.",
           "Aapki baari: aisa guna batao jiska jawab shuru wale number se chhota ho, jaise '10 guna 1/5'."),
          _counter_mul,
          ("So, does multiplying always make a number bigger? When does it make it smaller?",
           "To kya guna se number hamesha bada hota hai? Kab chhota hota hai?"),
          lambda t: yesno(t) is False or _has(t, ["less than 1", "less than one", "fraction", "smaller than 1", "1 se kam", "between 0 and 1"]),
          ("Multiplying by a number less than 1 takes only a part of it, so the answer is smaller.",
           "1 se chhote number se guna karna sirf ek hissa lena hai, isliye jawab chhota hota hai."),
          None, _gen("m-frac-mul")),
    Claim("add-across", "m-frac-add", "Add the tops, add the bottoms?",
          ("Is 1/2 + 1/2 equal to 2/4? Answer, and tell me why.", "Kya 1/2 + 1/2 = 2/4? Jawab do aur kyun batao."),
          False, ["same size", "pieces", "whole", "one", "denominator stays", "ek", "poori", "tukde", "same denominator"],
          ("Interesting. Is it always right to add the tops and add the bottoms?",
           "Dilchasp. Kya upar ko upar se aur neeche ko neeche se jodna hamesha sahi hai?"),
          ("Picture it: half a roti, then another half a roti. How much roti is that altogether?",
           "Socho: aadhi roti, phir ek aur aadhi roti. Kul kitni roti hui?"),
          lambda t: F(1) in values(t) or _has(t, ["whole", "poori", "puri", "one roti", "ek roti", "full"]),
          ("One whole roti.", "Ek poori roti."),
          ("So two halves make one whole roti. But 2/4 is the same as 1/2, only half a roti. Do you see the contradiction?",
           "To do aadhi milkar ek poori roti. Par 2/4 to 1/2 hi hai, sirf aadhi roti. Virodh dikha?"),
          ("Now find your own: give me two fractions where 'add the tops and add the bottoms' gives an answer SMALLER than one of them.",
           "Ab khud dhoondo: do fractions batao jahan 'upar jodo, neeche jodo' ka jawab unme se ek se CHHOTA aaye."),
          _counter_add,
          ("So what is 1/2 + 1/2, and how should fractions with the same denominator be added?",
           "To 1/2 + 1/2 kitna hai, aur same denominator wale fractions kaise jodte hain?"),
          lambda t: F(1) in values(t) or _has(t, ["whole", "poori", "one"]),
          ("With the same denominator, add the tops and keep the bottom: the size of the pieces does not change. 1/2 + 1/2 = 2/2 = 1.",
           "Same denominator ho to upar jodo aur neeche wahi rakho: tukdon ka size nahi badalta. 1/2 + 1/2 = 2/2 = 1."),
          "add-across", _gen("m-frac-add")),
    Claim("pct-up-down", "m-pct-change", "Up 50%, down 50%: back to start?",
          ("A price goes up by 50% and then down by 50%. Is it back where it started?",
           "Ek keemat 50% badhti hai aur phir 50% ghat-ti hai. Kya woh wapas shuru wali keemat par aa gayi?"),
          False, ["original", "new price", "bigger", "different", "150", "base", "alag", "badi keemat", "of the new"],
          ("Hmm. Is 50% of one amount always the same as 50% of another amount?", "Hmm. Kya ek raashi ka 50% hamesha doosri raashi ke 50% jitna hota hai?"),
          ("Let's try it. Start at ₹100. Up 50% makes ₹150. Now take 50% off ₹150. What is the new price?",
           "Aazmaate hain. ₹100 se shuru. 50% badhkar ₹150. Ab ₹150 ka 50% ghatao. Nayi keemat kya hai?"),
          lambda t: F(75) in values(t),
          ("₹75.", "₹75."),
          ("₹75, not ₹100. So going up 50% and then down 50% did not bring us back. Do you see where the idea breaks?",
           "₹75, ₹100 nahi. To 50% upar aur 50% neeche jaane se hum wapas nahi aaye. Dikha kahan galti hai?"),
          ("Your turn: pick any starting price and show me it does not come back. Tell me the start and where it ends.",
           "Aapki baari: koi bhi shuruaati keemat lo aur dikhao ki woh wapas nahi aati. Shuru aur ant dono batao."),
          _counter_pct,
          ("So why does it not come back? What is each 50% taken of?", "To wapas kyun nahi aati? Har 50% kis raashi ka liya gaya?"),
          lambda t: _has(t, ["original", "new", "different", "150", "bigger", "base", "alag", "nayi", "badi", "pehle"]),
          ("A percentage is always of some amount. The 50% off is taken of the bigger price, so it removes more than was added.",
           "Pratishat hamesha kisi raashi ka hota hai. 50% ki chhoot badi keemat par lagti hai, isliye jitna joda tha usse zyada hat jaata hai."),
          None, _gen("m-pct-change")),
    Claim("eq-sign", "m-lin-eq", "Move it across, keep the sign?",
          ("In x + 5 = 12, can I move the 5 across and write x = 12 + 5? Answer, and tell me why.",
           "x + 5 = 12 mein, kya main 5 ko paar karke x = 12 + 5 likh sakta hoon? Jawab aur kaaran batao."),
          False, ["sign", "subtract", "minus", "both sides", "ghata", "dono taraf", "change", "badal"],
          ("Interesting. When a number moves to the other side, does it keep its sign?",
           "Dilchasp. Jab number doosri taraf jaata hai, kya uska sign wahi rehta hai?"),
          ("Let's check it. If x = 12 + 5 = 17, put 17 back in: what is 17 + 5?", "Check karte hain. Agar x = 12 + 5 = 17, to 17 wapas rakho: 17 + 5 kitna?"),
          lambda t: F(22) in values(t),
          ("17 + 5 = 22.", "17 + 5 = 22."),
          ("17 + 5 is 22, not 12. So x = 17 does not make the equation true. Do you see the contradiction?",
           "17 + 5 = 22, 12 nahi. To x = 17 se equation sahi nahi hoti. Virodh dikha?"),
          ("Your turn: make up an equation like x + 3 = 10, and show me what goes wrong if the number keeps its sign.",
           "Aapki baari: x + 3 = 10 jaisi equation banao aur dikhao ki sign na badalne par kya galat hota hai."),
          _counter_eq,
          ("So what is x in x + 5 = 12, and what happens to the 5 when it moves?", "To x + 5 = 12 mein x kya hai, aur 5 ke saath kya hota hai jab woh paar jaata hai?"),
          lambda t: F(7) in values(t),
          ("Moving a term across is really subtracting it from both sides, so its sign changes: x = 12 − 5 = 7.",
           "Term ko paar karna asal mein dono taraf se ghatana hai, isliye sign badalta hai: x = 12 − 5 = 7."),
          "eq-no-sign-change", _gen("m-lin-eq")),
]}

# stage -> what comes next after a pass / a fail
FLOW_WRONG = ["challenge", "test", "contradiction", "counterexample", "revise", "transfer"]
FLOW_RIGHT = ["explain", "counterexample", "transfer"]


def _key(student_id: str) -> str:
    return f"guru:debate:{student_id}"


def _l(pair: tuple[str, str], lang: str) -> str:
    return pair[1] if lang in ("hi", "hinglish") else pair[0]


def claims() -> list[dict]:
    return [{"id": c.id, "title": c.title, "concept": c.concept, "concept_name": curriculum.BY_ID[c.concept]["name"],
             "question": c.question[0]} for c in CLAIMS.values()]


def start(db: DB, student_id: str, claim_id: str | None = None, lang: str = "en", seed: int | None = None) -> dict:
    if not db.one("SELECT 1 FROM students WHERE id=?", (student_id,)):
        raise KeyError(student_id)
    memory.ensure(db)
    claim = CLAIMS.get(claim_id) if claim_id else random.Random(seed).choice(list(CLAIMS.values()))
    if not claim:
        raise KeyError(claim_id)
    did = db.x("INSERT INTO guru_debates(student_id, ts, claim_id, concept_id) VALUES(?,?,?,?)",
               (student_id, time.time(), claim.id, claim.concept))
    say = _l(claim.question, lang)
    st = {"id": did, "claim": claim.id, "lang": lang, "stage": "claim", "flow": [], "tries": 0, "seed": seed,
          "skills": {s: None for s in SKILLS}, "transcript": [{"who": "guru", "text": say, "stage": "claim"}]}
    db.set_kv(_key(student_id), st)
    return _out(db, student_id, st, say)


def _out(db: DB, student_id: str, st: dict, say: str, feedback: str | None = None) -> dict:
    db.x("UPDATE guru_debates SET skills=?, transcript=?, done=? WHERE id=?",
         (json.dumps(st["skills"]), json.dumps(st["transcript"], ensure_ascii=False), int(st["stage"] == "done"), st["id"]))
    db.set_kv(_key(student_id), st)
    claim = CLAIMS[st["claim"]]
    return {"debate_id": st["id"], "claim": st["claim"], "title": claim.title, "stage": st["stage"], "say": say,
            "feedback": feedback, "skills": st["skills"], "transcript": st["transcript"], "done": st["stage"] == "done",
            "lang": st["lang"]}


def turn(db: DB, student_id: str, text: str) -> dict:
    st = db.get_kv(_key(student_id))
    if not st:
        raise KeyError("no debate is open")
    if st["stage"] == "done":
        return _out(db, student_id, st, st["transcript"][-1]["text"])
    claim = CLAIMS[st["claim"]]
    lang = st["lang"]
    st["transcript"].append({"who": "student", "text": text, "stage": st["stage"]})
    stage = st["stage"]
    ok, feedback = _check(db, student_id, st, claim, stage, text)
    if stage == "claim":
        st["flow"] = list(FLOW_RIGHT if ok else FLOW_WRONG)
        if ok:
            feedback = "Correct. " if lang == "en" else "Sahi. "
    elif ok or st["tries"] >= 1:
        if stage in ("explain", "contradiction", "counterexample", "transfer"):
            st["skills"][stage] = bool(ok)
        if stage == "revise" and st["skills"]["explain"] is None:
            st["skills"]["explain"] = bool(ok) and _has(text, claim.explain_words + ["because", "kyunki", "since"])
        if not ok:                                   # second miss: give the answer and move on
            feedback = (feedback or "") + " " + _reveal(claim, stage, lang, st)
    else:
        st["tries"] += 1
        retry = ("Not quite. " if lang == "en" else "Poora nahi. ") + (feedback or "") + " " + ("Try once more." if lang == "en" else "Ek baar aur try karo.")
        st["transcript"].append({"who": "guru", "text": retry.strip(), "stage": stage})
        return _out(db, student_id, st, retry.strip(), feedback)
    st["tries"] = 0
    nxt = st["flow"].pop(0) if st["flow"] else "done"
    st["stage"] = nxt
    say = _prompt(claim, nxt, lang, st)
    full = " ".join(x for x in ((feedback or "").strip(), say) if x)
    st["transcript"].append({"who": "guru", "text": full, "stage": nxt})
    return _out(db, student_id, st, full, feedback)


def _check(db: DB, student_id: str, st: dict, claim: Claim, stage: str, text: str) -> tuple[bool, str | None]:
    if stage == "claim":
        yn = yesno(text)
        if yn is None and claim.id == "compare-den":
            yn = not _first_is(text, F(1, 2), F(1, 3))
        return yn == claim.correct, None
    if stage == "explain":
        return _has(text, claim.explain_words), None
    if stage == "challenge":
        return True, None                            # any answer opens the test case
    if stage == "test":
        return claim.test_check(text), None
    if stage == "contradiction":
        yn = yesno(text)
        return bool(yn) or _has(text, ["contradiction", "wrong", "galat", "not always", "doesn't work", "nahi hota", "virodh"]), None
    if stage == "counterexample":
        return claim.counter_check(text)
    if stage == "revise":
        return claim.revise_check(text), None
    if stage == "transfer":
        return _check_transfer(db, student_id, st, claim, text)
    return False, None


def _check_transfer(db: DB, student_id: str, st: dict, claim: Claim, text: str) -> tuple[bool, str | None]:
    item = st.get("transfer_item") or {}
    if "custom" in item:
        c = item["custom"]
        ok = _first_is(text, F(c["big"]), F(c["small"]))
        model = load_model(db, student_id, curriculum.graph())
        ups = model.observe(claim.concept, float(ok), "short", 2, today(), weight=0.5)
        save_updates(db, student_id, model, ups, "guru_debate", float(ok), text)
        return ok, f"The bigger one is {c['big_text']}."
    pr = P.Problem.from_dict(item["problem"])
    ev = classify(pr, text)
    ok = ev.kind == "correct"
    model = load_model(db, student_id, curriculum.graph())
    ups = model.observe(pr.concept, float(ok), "numeric", pr.difficulty, today(), weight=0.5)
    save_updates(db, student_id, model, ups, "guru_debate", float(ok), text)
    attempts.record(db, student_id, pr, ev, "debate", text, st["lang"])
    return ok, P.solution(pr, st["lang"]) if not ok else None


def _prompt(claim: Claim, stage: str, lang: str, st: dict) -> str:
    if stage == "explain":
        return "Why? Explain it so a friend would be convinced." if lang == "en" else "Kyun? Aise samjhao ki dost maan jaaye."
    if stage == "transfer":
        item = claim.transfer(random.Random(st.get("seed")), lang)
        st["transfer_item"] = item
        return ("Now a new problem to see if it carries over: " if lang == "en" else "Ab ek naya sawaal, dekhte hain samajh aage jaati hai ya nahi: ") + item["text"]
    if stage == "done":
        got = [s for s, v in st["skills"].items() if v]
        return (_l(claim.truth, lang) + " " + (f"Debate finished. You showed: {', '.join(got) or 'a willingness to test your idea'}."
                                               if lang == "en" else f"Bahas khatam. Aapne dikhaya: {', '.join(got) or 'apni soch ko parakhna'}."))
    return _l(getattr(claim, {"challenge": "challenge", "test": "test", "contradiction": "contradiction",
                              "counterexample": "counter_prompt", "revise": "revise"}[stage]), lang)


def _reveal(claim: Claim, stage: str, lang: str, st: dict) -> str:
    if stage == "test":
        return _l(claim.test_answer, lang)
    if stage in ("revise", "explain"):
        return _l(claim.truth, lang)
    return ""


def history(db: DB, student_id: str) -> list[dict]:
    memory.ensure(db)
    out = db.q("SELECT id, ts, claim_id, concept_id, skills, done FROM guru_debates WHERE student_id=? ORDER BY id DESC LIMIT 20", (student_id,))
    for r in out:
        r["skills"] = json.loads(r["skills"])
        r["title"] = CLAIMS[r["claim_id"]].title if r["claim_id"] in CLAIMS else r["claim_id"]
    return out


def skill_summary(db: DB, student_id: str) -> dict:
    rows = history(db, student_id)
    out = {}
    for s in SKILLS:
        vals = [r["skills"].get(s) for r in rows if r["skills"].get(s) is not None]
        out[s] = {"shown": sum(1 for v in vals if v), "assessed": len(vals), "rate": round(sum(1 for v in vals if v) / len(vals), 3) if vals else None}
    return out
