"""Teach-back: "Can you explain this to me in your own words?" and Teach Your Friend.

Reproducing an answer is not understanding. After teaching, Guru asks the student to explain the idea; the explanation
is checked against the concept's KEY IDEAS (each a set of words a correct explanation tends to use, in English, Hindi
and Hinglish), and against misconception phrases. With a model configured, a second opinion adds feedback in plain
words. The result is evidence in the ledger: "explained in own words, 3 of 4 key ideas".
"""
from __future__ import annotations

import json
import re
import time

from .. import llm
from ..db import DB
from ..guru import curriculum
from . import store

# concept -> [(key idea, [words or phrases that show it])]
IDEAS: dict[str, list[tuple[str, list[str]]]] = {
    "m-frac-concept": [("equal parts of a whole", ["equal", "barabar", "same size", "parts", "hisse", "tukde", "pieces", "whole", "poora"]),
                       ("the bottom number counts all the parts", ["bottom", "denominator", "neeche", "har", "total", "kitne hisse", "all the parts"]),
                       ("the top number counts the parts taken", ["top", "numerator", "upar", "ansh", "taken", "liye", "shaded", "rangeen"])],
    "m-frac-equiv": [("same amount, different number of pieces", ["same amount", "same", "utna hi", "equal", "barabar", "same value"]),
                     ("multiply top and bottom by the same number", ["multiply", "guna", "both", "dono", "top and bottom", "upar aur neeche", "same number"]),
                     ("pieces get smaller as their number grows", ["smaller", "chhote", "more pieces", "zyada tukde", "cut", "kaato"])],
    "m-frac-add": [("pieces must be the same size first", ["same size", "ek size", "same denominator", "common denominator", "barabar denominator", "equal pieces"]),
                   ("make the denominators equal", ["lcm", "common", "denominator", "har", "make them equal", "barabar karo"]),
                   ("add only the tops, keep the bottom", ["add the top", "numerators", "upar jodo", "keep the bottom", "denominator same", "neeche wahi"])],
    "m-frac-mul": [("'of' means multiply: a part of a part", ["of", "ka", "part of", "hissa", "hisse ka hissa", "part of a part"]),
                   ("tops times tops, bottoms times bottoms", ["top", "bottom", "numerator", "denominator", "upar", "neeche", "multiply", "guna"]),
                   ("the answer can be smaller", ["smaller", "chhota", "less", "kam"])],
    "m-frac-div": [("how many times one fraction fits in the other", ["how many", "kitni baar", "fit", "aate hain", "times"]),
                   ("flip the second fraction (reciprocal)", ["flip", "ulta", "reciprocal", "vyutkram", "upside down"]),
                   ("then multiply", ["multiply", "guna"])],
    "m-pct": [("per cent means out of 100", ["100", "hundred", "sau", "per hundred", "out of 100", "har sau"]),
              ("p% of N is N × p ÷ 100", ["multiply", "guna", "divide", "bhaag", "÷", "×", "times"]),
              ("a percent can be a fraction like 1/4", ["fraction", "1/4", "quarter", "half", "aadha", "chautha", "hissa"])],
    "m-pct-change": [("change is measured against the original amount", ["original", "starting", "shuruaati", "cost price", "first", "pehle", "old"]),
                     ("find the change first", ["difference", "change", "badlaav", "profit", "munafa", "subtract", "ghatao"]),
                     ("divide by the original and multiply by 100", ["divide", "bhaag", "100", "sau", "multiply"])],
    "m-lin-eq": [("an equation is a balance", ["balance", "taraazu", "equal", "barabar", "both sides", "dono taraf"]),
                 ("do the same to both sides", ["both sides", "dono taraf", "same thing", "ek jaisa"]),
                 ("undo operations to get x alone", ["undo", "ulta", "alone", "akela", "isolate", "subtract", "divide", "ghatao", "bhaag"])],
    "m-word": [("name the unknown", ["unknown", "x", "maan", "let", "variable", "anjaan"]),
               ("turn the story into an equation", ["equation", "samikaran", "write", "likho", "sentence"]),
               ("solve and check", ["solve", "check", "hal", "jaanch", "verify"])],
}
WRONG = {"m-frac-add": ["add the denominators", "add the bottom", "neeche bhi jodo", "denominator jodo", "add both"],
         "m-frac-div": ["divide the tops", "divide top and bottom", "no need to flip"],
         "m-pct": ["percent is the answer", "same as the number"],
         "m-lin-eq": ["keep the sign", "sign does not change", "sign same rehta"]}


