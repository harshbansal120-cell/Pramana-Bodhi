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
                   "bhinn", "भिन्न", "fractions samjhao"],
    "m-frac-mul": ["multiply fraction", "fraction multiplication", "guna"],
    "m-frac-div": ["divide fraction", "division of fraction", "bhag"],
    "m-pct": ["percent", "percentage", "pratishat", "प्रतिशत", "%"],
    "m-pct-change": ["profit", "loss", "discount", "increase", "decrease", "munafa", "nuksan"],
    "m-lin-eq": ["equation", "linear", "solve for x", "x nikalo", "samikaran", "समीकरण"],
    "m-word": ["word problem", "story sum", "sawal"],
}


def graph() -> Graph:
    return Graph([c["id"] for c in CONCEPTS], PREREQS, {c["id"]: c["topic"] for c in CONCEPTS})


def match_topic(text: str) -> str | None:
    """Pick the concept a student asked for ("Guruji, mujhe fractions samjhao" -> fraction addition)."""
    low = text.lower()
    best, best_len = None, 0
    for cid, words in TOPIC_WORDS.items():
        for w in words:
            if w in low and len(w) > best_len:
                best, best_len = cid, len(w)
    return best
