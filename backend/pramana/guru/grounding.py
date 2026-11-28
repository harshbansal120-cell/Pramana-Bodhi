"""Evidence lane for Guru: textbook statements carry a verified quote; everything else is labelled.

When a teacher uploads a chapter (for example an NCERT PDF) it is parsed by the normal Pramana
ingestion into page units. When Guru teaches a concept it looks for a passage in those units
and quotes one sentence of it. The quote is passed through the same quote-lock check as the
tutor (`pramana.grounding.locate_quote`): if it is not found in the cited unit, it is dropped.

Search is lexical here so it works with no embedding model and no network; if the hybrid index
is available it is tried first.
"""
from __future__ import annotations

import json
import re

from ..db import DB
from ..grounding import locate_quote
from ..service import unit_view
from .curriculum import BY_ID

KEYWORDS: dict[str, list[str]] = {
    "m-arith": ["multiply", "product", "whole number"],
    "m-frac-concept": ["fraction", "numerator", "denominator", "equal parts"],
    "m-frac-equiv": ["equivalent fraction", "equivalent", "same value"],
    "m-frac-add": ["like fractions", "unlike fractions", "addition of fractions", "add", "sum", "denominator"],
    "m-frac-mul": ["multiplication of fractions", "product of", "multiply", "of a fraction"],
    "m-frac-div": ["division of fractions", "reciprocal", "divide"],
    "m-pct": ["per cent", "percent", "percentage", "out of hundred", "%"],
    "m-pct-change": ["profit", "loss", "cost price", "selling price", "increase", "discount"],
    "m-lin-eq": ["equation", "variable", "both sides", "transpos", "solve"],
    "m-word": ["equation", "number", "solve", "find the number"],
}

SOURCES_KEY = "guru:sources"


def guru_sources(db: DB) -> list[str]:
    return db.get_kv(SOURCES_KEY, []) or []


def attach_source(db: DB, source_id: str, concept_ids: list[str] | None = None) -> None:
    ids = guru_sources(db)
    if source_id not in ids:
        ids.append(source_id)
    db.set_kv(SOURCES_KEY, ids)
    if concept_ids:
        db.set_kv(f"guru:source_concepts:{source_id}", concept_ids)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n{2,}", text.replace("\r", ""))
    return [re.sub(r"\s+", " ", p).strip() for p in parts if 40 <= len(p.strip()) <= 320]


def passage(db: DB, concept_id: str, index=None) -> dict | None:
    """Best textbook sentence for a concept from the teacher's sources, with a verified quote, or None."""
    sources = guru_sources(db)
    if not sources:
        return None
    words = KEYWORDS.get(concept_id, []) + [BY_ID[concept_id]["name"].lower()]
    marks = ",".join("?" * len(sources))
    rows = db.q(f"SELECT id, text FROM units WHERE source_id IN ({marks}) AND kind='text'", sources)
    best, best_score = None, 0.0
    for r in rows:
        for s in _sentences(r["text"]):
            low = s.lower()
            score = sum(2.0 if " " in w else 1.0 for w in words if w in low)
            if re.search(r"\d", s):
                score += 0.3                        # sentences with a worked number teach better
            if score > best_score:
                best, best_score = (r["id"], s), score
    if not best or best_score < 2.0:
        return None
    uid, quote = best
    view = unit_view(db, uid, False)
    if not view or not locate_quote(quote, view["text"]):
        return None                                 # quote-lock: never show a quote we cannot find again
    return {"lane": "textbook", "quote": quote, "unit": view, "label": view["label"]}


def lanes(textbook: dict | None, illustrative: str | None, question: str | None, lang: str) -> list[dict]:
    """Assemble the reply as labelled lanes the UI shows differently."""
    hi = lang in ("hi", "hinglish")
    out = []
    if textbook:
        out.append({"lane": "textbook", "text": textbook["quote"], "citation": {"unit": textbook["unit"], "quote": textbook["quote"]},
                    "label": ("Aapki kitaab se" if hi else "From your textbook") + f" · {textbook['label']}"})
    if illustrative:
        out.append({"lane": "illustrative", "text": illustrative,
                    "label": "Udaharan (kitaab se nahi)" if hi else "Illustrative example · not from the textbook"})
    if question:
        out.append({"lane": "question", "text": question, "label": "Guru ka sawaal" if hi else "Guru asks"})
    return out


def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False)
