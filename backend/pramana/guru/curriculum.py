"""The Guru maths curriculum: Class 7-9 fractions, percentages and linear equations.

Concept ids are prefixed `m-` so they never collide with concepts ingested from a course.
The graph feeds the same `LearnerModel` (prerequisite-aware BKT with forgetting) that the
rest of Pramana uses, so mastery, root-cause tracing and scheduling all work unchanged.
"""
from __future__ import annotations

from ..learner import Graph

CONCEPTS: list[dict] = [
    {"id": "m-arith", "name": "Whole-number arithmetic", "topic": "Foundations", "grade": 6,
     "ncert": "Class 6, Ch 2 Whole Numbers",
     "summary": "Adding, subtracting, multiplying and dividing whole numbers."},
    {"id": "m-frac-concept", "name": "What a fraction means", "topic": "Fractions", "grade": 6,
     "ncert": "Class 6, Ch 7 Fractions",
     "summary": "A fraction a/b means a parts out of b equal parts of one whole."},
    {"id": "m-frac-equiv", "name": "Equivalent fractions and common denominators", "topic": "Fractions", "grade": 6,
     "ncert": "Class 6, Ch 7 Fractions",
     "summary": "Multiplying top and bottom by the same number gives the same amount: 1/2 = 2/4 = 3/6."},
    {"id": "m-frac-add", "name": "Adding and subtracting fractions", "topic": "Fractions", "grade": 7,
     "ncert": "Class 7, Ch 2 Fractions and Decimals",
     "summary": "Make the denominators equal first, then add the numerators; the denominator stays."},
    {"id": "m-frac-mul", "name": "Multiplying fractions", "topic": "Fractions", "grade": 7,
     "ncert": "Class 7, Ch 2 Fractions and Decimals",
     "summary": "Multiply numerator by numerator and denominator by denominator."},
    {"id": "m-frac-div", "name": "Dividing fractions", "topic": "Fractions", "grade": 7,
     "ncert": "Class 7, Ch 2 Fractions and Decimals",
     "summary": "Dividing by a fraction is multiplying by its reciprocal."},
    {"id": "m-pct", "name": "Percentage of a quantity", "topic": "Percentages", "grade": 7,
     "ncert": "Class 7, Ch 8 Comparing Quantities",
     "summary": "p% of N means p hundredths of N: N x p / 100."},
    {"id": "m-pct-change", "name": "Percentage increase, decrease, profit and loss", "topic": "Percentages", "grade": 8,
     "ncert": "Class 8, Ch 8 Comparing Quantities",
     "summary": "Change as a percentage of the ORIGINAL amount; profit % is on the cost price."},
    {"id": "m-lin-eq", "name": "Solving linear equations in one variable", "topic": "Linear equations", "grade": 8,
     "ncert": "Class 8, Ch 2 Linear Equations in One Variable",
     "summary": "Do the same operation to both sides to isolate x; moving a term across changes its sign."},
    {"id": "m-word", "name": "Word problems with linear equations", "topic": "Linear equations", "grade": 8,
     "ncert": "Class 8, Ch 2 Linear Equations in One Variable",
     "summary": "Name the unknown, write the equation from the story, solve and check."},
]

PREREQS: dict[str, list[str]] = {
    "m-frac-concept": ["m-arith"],
    "m-frac-equiv": ["m-frac-concept"],
    "m-frac-add": ["m-frac-equiv"],
    "m-frac-mul": ["m-frac-concept"],
    "m-frac-div": ["m-frac-mul"],
    "m-pct": ["m-frac-mul"],
    "m-pct-change": ["m-pct"],
    "m-lin-eq": ["m-arith", "m-frac-add"],
    "m-word": ["m-lin-eq", "m-pct"],
}

BY_ID = {c["id"]: c for c in CONCEPTS}

