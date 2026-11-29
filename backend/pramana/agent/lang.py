"""Which language and script did the person just use? Decided per utterance, so Guru answers in kind.

Covers the Indian languages that Gnani (Prisma / Timbre) and Gemini Live handle:

    en        English                      hinglish  Hindi or a mix, in Roman script ("mujhe fractions samjhao")
    hi        Hindi (Devanagari)           mr        Marathi (Devanagari, told apart by common Marathi words)
    bn        Bengali                      ta        Tamil
    te        Telugu                       kn        Kannada
    ml        Malayalam                    gu        Gujarati
    pa        Punjabi (Gurmukhi)           or        Odia

Speech recognisers write English words in local scripts and Hindi words in Roman script, so script decides first,
then common function words.
"""
from __future__ import annotations

import re

SCRIPTS = (("ta", r"[஀-௿]"), ("te", r"[ఀ-౿]"), ("kn", r"[ಀ-೿]"), ("ml", r"[ഀ-ൿ]"),
           ("bn", r"[ঀ-৿]"), ("gu", r"[઀-૿]"), ("pa", r"[਀-੿]"), ("or", r"[଀-୿]"),
           ("hi", r"[ऀ-ॿ]"))
MARATHI = re.compile(r"(आहे|आहेत|आहोत|मी |माझ|तुम्ही|नाही|काय |कसं|करतो|करते|शिक|सांग|पाहिजे|होय|नको|मला|आम्ही|बाबा|आई)")
HINDI_ROMAN = re.compile(r"\b(main|namaste|namaskar|aap|aapka|aapki|mujhe|mera|meri|mere|kya|kaise|kaisa|kaisi|hai|hain|nahi|nahin|samjhao|sikhao|batao|bataiye|"
                         r"kitna|kitne|kyun|aur|yeh|ye|woh|wo|beta|beti|bachcha|padhai|chal|raha|rahi|rahe|ki|ka|ke|ko|se|"
                         r"mein|bhi|toh|abhi|accha|achha|theek|thik|haan|ji|dijiye|karo|kijiye|chahiye|bolo|suno|jodo|bata|"
                         r"boliye|sunao|awaaz|wala|wali|kaun|kab|kar|hata|bachche|batana|dikhao|kal|aaj|hoon|hun|tha|thi)\b", re.I)

NAMES = {"en": "English", "hinglish": "Hinglish", "hi": "हिन्दी", "mr": "मराठी", "bn": "বাংলা", "ta": "தமிழ்", "te": "తెలుగు",
         "kn": "ಕನ್ನಡ", "ml": "മലയാളം", "gu": "ગુજરાતી", "pa": "ਪੰਜਾਬੀ", "or": "ଓଡ଼ିଆ"}
ENGLISH_NAMES = {"en": "English", "hinglish": "Hinglish", "hi": "Hindi", "mr": "Marathi", "bn": "Bengali", "ta": "Tamil", "te": "Telugu",
                 "kn": "Kannada", "ml": "Malayalam", "gu": "Gujarati", "pa": "Punjabi", "or": "Odia"}
BCP = {"en": "en-IN", "hinglish": "hi-IN", "hi": "hi-IN", "mr": "mr-IN", "bn": "bn-IN", "ta": "ta-IN", "te": "te-IN",
       "kn": "kn-IN", "ml": "ml-IN", "gu": "gu-IN", "pa": "pa-IN", "or": "or-IN"}
ALL = tuple(NAMES)
OTHER = ("mr", "bn", "ta", "te", "kn", "ml", "gu", "pa", "or")     # neither English nor Hindi/Hinglish
# Spoken language names, so "Tamil mein baat karo" / "speak in Telugu" can switch the conversation
SPOKEN_NAMES = {"en": r"english|angrezi|इंग्लिश|अंग्रेज़ी", "hi": r"hindi|हिंदी|हिन्दी", "mr": r"marathi|मराठी", "bn": r"bengali|bangla|বাংলা",
                "ta": r"tamil|தமிழ்", "te": r"telugu|తెలుగు", "kn": r"kannada|ಕನ್ನಡ", "ml": r"malayalam|മലയാളം",
                "gu": r"gujarati|ગુજરાતી", "pa": r"punjabi|ਪੰਜਾਬੀ", "or": r"odia|oriya|ଓଡ଼ିଆ"}


def detect(text: str) -> str | None:
    """Language code for this utterance, or None if there is too little to tell (a bare number, "ok")."""
    t = (text or "").strip()
    if not t:
        return None
    for code, pat in SCRIPTS:
        if len(re.findall(pat, t)) >= 2:
            if code == "hi" and MARATHI.search(t + " "):
                return "mr"
            return code
    words = re.findall(r"[A-Za-z]+", t)
    if not words:
        return None
    hindi = len(HINDI_ROMAN.findall(t))
    if hindi >= 2 or (hindi >= 1 and len(words) <= 4):
        return "hinglish"
    return "en" if len(words) >= 2 else None


def asked_language(text: str) -> str | None:
    """'Tamil mein baat karo', 'speak in Telugu', 'मराठीत बोला' -> the language they asked for."""
    low = (text or "").lower()
    if not re.search(r"mein|me |में|in |speak|talk|bolo|boliye|baat|language|bhasha|भाषा|त बोला|ல் பேசு|లో మాట్లాడ|ನಲ್ಲಿ|ൽ|માં|ਵਿੱਚ|তে", low):
        return None
    for code, pat in SPOKEN_NAMES.items():
        if re.search(pat, low):
            return code
    return None


def reply_code(detected: str | None, fallback: str = "en") -> str:
    return detected if detected in ALL else fallback
