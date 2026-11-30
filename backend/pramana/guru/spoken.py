"""Read numbers, fractions and operations out of a spoken answer.

Speech recognition hands us text such as
    "I think it's 25 because 25 divided by 200 is something like"
    "teen bata chaar"            (3/4 in Hinglish)
    "dedh sau"                   (150)
    "x equals fifteen"           (which the recogniser may have heard instead of "fifty")

Everything here is deterministic and returns exact `Fraction`s, so the diagnosis engine can
compare a student's answer with the outputs of known buggy rules without floating-point noise.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from fractions import Fraction
from fractions import Fraction as F_

# --------------------------------------------------------------------------- vocabulary

EN_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
           "eighty": 80, "ninety": 90}
EN_SCALES = {"hundred": 100, "thousand": 1000, "lakh": 100000, "lakhs": 100000}

_HI = ("shunya ek do teen char paanch chhe saat aath nau das gyarah barah terah chaudah pandrah solah satrah atharah "
       "unnis bees ikkis baais teis chaubis pachees chhabbis sattais atthais untees tees ikattis battis tetis chautis "
       "paintis chhattis saintis adtis untalis chalis iktalis bayalis tetalis chavalis paintalis chhiyalis saintalis "
       "adtalis unchas pachaas ikyavan bavan tirpan chauvan pachpan chhappan sattavan atthavan unsath saath iksath "
       "basath tirsath chausath painsath chhiyasath sadsath adsath unhattar sattar ikhattar bahattar tihattar "
       "chauhattar pachhattar chhihattar satattar athattar unasi assi ikyasi bayasi tirasi chaurasi pachasi chhiyasi "
       "sattasi atthasi navasi nabbe ikyanve banve tiranve chauranve pachanve chhiyanve sattanve atthanve ninyanve").split()
HI_NUMBERS = {w: i for i, w in enumerate(_HI)}
HI_NUMBERS.update({"chaar": 4, "panch": 5, "che": 6, "chhah": 6, "athara": 18, "pandra": 15, "pachchis": 25,
                   "pachis": 25, "pacchis": 25, "pachas": 50, "chaalis": 40, "sau": 100, "hazaar": 1000, "hazar": 1000,
                   "unnees": 19, "bis": 20, "tis": 30, "assee": 80})
HI_NUMBERS.pop("saath", None)        # "saath" is far more often "with" than 60
HI_SCALES = {"sau": 100, "hazaar": 1000, "hazar": 1000, "lakh": 100000}

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# Hindi number words in Devanagari, 0-100 (as speech recognisers write them when the student speaks Hindi), with the
# common spelling variants. Without the full list "पंद्रह" was not read at all and "एक सौ बीस" was read as 20.
_DEVA = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस इक्कीस बाईस "
         "तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस "
         "उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन "
         "तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर "
         "सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी बयासी तिरासी "
         "चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे "
         "अट्ठानवे निन्यानवे").split()
_DEVA_VARIANTS = {"पांच": 5, "छः": 6, "छे": 6, "छै": 6, "पन्द्रह": 15, "सत्रा": 17, "अट्ठारह": 18, "उन्नीस": 19, "बाइस": 22,
                  "तेइस": 23, "सत्ताइस": 27, "अट्ठाइस": 28, "उनतिस": 29, "तैतीस": 33, "चौतीस": 34, "पैतीस": 35, "छत्तिस": 36,
                  "पैतालीस": 45, "उनसाठ": 59, "चौसठ": 64, "पैसठ": 65, "उनासी": 79, "निन्यानबे": 99, "इक्यानबे": 91,
                  "सौ": 100, "आधा": Fraction(1, 2), "आधी": Fraction(1, 2)}


def _nfc(w: str) -> str:
    return unicodedata.normalize("NFC", w)


DEVANAGARI_WORDS = {_nfc(w): i for i, w in enumerate(_DEVA)}
DEVANAGARI_WORDS.update({_nfc(w): v for w, v in _DEVA_VARIANTS.items()})
HI_SCALES.update({_nfc(w): v for w, v in {"सौ": 100, "हज़ार": 1000, "हजार": 1000, "लाख": 100000}.items()})

ORDINAL_DENOMS = {"half": 2, "halves": 2, "third": 3, "thirds": 3, "fourth": 4, "fourths": 4, "quarter": 4,
                  "quarters": 4, "fifth": 5, "fifths": 5, "sixth": 6, "sixths": 6, "seventh": 7, "sevenths": 7,
                  "eighth": 8, "eighths": 8, "ninth": 9, "ninths": 9, "tenth": 10, "tenths": 10, "twelfth": 12,
                  "twelfths": 12, "hundredth": 100, "hundredths": 100}

# Hindi fractional words: value, or a modifier applied to the following number.
HI_FRACTIONS = {"aadha": Fraction(1, 2), "adha": Fraction(1, 2), "aadhi": Fraction(1, 2), "paav": Fraction(1, 4),
                "pauna": Fraction(3, 4), "dedh": Fraction(3, 2), "derh": Fraction(3, 2), "dhai": Fraction(5, 2),
                "dhaai": Fraction(5, 2)}
HI_FRACTIONS.update({_nfc(w): v for w, v in {"डेढ़": Fraction(3, 2), "ढाई": Fraction(5, 2), "पाव": Fraction(1, 4),
                                               "पौना": Fraction(3, 4)}.items()})
HI_MODIFIERS = {"sawa": Fraction(1, 4), "saadhe": Fraction(1, 2), "sadhe": Fraction(1, 2), "paune": Fraction(-1, 4)}
HI_MODIFIERS.update({_nfc(w): v for w, v in {"सवा": Fraction(1, 4), "साढ़े": Fraction(1, 2), "पौने": Fraction(-1, 4)}.items()})
# "teen chauthai" = 3/4, "do tihai" = 2/3: Hindi fraction denominators behave like "fourths" / "thirds"
ORDINAL_DENOMS.update({"chauthai": 4, "chauthaai": 4, "tihai": 3, "tihaai": 3, _nfc("चौथाई"): 4, _nfc("तिहाई"): 3})
PERCENT_WORDS = ("percent", "per", "pratishat", "प्रतिशत", "percentage", "fisadi", "फ़ीसदी", "फीसदी")

FRACTION_BAR = {"by", "upon", "over", "bata", "baata", "batta", "/", "out-of", "बटा"}
NEEDS_CONTEXT = {"do"}          # "do" is 2 in Hindi but a verb in English ("I do", "mujhe do")

OPS = {
    "+": "+", "plus": "+", "add": "+", "added": "+", "adding": "+", "jod": "+", "jodo": "+", "jodne": "+", "aur": "+",
    "-": "-", "minus": "-", "subtract": "-", "subtracted": "-", "ghata": "-", "ghatao": "-",
    "*": "*", "x": "*", "×": "*", "times": "*", "multiply": "*", "multiplied": "*", "guna": "*", "into": "*",
    "÷": "/", "divided": "/", "divide": "/", "bhag": "/", "bhaag": "/",
}

# Recognisers confuse these pairs ("fifteen" / "fifty"); a diagnosis must never rest on one of them alone.
CONFUSABLE = [(13, 30), (14, 40), (15, 50), (16, 60), (17, 70), (18, 80), (19, 90)]

ANSWER_CUES_BEFORE = ["the answer is", "answer is", "answer", "it's", "it is", "its", "equals", "equal to", "=",
                      "x is", "comes to", "would be", "will be", "so", "jawab", "uttar", "matlab"]
ANSWER_CUES_AFTER = ["hoga", "hogi", "hoge", "aayega", "aaega", "ayega", "aata hai", "hai"]


@dataclass
class Number:
    value: Fraction
    start: int            # token index
    end: int
    text: str
    is_percent: bool = False


@dataclass
class Reading:
    """Everything the diagnosis engine needs from one spoken answer."""
    text: str
    numbers: list[Number] = field(default_factory=list)
    answer: Fraction | None = None
    operations: list[tuple[Fraction, str, Fraction]] = field(default_factory=list)
    hedged: bool = False          # "I think", "maybe", "shayad", "pata nahi"
    dont_know: bool = False


HEDGES = ["i think", "maybe", "probably", "not sure", "i guess", "shayad", "lagta hai", "lagta", "pata nahi", "something like"]
DONT_KNOW = ["i don't know", "i dont know", "no idea", "pata nahi", "nahi pata", "malum nahi", "samajh nahi", "don't understand"]


# --------------------------------------------------------------------------- tokenising

def _tokens(text: str) -> list[str]:
    t = _nfc(text).translate(DEVANAGARI_DIGITS).replace("−", "-").replace("’", "'").replace("।", " ")
    # A full stop after a number ends the sentence ("The answer is 25.", "3/4."); a decimal point has a digit after it
    # ("2.5"). Gnani Prisma punctuates its transcripts, so without this "25." was not read and "3/4." was read as 3.
    t = re.sub(r"(\d)\.(?!\d)", r"\1 ", t)
    t = re.sub(r"(\d)\s*/\s*(\d)", r"\1 / \2", t)
    t = re.sub(r"(\d),(\d{3})", r"\1\2", t)
    t = re.sub(r"(\d)\s*%", r"\1 percent", t)
    t = re.sub(r"(?<=[a-zA-Z])-(?=[a-zA-Z])", " ", t)        # twenty-five -> twenty five
    t = re.sub(r"\bout of\b", "out-of", t, flags=re.I)
    t = re.sub(r"([=+×÷*])", r" \1 ", t)
    t = re.sub(r"(?<=\d)\s*-\s*(?=\d)", " - ", t)
    return [w for w in re.split(r"[\s,;!?()\"]+|(?<!\d)\.(?!\d)", t.lower()) if w]


def _word_value(tok: str) -> Fraction | None:
    if re.fullmatch(r"-?\d+(\.\d+)?", tok):
        return Fraction(tok)
    if tok in EN_UNITS:
        return Fraction(EN_UNITS[tok])
    if tok in EN_TENS:
        return Fraction(EN_TENS[tok])
    if tok in HI_NUMBERS:
        return Fraction(HI_NUMBERS[tok])
    if tok in DEVANAGARI_WORDS:
        return Fraction(DEVANAGARI_WORDS[tok])
    if tok in HI_FRACTIONS:
        return HI_FRACTIONS[tok]
    return None


def _read_cardinal(toks: list[str], i: int) -> tuple[Fraction, int] | None:
    """Read one cardinal number starting at toks[i]: 'twenty five', 'two hundred and ten', 'dedh sau', '2.5'."""
    n = len(toks)
    tok = toks[i]
    if tok in HI_MODIFIERS and i + 1 < n:                       # sawa do = 2.25, saadhe teen = 3.5
        nxt = _read_cardinal(toks, i + 1)
        if nxt:
            base, j = nxt
            scale_tok = toks[j - 1] if j - 1 > i else ""
            scale = EN_SCALES.get(scale_tok) or HI_SCALES.get(scale_tok)
            if base >= 100 and scale and base % scale == 0:      # saadhe teen sau = 350: the modifier scales too
                return (base / scale + HI_MODIFIERS[tok]) * scale, j
            if base >= 100:
                return None
            return base + HI_MODIFIERS[tok], j
    v = _word_value(tok)
    if v is None:
        return None
    j = i + 1
    if tok in EN_TENS and j < n and toks[j] in EN_UNITS and EN_UNITS[toks[j]] < 10:
        v += EN_UNITS[toks[j]]
        j += 1
    # "two point five"
    if j + 1 < n and toks[j] == "point":
        digits = []
        k = j + 1
        while k < n and (toks[k] in EN_UNITS and EN_UNITS[toks[k]] < 10 or re.fullmatch(r"\d", toks[k])):
            digits.append(str(EN_UNITS.get(toks[k], toks[k])))
            k += 1
        if digits:
            v = Fraction(f"{int(v)}.{''.join(digits)}")
            j = k
    # scales: hundred / thousand / sau / hazaar, optionally followed by "and" + more
    while j < n and (toks[j] in EN_SCALES or toks[j] in HI_SCALES):
        v *= EN_SCALES.get(toks[j]) or HI_SCALES[toks[j]]
        j += 1
        k = j + 1 if j < n and toks[j] == "and" else j
        if k < n:
            rest = _read_cardinal(toks, k)
            if rest and rest[0] < v and toks[k] not in FRACTION_BAR:
                v += rest[0]
                j = rest[1]
    return v, j


def read(text: str, hindi_context: bool | None = None) -> Reading:
    toks = _tokens(text)
    low = " " + " ".join(toks) + " "
    if hindi_context is None:
        hindi_context = any(t in HI_NUMBERS or t in HI_FRACTIONS or t in DEVANAGARI_WORDS or t in ("hai", "hoga", "bata", "mujhe", "kya")
                            for t in toks)
    numbers: list[Number] = []
    i = 0
    while i < len(toks):
        tok = toks[i]
        if tok in NEEDS_CONTEXT and not hindi_context:
            i += 1
            continue
        if tok in NEEDS_CONTEXT:
            near = toks[i + 1] if i + 1 < len(toks) else ""
            prev = toks[i - 1] if i else ""
            if not (near in FRACTION_BAR or prev in FRACTION_BAR or near in HI_SCALES or len(toks) == 1
                    or near in ANSWER_CUES_AFTER or prev in ("aur", "+", "plus", "guna", "=")):
                i += 1
                continue
        got = _read_cardinal(toks, i)
        if not got:
            i += 1
            continue
        v, j = got
        # fraction: "3 / 4", "3 by 4", "teen bata chaar", "3 out of 4"
        if j + 1 < len(toks) and toks[j] in FRACTION_BAR:
            den = _read_cardinal(toks, j + 1)
            if den and den[0] != 0:
                numbers.append(Number(v / den[0], i, den[1], " ".join(toks[i:den[1]])))
                i = den[1]
                continue
        # "one and a half", "two and a quarter"
        if j + 2 < len(toks) and toks[j] == "and" and toks[j + 1] == "a" and toks[j + 2] in ("half", "quarter"):
            numbers.append(Number(v + F_(1, ORDINAL_DENOMS[toks[j + 2]]), i, j + 3, " ".join(toks[i:j + 3])))
            i = j + 3
            continue
        # "three fourths", "one half", "two thirds"
        if j < len(toks) and toks[j] in ORDINAL_DENOMS and not (tok in ("a", "the")):
            numbers.append(Number(v / ORDINAL_DENOMS[toks[j]], i, j + 1, " ".join(toks[i:j + 1])))
            i = j + 1
            continue
        pct = j < len(toks) and toks[j] in PERCENT_WORDS
        numbers.append(Number(v, i, j + (1 if pct else 0), " ".join(toks[i:j]), pct))
        i = j + (1 if pct else 0)
    # "half" alone, "a quarter"
    for k, tok in enumerate(toks):
        if tok in ("half", "quarter", "chauthai", "चौथाई") and not any(nb.start <= k < nb.end for nb in numbers):
            prev = toks[k - 1] if k else ""
            if prev in ("a", "one", "") or prev not in EN_UNITS:
                numbers.append(Number(Fraction(1, ORDINAL_DENOMS[tok]), k, k + 1, tok))
    numbers.sort(key=lambda nb: nb.start)

    ops: list[tuple[Fraction, str, Fraction]] = []
    for a, b in zip(numbers, numbers[1:]):
        between = toks[a.end:b.start]
        op = next((OPS[w] for w in between if w in OPS), None)
        if op and len(between) <= 3:
            ops.append((a.value, op, b.value))

    reading = Reading(text=text, numbers=numbers, operations=ops,
                      hedged=any(f" {h} " in low for h in HEDGES),
                      dont_know=any(f" {d} " in low for d in DONT_KNOW) and not numbers)
    reading.answer = _final_answer(toks, numbers)
    return reading


def _final_answer(toks: list[str], numbers: list[Number]) -> Fraction | None:
    if not numbers:
        return None
    joined = toks
    best: Number | None = None
    # a cue right before a number: "it's 25", "answer is 50", "x = 7"
    for nb in numbers:
        for width in (3, 2, 1):
            window = " ".join(joined[max(0, nb.start - width):nb.start])
            if any(window.endswith(c) for c in ANSWER_CUES_BEFORE):
                best = nb if best is None or _cue_rank(joined, nb) >= _cue_rank(joined, best) else best
                break
    # a Hindi cue right after: "50 hoga", "teen bata chaar aayega"
    for nb in numbers:
        after = " ".join(joined[nb.end:nb.end + 2])
        if any(after.startswith(c) for c in ANSWER_CUES_AFTER):
            if best is None or nb.start > best.start:
                best = nb
    if best is None:
        best = numbers[-1] if len(numbers) == 1 or not _reasoning_tail(joined, numbers[-1]) else numbers[0]
    return best.value


def _cue_rank(toks: list[str], nb: Number) -> int:
    window = " ".join(toks[max(0, nb.start - 3):nb.start])
    return 2 if "answer" in window or "jawab" in window or "=" in window else 1


def _reasoning_tail(toks: list[str], last: Number) -> bool:
    """True if the last number sits inside 'because ... divided by N' reasoning rather than being the answer."""
    head = toks[:last.start]
    return "because" in head or "kyunki" in head or "kyonki" in head


def confusable(value: Fraction) -> list[Fraction]:
    """Values a speech recogniser might have produced instead of `value` (fifteen/fifty, pachees/pachaas)."""
    out = []
    for a, b in CONFUSABLE:
        if value == a:
            out.append(Fraction(b))
        elif value == b:
            out.append(Fraction(a))
    return out


def fmt(v: Fraction | None) -> str:
    if v is None:
        return "?"
    if v.denominator == 1:
        return str(v.numerator)
    if v.denominator in (2, 4, 5, 8, 10, 20, 25, 50, 100) and abs(v) > 1:
        return f"{float(v):g}"
    return f"{v.numerator}/{v.denominator}"
