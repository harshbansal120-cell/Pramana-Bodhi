"""Multilingual concept preservation: switch language mid-lesson without losing the maths.

A student can ask in Hinglish, hear the explanation in Hindi, see the mathematical terms in
English, and switch to Tamil, Bengali, Marathi or Telugu, and the lesson carries on: the concept,
the open problem, its computed key and the diagnosis state live in the session, never in the
language of the last message.

Two locks protect meaning across a switch:

    number lock   a translation may change words but never numbers (same check as Guru's polish)
    term lock     when the student wants English terms, every glossary term in the source must
                  appear, in English, in the translation

Without a model configured, Guru keeps teaching in English or Hinglish and shows the glossary in
the chosen language, so terminology is still preserved.
"""
from __future__ import annotations

import logging

import re

from .. import config, llm
from ..keys import missing as _missing

LANGS = {"en": "English", "hinglish": "Hinglish", "hi": "Hindi", "ta": "Tamil", "bn": "Bengali", "mr": "Marathi", "te": "Telugu",
         "kn": "Kannada", "ml": "Malayalam", "gu": "Gujarati", "pa": "Punjabi", "or": "Odia"}
TTS = {"en": "en-IN", "hinglish": "hi-IN", "hi": "hi-IN", "ta": "ta-IN", "bn": "bn-IN", "mr": "mr-IN", "te": "te-IN",
       "kn": "kn-IN", "ml": "ml-IN", "gu": "gu-IN", "pa": "pa-IN", "or": "or-IN"}

# english term -> {lang: term}; hinglish is the Roman-script term a Hindi-speaking class would use
GLOSSARY: dict[str, dict[str, str]] = {
    "fraction": {"hinglish": "bhinn", "hi": "भिन्न", "mr": "अपूर्णांक", "bn": "ভগ্নাংশ", "ta": "பின்னம்", "te": "భిన్నం"},
    "numerator": {"hinglish": "ansh", "hi": "अंश", "mr": "अंश", "bn": "লব", "ta": "தொகுதி", "te": "లవం"},
    "denominator": {"hinglish": "har", "hi": "हर", "mr": "छेद", "bn": "হর", "ta": "பகுதி", "te": "హారం"},
    "equivalent fractions": {"hinglish": "tulya bhinn", "hi": "तुल्य भिन्न", "mr": "सममूल्य अपूर्णांक", "bn": "সমতুল ভগ্নাংশ",
                             "ta": "சமான பின்னங்கள்", "te": "సమాన భిన్నాలు"},
    "common denominator": {"hinglish": "samaan har", "hi": "समान हर", "mr": "सामाईक छेद", "bn": "সাধারণ হর", "ta": "பொது பகுதி",
                           "te": "సామాన్య హారం"},
    "reciprocal": {"hinglish": "vyutkram", "hi": "व्युत्क्रम", "mr": "व्यस्त", "bn": "অন্যোন্যক", "ta": "தலைகீழி", "te": "వ్యుత్క్రమం"},
    "percentage": {"hinglish": "pratishat", "hi": "प्रतिशत", "mr": "टक्केवारी", "bn": "শতাংশ", "ta": "சதவீதம்", "te": "శాతం"},
    "percent": {"hinglish": "pratishat", "hi": "प्रतिशत", "mr": "टक्के", "bn": "শতাংশ", "ta": "சதவீதம்", "te": "శాతం"},
    "profit": {"hinglish": "laabh / munafa", "hi": "लाभ", "mr": "नफा", "bn": "লাভ", "ta": "இலாபம்", "te": "లాభం"},
    "loss": {"hinglish": "haani / nuksan", "hi": "हानि", "mr": "तोटा", "bn": "ক্ষতি", "ta": "நட்டம்", "te": "నష్టం"},
    "cost price": {"hinglish": "kray mulya", "hi": "क्रय मूल्य", "mr": "खरेदी किंमत", "bn": "ক্রয়মূল্য", "ta": "அடக்க விலை", "te": "కొన్న వెల"},
    "selling price": {"hinglish": "vikray mulya", "hi": "विक्रय मूल्य", "mr": "विक्री किंमत", "bn": "বিক্রয়মূল্য", "ta": "விற்பனை விலை",
                      "te": "అమ్మిన వెల"},
    "discount": {"hinglish": "chhoot", "hi": "छूट", "mr": "सूट", "bn": "ছাড়", "ta": "தள்ளுபடி", "te": "తగ్గింపు"},
    "equation": {"hinglish": "samikaran", "hi": "समीकरण", "mr": "समीकरण", "bn": "সমীকরণ", "ta": "சமன்பாடு", "te": "సమీకరణం"},
    "variable": {"hinglish": "char", "hi": "चर", "mr": "चल", "bn": "চলক", "ta": "மாறி", "te": "చరరాశి"},
    "both sides": {"hinglish": "dono paksh", "hi": "दोनों पक्ष", "mr": "दोन्ही बाजू", "bn": "উভয় পক্ষ", "ta": "இருபுறமும்", "te": "రెండు వైపులా"},
    "multiply": {"hinglish": "guna", "hi": "गुणा", "mr": "गुणाकार", "bn": "গুণ", "ta": "பெருக்கல்", "te": "గుణకారం"},
    "divide": {"hinglish": "bhaag", "hi": "भाग", "mr": "भागाकार", "bn": "ভাগ", "ta": "வகுத்தல்", "te": "భాగహారం"},
    "add": {"hinglish": "jod", "hi": "जोड़", "mr": "बेरीज", "bn": "যোগ", "ta": "கூட்டல்", "te": "కూడిక"},
    "subtract": {"hinglish": "ghatana", "hi": "घटाना", "mr": "वजाबाकी", "bn": "বিয়োগ", "ta": "கழித்தல்", "te": "తీసివేత"},
    "ratio": {"hinglish": "anupaat", "hi": "अनुपात", "mr": "गुणोत्तर", "bn": "অনুপাত", "ta": "விகிதம்", "te": "నిష్పత్తి"},
}
# Hinglish words in Guru's own phrasebook that stand for a glossary term
_ALIASES = {"bhaag": "divide", "guna": "multiply", "jodo": "add", "ghatao": "subtract", "munafa": "profit", "pratishat": "percentage",
            "denominator": "denominator", "numerator": "numerator"}
