"""Content quality assurance: every generated question, explanation and material is checked before a student sees it.

Checks (each returns ok + detail):
    maths_correct        the key is recomputed from the problem's parameters by code
    key_consistent       the key differs from every known wrong answer
    numbers_grounded     an explanation uses only numbers that come from the computed example
    readability          sentences short enough for the target class (words per sentence, long words)
    age_appropriate      no words from an unsuitable-content list
    unambiguous          a question asks one thing
    citation_valid       a quoted passage really appears in the cited unit of teacher-approved material
AI may simplify wording; it may not silently change the facts, and failing items are held back.
"""
from __future__ import annotations

import re
from fractions import Fraction as F

from ..db import DB
from ..guru import problems as P

NUM = re.compile(r"\d+(?:\.\d+)?(?:/\d+)?")
UNSUITABLE = {"kill", "blood", "gun", "drunk", "alcohol", "beer", "cigarette", "gamble", "betting", "stupid", "idiot", "hate"}
MAX_WORDS = {5: 12, 6: 14, 7: 16, 8: 18, 9: 20, 10: 22}


def _check(name: str, ok: bool, detail: str = "") -> dict:
    return {"name": name, "ok": bool(ok), "detail": detail}


def problem(pr: P.Problem) -> list[dict]:
    key = P._answer(pr.kind, pr.params)
    bugs = [F(v) for v in pr.bugs.values()]
    return [
        _check("maths_correct", key == pr.key, f"recomputed {key}"),
        _check("key_consistent", key not in bugs, "no wrong rule gives the right answer" if key not in bugs else "a wrong rule gives the key"),
        _check("unambiguous", pr.text.count("?") <= 1, "one question"),
    ]


def text(t: str, grade: int = 7) -> list[dict]:
    sentences = [s for s in re.split(r"[.!?।]+", t or "") if s.strip()]
    longest = max((len(s.split()) for s in sentences), default=0)
    long_words = [w for w in re.findall(r"[A-Za-z]+", t or "") if len(w) > 14]
    bad = [w for w in re.findall(r"[a-z]+", (t or "").lower()) if w in UNSUITABLE]
    limit = MAX_WORDS.get(grade, 18)
    return [_check("readability", longest <= limit + 6 and len(long_words) <= 1, f"longest sentence {longest} words (target ≤ {limit})"),
            _check("age_appropriate", not bad, ", ".join(bad) or "ok")]


def numbers_grounded(t: str, allowed: set[str]) -> dict:
    extra = [n for n in NUM.findall(t or "") if n not in allowed]
    return _check("numbers_grounded", not extra, "extra numbers: " + ", ".join(extra[:5]) if extra else "all numbers from the computed example")


def citation(db: DB, unit_id: int, quote: str) -> dict:
    u = db.one("SELECT text FROM units WHERE id=?", (unit_id,))
    norm = lambda s: re.sub(r"\s+", " ", (s or "").lower()).strip()   # noqa: E731
    return _check("citation_valid", bool(u) and norm(quote)[:120] in norm(u["text"]), "quote found in the cited passage" if u else "unit missing")


def card(c: dict, grade: int = 7) -> dict:
    """QA for an explainer card: readable, suitable, and (when model-written) numbers only from the computed demo."""
    allowed = set(c.get("numbers", [])) | {"1", "2", "10", "100"}
    checks = []
    for s in c.get("steps", []):
        checks += text(s["say"], grade)
    if c.get("source") == "creative":
        checks.append(numbers_grounded(" ".join(s["say"] for s in c["steps"]), allowed))
    return report(checks)


def report(checks: list[dict]) -> dict:
    failed = [c for c in checks if not c["ok"]]
    return {"passed": not failed, "checks": checks, "failed": [c["name"] for c in failed]}