# Words a student might use to ask for a topic, in English, Hindi and Hinglish.
TOPIC_WORDS: dict[str, list[str]] = {
    "m-frac-add": ["add fraction", "adding fraction", "fraction add", "fractions jodna", "jod", "fractions", "fraction",
                   "bhinn", "भिन्न", "fractions samjhao", "फ्रेक्शन", "फ्रैक्शन", "फ्रेक्शंस", "फ्रैक्शंस", "फ्रेक्शन्स"],
    "m-frac-equiv": ["equivalent", "common denominator", "इक्विवेलेंट", "samaan bhinn"],
    "m-frac-mul": ["multiply fraction", "fraction multiplication", "multiplying fraction", "guna", "multiplication",
                   "गुणा", "मल्टीप्लिकेशन", "मल्टीप्लाई"],
    "m-frac-div": ["divide fraction", "division of fraction", "dividing fraction", "bhag", "division", "divide",
                   "डिवीजन", "डिविजन", "डिवाइड", "भाग"],
    "m-pct": ["percent", "percentage", "pratishat", "प्रतिशत", "%", "परसेंटेज", "पर्सेंटेज", "परसेंट"],
    "m-pct-change": ["profit", "loss", "discount", "increase", "decrease", "munafa", "nuksan",
                     "प्रॉफिट", "प्रोफिट", "लॉस", "मुनाफा", "नुकसान", "डिस्काउंट"],
    "m-lin-eq": ["equation", "linear", "solve for x", "x nikalo", "samikaran", "समीकरण", "इक्वेशन"],
    "m-word": ["word problem", "story sum", "sawal", "वर्ड प्रॉब्लम"],
}

# Negation near a topic word ("fractions nahi", "not fractions", "फ्रेक्शंस नहीं") means "not this one".
_NEG_AFTER = ("nahi", "nahin", "nai", "नहीं", "नही", "mat", "मत", "na ", "no ")
_NEG_BEFORE = (" not ", " no ", "don't", "dont ", "instead of", " na ", " nahi ", "नहीं ", "बजाय")


def graph() -> Graph:
    return Graph([c["id"] for c in CONCEPTS], PREREQS, {c["id"]: c["topic"] for c in CONCEPTS})


def match_topic(text: str) -> str | None:
    """Pick the concept a student asked for ("Guruji, mujhe fractions samjhao" -> fraction addition).

    Every topic word is located; overlapping shorter matches give way to longer ones ("divide fraction" beats
    "fraction"); a negated mention is dropped; of what remains, the last-mentioned topic wins, because a
    correction comes last: "fractions nahi, mujhe division sikhao" -> dividing fractions.
    """
    low = text.lower()
    hits: list[tuple[int, int, str]] = []
    for cid, words in TOPIC_WORDS.items():
        for w in words:
            start = low.find(w)
            while start != -1:
                hits.append((start, start + len(w), cid))
                start = low.find(w, start + 1)
    hits.sort(key=lambda h: (-(h[1] - h[0]), h[0]))
    kept: list[tuple[int, int, str]] = []
    for h in hits:
        if all(h[1] <= k[0] or h[0] >= k[1] for k in kept):
            kept.append(h)
    kept.sort()
    negated: set[int] = set()
    bound_negs: set[int] = set()            # positions of negation words already attached to the topic before them
    for i, h in enumerate(kept):
        tail = low[h[1]:h[1] + 10]
        lead = len(tail) - len(tail.lstrip(" ,."))
        if any(tail[lead:].startswith(n) for n in _NEG_AFTER):   # Hindi order: "fractions nahi"
            negated.add(i)
            bound_negs.add(h[1] + lead)
    for i, h in enumerate(kept):                                 # English order: "not fractions"
        lo = max(0, h[0] - 16)
        window = " " + low[lo:h[0]]
        for n in _NEG_BEFORE:
            at = window.find(n)
            if at != -1 and lo + at - 1 + (len(n) - len(n.lstrip())) not in bound_negs:
                negated.add(i)
    live = [h for i, h in enumerate(kept) if i not in negated]
    if not live:
        return None
    return max(live, key=lambda h: h[0])[2]