NUM = re.compile(r"\d+(?:\.\d+)?(?:/\d+)?")


def terms_in(text: str) -> list[str]:
    low = text.lower()
    found = []
    for en in sorted(GLOSSARY, key=len, reverse=True):
        if re.search(rf"\b{re.escape(en)}s?\b", low) and not any(en in f for f in found):
            found.append(en)
    for alias, en in _ALIASES.items():
        if re.search(rf"\b{alias}", low) and en not in found:
            found.append(en)
    return found


def glossary_for(text: str, lang: str) -> list[dict]:
    return [{"en": en, "native": GLOSSARY[en].get(lang if lang != "en" else "hi", en), "hinglish": GLOSSARY[en]["hinglish"]}
            for en in terms_in(text)]


def number_lock(src: str, out: str) -> bool:
    return sorted(NUM.findall(src)) == sorted(NUM.findall(out))


def term_lock(src: str, out: str) -> bool:
    low = out.lower()
    return all(en in low for en in terms_in(src) if en in src.lower())


def translate(text: str, lang: str, terms: str = "en", role: str = "agent", timeout: float | None = None) -> dict:
    """Render `text` in `lang`. Returns {text, translated, reason}. Falls back to the source text.

    Translations are short spoken replies inside a live conversation, so they use the fast voice-brain model and the
    same short timeout as understanding (seen live: the heavier "bulk" model, when overloaded, held a turn for 63 s)."""
    timeout = config.AGENT_TIMEOUT_S if timeout is None else timeout
    if lang in ("en", "hinglish") or not text.strip():
        return {"text": text, "translated": False, "reason": "source language"}
    if not llm.available(role):
        return {"text": text, "translated": False,
                "reason": _missing("Translation into this language", "GEMINI_API_KEY (or ANTHROPIC_API_KEY)") + " The glossary is shown instead."}
    keep = [en for en in terms_in(text) if en in text.lower()] if terms == "en" else []
    try:
        out = llm.ask(role,
                      "You translate a maths teacher's spoken message for Indian school children. Keep every number, fraction and "
                      "symbol exactly as written. Do not add or remove steps. "
                      + (f"Keep these mathematical terms in English, in Latin script: {', '.join(keep)}." if keep else
                         "Use the standard school textbook terms of the target language."),
                      f"Target language: {LANGS[lang]}\n\nMessage:\n{text}", llm.obj(text=llm.STR), max_tokens=900, cache=True,
                      timeout=timeout)["text"]
    except Exception as e:                       # network or provider failure: never lose the lesson over a translation
        logging.getLogger("pramana.lingua").warning("translation to %s failed (%s); showing the original", lang, str(e)[:160])
        return {"text": text, "translated": False, "reason": f"translation failed: {e}"}
    if not number_lock(text, out):
        logging.getLogger("pramana.lingua").warning("translation to %s changed a number; rejected", lang)
        return {"text": text, "translated": False, "reason": "translation changed a number, so it was rejected"}
    if keep and not term_lock(text, out):
        return {"text": text, "translated": False, "reason": "translation dropped an English term, so it was rejected"}
    return {"text": out, "translated": True, "reason": None}


def engine_lang(lang: str) -> str:
    """Guru's own phrasebook speaks English or Hinglish; Hindi-family requests use Hinglish underneath."""
    return "hinglish" if lang in ("hinglish", "hi") else "en"