def prompt(concept: str, lang: str = "en", friend: str | None = None) -> str:
    name = curriculum.BY_ID[concept]["name"].lower()
    if friend:
        return (f"Ab {friend} ko {name} samjhao, apne shabdon mein, jaise tum teacher ho." if lang != "en" else
                f"Now explain {name} to {friend}, in your own words, as if you were the teacher.")
    return (f"Ab tum mujhe {name} apne shabdon mein samjhao. Jaise kisi dost ko samjhaate." if lang != "en" else
            f"Can you explain {name} to me in your own words, as if you were teaching a friend?")


def evaluate(db: DB, student_id: str, concept: str, text: str, listener_id: str | None = None, lang: str = "en") -> dict:
    store.ensure(db)
    if concept not in IDEAS:
        raise KeyError(concept)
    low = f" {text.lower()} "
    hit, missing = [], []
    for idea, words in IDEAS[concept]:
        (hit if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", low) for w in words) else missing).append(idea)
    wrong = [w for w in WRONG.get(concept, []) if w in low]
    score = max(0.0, len(hit) / len(IDEAS[concept]) - 0.34 * len(wrong))
    if len(text.split()) < 5:
        score = min(score, 0.34)                        # one-word "explanations" are not explanations
    feedback, source = "", "rubric"
    if llm.available("verifier") and len(text.split()) >= 5:
        try:
            out = llm.ask("verifier", "You judge whether a school student's own-words explanation shows real understanding of a maths "
                          "idea (not memorised words). Be kind and concrete. Hindi or Hinglish answers are fine.",
                          json.dumps({"concept": curriculum.BY_ID[concept]["name"], "key_ideas": [i for i, _ in IDEAS[concept]],
                                      "explanation": text, "reply_language": "Hinglish" if lang != "en" else "English"}, ensure_ascii=False),
                          llm.obj(understands=llm.enum("yes", "partly", "no"), feedback=llm.STR), max_tokens=500)
            score = (score + {"yes": 1.0, "partly": 0.6, "no": 0.2}[out["understands"]]) / 2
            feedback, source = out["feedback"], "rubric+model"
        except Exception:
            pass
    if not feedback:
        if score >= 0.67:
            feedback = "That shows real understanding." if lang == "en" else "Yeh asli samajh dikhata hai."
        elif missing:
            feedback = (f"Good start. You did not yet say: {missing[0]}." if lang == "en" else f"Achhi shuruaat. Abhi yeh nahi bola: {missing[0]}.")
        if wrong:
            feedback += (" Careful: '" + wrong[0] + "' is not right." if lang == "en" else " Dhyaan do: '" + wrong[0] + "' sahi nahi hai.")
    db.x("INSERT INTO core_teachback(student_id, concept_id, ts, text, score, ideas_hit, ideas_missing, misconceptions, listener_id, feedback, source) "
         "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (student_id, concept, time.time(), text, score, json.dumps(hit), json.dumps(missing),
                                            json.dumps(wrong), listener_id, feedback, source))
    from . import events
    events.on_teachback(db, student_id, concept, score)
    return {"concept_id": concept, "score": round(score, 2), "understands": "yes" if score >= 0.67 else "partly" if score >= 0.34 else "not yet",
            "ideas_hit": hit, "ideas_missing": missing, "misconception_phrases": wrong, "feedback": feedback.strip(), "source": source}


def history(db: DB, student_id: str | None = None, listener_id: str | None = None) -> list[dict]:
    store.ensure(db)
    sql, args = "SELECT * FROM core_teachback WHERE 1=1", []
    if student_id:
        sql += " AND student_id=?"
        args.append(student_id)
    if listener_id:
        sql += " AND listener_id=?"
        args.append(listener_id)
    out = db.q(sql + " ORDER BY id DESC LIMIT 50", args)
    for r in out:
        for k in ("ideas_hit", "ideas_missing", "misconceptions"):
            r[k] = json.loads(r[k])
    return out
