"""Which language and script did the person just use? Decided per utterance, so Guru answers in kind.

    en        English
    hinglish  Hindi (or a Hindi-English mix) written in Roman script: "mujhe fractions samjhao"
    hi        Hindi in Devanagari: "मुझे फ्रैक्शन समझाओ" (Marathi in Devanagari also lands here)
    ta bn te  Tamil, Bengali, Telugu by script

Speech recognisers often write English words in Devanagari (फ्रेक्शंस) and Hindi words in Roman script, so the
decision weighs script first, then common Hindi function words.
"""
from __future__ import annotations

import re

SCRIPTS = (("ta", r"[஀-௿]"), ("bn", r"[ঀ-৿]"), ("te", r"[ఀ-౿]"), ("hi", r"[ऀ-ॿ]"))
HINDI_ROMAN = re.compile(r"\b(mujhe|mera|meri|mere|kya|kaise|kaisa|kaisi|hai|hain|nahi|nahin|samjhao|sikhao|batao|bataiye|"
                         r"kitna|kitne|kyun|aur|yeh|ye|woh|wo|beta|beti|bachcha|padhai|chal|raha|rahi|rahe|ki|ka|ke|ko|se|"
                         r"mein|bhi|toh|abhi|accha|achha|theek|thik|haan|ji|dijiye|karo|kijiye|chahiye|bolo|suno|jodo|bata|"
                         r"boliye|sunao|awaaz|wala|wali|kaun|kab|kar|hata|bachche|batana|dikhao|kal|aaj|hoon|hun|tha|thi)\b", re.I)


def detect(text: str) -> str | None:
    """Language code for this utterance, or None if there is too little to tell (a bare number, "ok")."""
    t = (text or "").strip()
    if not t:
        return None
    for code, pat in SCRIPTS:
        n = len(re.findall(pat, t))
        if n >= 2:
            return code
    words = re.findall(r"[A-Za-z]+", t)
    if not words:
        return None
    hindi = len(HINDI_ROMAN.findall(t))
    if hindi >= 2 or (hindi >= 1 and len(words) <= 4):
        return "hinglish"
    return "en" if len(words) >= 2 else None


def reply_code(detected: str | None, fallback: str = "en") -> str:
    """The brain's reply_language for a detected code ("hi" stays Devanagari, Indic scripts get translated)."""
    return detected if detected in ("en", "hinglish", "hi") else fallback
