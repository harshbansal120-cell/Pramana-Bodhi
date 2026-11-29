"""Turn on-screen maths text into words a TTS voice should say.

Gnani's Timbre docs recommend writing numbers, currency and dates as spoken words. Guru's replies are full
of "3/4", "25%", "₹200", "7 × 8" and "x = 5", and a voice reading "3/4" as a date or "x" as a letter would
confuse a child, so every reply is verbalised before synthesis:

    en         3/4 -> "three by four"     25% -> "twenty five percent"     ₹200 -> "two hundred rupees"
    hinglish   3/4 -> "teen bata chaar"   25% -> "pachchees percent"       ₹200 -> "do sau rupaye"

Indian grouping is used (lakh, crore). Text in Devanagari keeps its digits; Timbre reads those natively.
"""
from __future__ import annotations

import re

from ..guru.spoken import _HI

_EN_UNITS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
             "sixteen seventeen eighteen nineteen").split()
_EN_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
_HI_WORDS = list(_HI)
_HI_WORDS[25] = "pachchees"          # the spelling a Hindi voice reads most naturally
_HI_WORDS[60] = "saath"
_HI_WORDS[4] = "chaar"


def _en_below_100(n: int) -> str:
    if n < 20:
        return _EN_UNITS[n]
    t, u = divmod(n, 10)
    return _EN_TENS[t] + (f" {_EN_UNITS[u]}" if u else "")


def _below_1000(n: int, hi: bool) -> str:
    h, rest = divmod(n, 100)
    small = (lambda k: _HI_WORDS[k]) if hi else _en_below_100
    parts = []
    if h:
        parts.append(f"{small(h)} {'sau' if hi else 'hundred'}")
    if rest or not h:
        parts.append(small(rest))
    return " ".join(parts)


def number_words(n: int, lang: str = "en") -> str:
    """Whole number in words, Indian grouping."""
    hi = lang in ("hi", "hinglish")
    if n < 0:
        return "minus " + number_words(-n, lang)
    if n == 0:
        return "shunya" if hi else "zero"
    out = []
    for size, en, hin in ((10_000_000, "crore", "crore"), (100_000, "lakh", "lakh"), (1000, "thousand", "hazaar")):
        q, n = divmod(n, size)
        if q:
            out.append(f"{number_words(q, lang)} {hin if hi else en}")
    if n:
        out.append(_below_1000(n, hi))
    return " ".join(out)


def _decimal(s: str, lang: str) -> str:
    whole, _, frac = s.partition(".")
    point = " point " + " ".join(number_words(int(d), lang) for d in frac) if frac else ""
    return number_words(int(whole or 0), lang) + point


_TOKEN = re.compile(
    r"(?P<rupee>₹\s?(?P<rv>\d[\d,]*(?:\.\d+)?))"
    r"|(?P<frac>(?<![\d/])(?P<fn>-?\d+)\s?/\s?(?P<fd>\d+)(?![\d/]))"
    r"|(?P<pct>(?P<pv>\d[\d,]*(?:\.\d+)?)\s?%)"
    r"|(?P<num>(?<![\w.])(?P<neg>-)?(?P<nv>\d[\d,]*(?:\.\d+)?))"
)
_SYMBOLS = {
    "en": {"×": " times ", "÷": " divided by ", "=": " equals ", "+": " plus ", "−": " minus "},
    "hinglish": {"×": " guna ", "÷": " bhaag ", "=": " barabar ", "+": " plus ", "−": " minus "},
}


def verbalize(text: str, lang: str = "en") -> str:
    """Spoken form of a reply. Leaves Devanagari text's digits alone."""
    if re.search(r"[ऀ-ॿ]", text) and lang == "hi":
        return text.replace("₹", "रुपये ")
    hi = lang in ("hi", "hinglish")
    rupee, by = ("rupaye", "bata") if hi else ("rupees", "by")

    def sub(m: re.Match) -> str:
        if m.group("rupee"):
            return f"{_decimal(m.group('rv').replace(',', ''), lang)} {rupee}"
        if m.group("frac"):
            return f"{number_words(int(m.group('fn')), lang)} {by} {number_words(int(m.group('fd')), lang)}"
        if m.group("pct"):
            return f"{_decimal(m.group('pv').replace(',', ''), lang)} percent"
        words = _decimal(m.group("nv").replace(",", ""), lang)
        return ("minus " + words) if m.group("neg") else words

    out = _TOKEN.sub(sub, text)
    for sym, word in _SYMBOLS["hinglish" if hi else "en"].items():
        out = out.replace(sym, word)
    return re.sub(r"\s{2,}", " ", out).strip()
