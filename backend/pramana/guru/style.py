"""How this student talks, so Guru can talk the same way: a friend explaining, not a strict teacher.

Learned from every utterance the student makes (an exponential moving average, so it follows them as they change):

    address    "tum"-style (karo, batao) or "aap"-style (kijiye, bataiye): Guru uses the student's own level of formality,
               but never goes below "tum" (no "tu"), even if the student does
    fillers    the friendly words they use: yaar, bro, bhai, arre, achha, matlab, na, cool, mast, ekdum, bas...
               Guru uses the ones they use, now and then (never every reply, never words outside a safe list)
    energy     excited ("wow", "mast", "!", "haha") vs calm: shapes how Guru praises
    length     short utterances -> Guru keeps its own sentences short and plain
    code_mix   how much English they mix into Hindi (Guru's lessons already follow their language; this keeps
               the mix similar)
    humour     laughs and jokes ("haha", "lol", "😂"): Guru can be playful when they are

The student can also say "dost ki tarah baat karo" / "talk to me like a friend" (casual), "formal raho" / "talk
properly" (formal), or "jaise pehle" / "normal" (back to automatic). Teaching content, numbers and corrections are
never changed: only the register around them (pronoun forms, praise words, a friendly word here and there).
"""
from __future__ import annotations

import random
import re

from ..db import DB

KEY = "style:{}"
ALPHA = 0.25                      # weight of the newest utterance

# words Guru may mirror (only if the student uses them); everything else is never copied
SAFE_FILLERS = {
    "yaar": "yaar", "yar": "yaar", "bro": "bro", "bhai": "bhai", "dost": "dost", "arre": "arre", "are": None, "achha": "achha",
    "accha": "achha", "acha": "achha", "matlab": "matlab", "cool": "cool", "mast": "mast", "ekdum": "ekdum", "bindaas": "bindaas",
    "dude": "dude", "awesome": "awesome", "nice": "nice", "super": "super", "chalo": "chalo", "chal": "chalo", "haan": None,
}
RUDE = re.compile(r"\b(bc|mc|bkl|chutiya|bhosdi|madarchod|behenchod|saala|saali|kamina|gaand|fuck|shit|bitch|idiot|stupid|ullu)\b", re.I)
TU_RE = re.compile(r"\b(tu|tera|teri|tere|tujhe|tujhko|kar na|bata na|bol na)\b", re.I)
TUM_RE = re.compile(r"\b(tum|tumhara|tumhari|tumhe|tumko|karo|batao|bolo|samjhao|dikhao|do na|suno)\b", re.I)
AAP_RE = re.compile(r"\b(aap|aapka|aapki|aapke|aapko|kijiye|bataiye|boliye|samjhaiye|dikhaiye|dijiye|please sir|sir|ma'?am|madam|ji)\b", re.I)
EXCITED_RE = re.compile(r"(!|\bwow\b|\bmast\b|\bawesome\b|\byay\b|\bsuper\b|\bkya baat\b|\bzabardast\b|\bwah\b|\bmaza\b)", re.I)
LAUGH_RE = re.compile(r"(\bhaha+\b|\bhehe+\b|\blol\b|😂|🤣|\bhahaha\b)", re.I)
EN_WORD = re.compile(r"\b(the|is|are|what|how|why|this|that|answer|question|easy|hard|next|again|please|sorry|okay|ok|"
                     r"understand|explain|example|can|you|me|my|i|it|do|don't|know|yes|no|wait|right|wrong)\b", re.I)

CASUAL_CMD = re.compile(r"(dost ki tarah|friend ki tarah|like a friend|as a friend|casual(ly)?|chill (karo|raho)|be (my )?friend|"
                        r"yaar ki tarah|dosti se baat|friendly (baat|bano|raho|talk))", re.I)
FORMAL_CMD = re.compile(r"(formal(ly)? (raho|baat|talk|bolo)|talk (properly|formally|respectfully)|be formal|aap (bol|keh)(kar|ke) baat|"
                        r"izzat se|respect se baat)", re.I)
AUTO_CMD = re.compile(r"(jaise pehle (baat )?karo|talk (normally|like before)|normal (baat|raho)|apne (hisaab|style) se)", re.I)

# aap-forms -> tum-forms (Guru's Hinglish), whole words only
TO_TUM = [(r"\baapka\b", "tumhara"), (r"\baapki\b", "tumhari"), (r"\baapke\b", "tumhare"), (r"\baapko\b", "tumhe"),
          (r"\baapne\b", "tumne"), (r"\baap\b", "tum"), (r"\bkijiye\b", "karo"), (r"\bbataiye\b", "batao"), (r"\bboliye\b", "bolo"),
          (r"\bsochiye\b", "socho"), (r"\bdekhiye\b", "dekho"), (r"\bsuniye\b", "suno"), (r"\bchaliye\b", "chalo"),
          (r"\blikhiye\b", "likho"), (r"\bdijiye\b", "do"), (r"\bsamjhaiye\b", "samjhao"), (r"\bkoshish kijiye\b", "koshish karo"),
          (r"\bhain aap\b", "ho tum"), (r"\baap hain\b", "tum ho")]
TO_AAP = [(r"\btumhara\b", "aapka"), (r"\btumhari\b", "aapki"), (r"\btumhare\b", "aapke"), (r"\btumhe\b", "aapko"),
          (r"\btumne\b", "aapne"), (r"\btum\b", "aap"), (r"\bkaro\b", "kijiye"), (r"\bbatao\b", "bataiye"), (r"\bbolo\b", "boliye"),
          (r"\bsocho\b", "sochiye"), (r"\bdekho\b", "dekhiye"), (r"\bsuno\b", "suniye"), (r"\bchalo\b", "chaliye"), (r"\blikho\b", "likhiye")]

PRAISE_HI = re.compile(r"^(Bilkul sahi!|Shabaash, sahi jawab\.|Shabaash!|Bahut badhiya!|Bahut accha!|Sahi jawab!)\s*")
PRAISE_EN = re.compile(r"^(Correct!|Well done, that's right\.|Well done!|Very good!|That's right!|Great!)\s*")
WRONG_HI = re.compile(r"^(Yeh sahi nahi hai\.|Galat\.|Nahi, yeh galat hai\.)\s*")
WRONG_EN = re.compile(r"^(Not quite\.|That's not right\.|Incorrect\.)\s*")


def _default() -> dict:
    return {"n": 0, "tu": 0.0, "tum": 0.0, "aap": 0.0, "excited": 0.0, "laugh": 0.0, "words": 6.0, "english": 0.3,
            "fillers": {}, "override": None}


def get(db: DB, student_id: str) -> dict:
    return {**_default(), **(db.get_kv(KEY.format(student_id)) or {})}


def _ema(old: float, new: float) -> float:
    return round(old * (1 - ALPHA) + new * ALPHA, 4)


def observe(db: DB, student_id: str, text: str) -> dict | None:
    """Learn from one utterance. Bare numbers and one-word answers say little about style, so they only count a little."""
    t = (text or "").strip()
    words = re.findall(r"[^\W\d_]+", t)
    if not words:
        return None
    p = get(db, student_id)
    if RUDE.search(t):                       # never learn from (or mirror) rude words; the rest still counts
        t = RUDE.sub(" ", t)
    w = len(words)
    p["n"] += 1
    p["tu"] = _ema(p["tu"], 1.0 if TU_RE.search(t) else 0.0)
    p["tum"] = _ema(p["tum"], 1.0 if TUM_RE.search(t) else 0.0)
    p["aap"] = _ema(p["aap"], 1.0 if AAP_RE.search(t) else 0.0)
    p["excited"] = _ema(p["excited"], 1.0 if EXCITED_RE.search(t) else 0.0)
    p["laugh"] = _ema(p["laugh"], 1.0 if LAUGH_RE.search(t) else 0.0)
    if w >= 2:
        p["words"] = _ema(p["words"], float(min(w, 30)))
        latin = [x for x in words if re.match(r"[A-Za-z]", x)]
        if latin:
            p["english"] = _ema(p["english"], len([x for x in latin if EN_WORD.match(x)]) / max(1, len(words)))
    f = dict(p.get("fillers") or {})
    for k in list(f):
        f[k] = round(f[k] * 0.9, 3)              # fade words they stopped using
    for x in words:
        canon = SAFE_FILLERS.get(x.lower())
        if canon:
            f[canon] = round(f.get(canon, 0) + 1, 3)
    p["fillers"] = {k: v for k, v in sorted(f.items(), key=lambda kv: -kv[1])[:6] if v >= 0.3}
    db.set_kv(KEY.format(student_id), p)
    return p


def set_override(db: DB, student_id: str, mode: str | None) -> dict:
    p = get(db, student_id)
    p["override"] = mode if mode in ("casual", "formal") else None
    db.set_kv(KEY.format(student_id), p)
    return p


def command(text: str) -> str | None:
    """'dost ki tarah baat karo' -> casual; 'formal raho' -> formal; 'jaise pehle' -> auto."""
    t = text or ""
    if FORMAL_CMD.search(t):
        return "formal"
    if CASUAL_CMD.search(t):
        return "casual"
    if AUTO_CMD.search(t):
        return "auto"
    return None


def summary(p: dict) -> dict:
    """The style Guru will use, in plain terms (also shown to the student, and given to the AI model)."""
    if p.get("override") == "formal":
        register = "formal"
    elif p.get("override") == "casual":
        register = "casual"
    elif p["n"] < 3:
        register = "friendly"                    # not enough evidence yet: warm and simple by default
    elif p["aap"] > max(p["tum"], p["tu"]) + 0.15:
        register = "polite"
    else:
        register = "casual" if (p["tu"] + p["tum"] > 0.3 or p.get("fillers")) else "friendly"
    fillers = [k for k, v in (p.get("fillers") or {}).items() if v >= 1.0][:3] if register not in ("formal", "polite") else []
    return {"register": register, "address": "aap" if register in ("formal", "polite") else "tum",
            "energy": "excited" if p["excited"] >= 0.3 else "calm", "playful": p["laugh"] >= 0.2,
            "short": p["words"] <= 5, "fillers": fillers, "english_mix": round(p["english"], 2), "observed": p["n"],
            "override": p.get("override")}


def describe(s: dict) -> str:
    """One line for the AI model's prompt."""
    bits = {"formal": "formal and respectful (aap-forms)", "polite": "polite (aap-forms), warm",
            "casual": "casual, like a friendly older sibling (tum-forms)", "friendly": "warm and friendly (tum-forms)"}[s["register"]]
    extra = []
    if s["fillers"]:
        extra.append("they say " + ", ".join(f"'{f}'" for f in s["fillers"]) + " (use one now and then, not every reply)")
    if s["energy"] == "excited":
        extra.append("they are energetic: celebrate with energy")
    if s["playful"]:
        extra.append("they like a light joke")
    if s["short"]:
        extra.append("they speak in short sentences: keep yours short and plain")
    return f"Talk {bits}" + ("; " + "; ".join(extra) if extra else "") + ". Never be stern, never shame a mistake, never use slang they have not used."


def _swap(text: str, table: list[tuple[str, str]]) -> str:
    for pat, rep in table:
        text = re.sub(pat, lambda m, r=rep: r[0].upper() + r[1:] if m.group(0)[0].isupper() else r, text)
    return text


def apply(say: str, s: dict, lang: str, seed: str = "") -> str:
    """Re-voice a reply in the student's register. Numbers, maths and the substance are untouched."""
    if not say or not s:
        return say
    rnd = random.Random(f"{seed}:{say[:40]}")
    hindi = lang == "hinglish" or (lang == "hi" and not re.search(r"[ऀ-ॿ]", say))   # Roman Hindi only
    out = say
    if hindi:
        out = _swap(out, TO_AAP if s["address"] == "aap" else TO_TUM)
    casual = s["register"] in ("casual", "friendly")
    filler = s["fillers"][0] if s["fillers"] else None
    if hindi and casual:
        if PRAISE_HI.match(out):
            word = rnd.choice(["Ekdum sahi!", "Sahi pakde!", "Kya baat hai!", "Bilkul sahi!"] if s["energy"] == "excited"
                              else ["Bilkul sahi!", "Sahi hai!", "Badhiya!"])
            out = PRAISE_HI.sub(word[:-1] + (f", {filler}! " if filler and rnd.random() < 0.6 else "! "), out, count=1)
        elif WRONG_HI.match(out):
            out = WRONG_HI.sub(rnd.choice(["Arre, almost! ", "Koi baat nahi, thoda sa chook gaye. ", "Hmm, close tha! "]), out, count=1)
        elif filler in ("yaar", "bhai", "dost") and rnd.random() < 0.3 and not out.rstrip().endswith("?"):
            first, _, rest = out.partition(". ")
            if rest and len(first.split()) <= 8:
                out = f"{first}, {filler}. {rest}"
    elif lang == "en" and casual:
        if PRAISE_EN.match(out):
            word = rnd.choice(["Yes! Nailed it.", "Spot on!", "That's it!"] if s["energy"] == "excited" else ["That's right!", "Nice one!", "Yes, correct!"])
            if filler in ("bro", "dude") and rnd.random() < 0.5:
                word = word.rstrip("!.") + f", {filler}!"
            out = PRAISE_EN.sub(word + " ", out, count=1)
        elif WRONG_EN.match(out):
            out = WRONG_EN.sub(rnd.choice(["Almost! ", "Close, not quite. ", "No worries, nearly there. "]), out, count=1)
    return re.sub(r"\s{2,}", " ", out).strip()


def confirm_say(mode: str, lang: str) -> str:
    hi = lang != "en"
    return {"casual": "Done yaar! Ab hum dost ki tarah baat karenge." if hi else "Sure! I'll talk to you like a friend from now on.",
            "formal": "Theek hai, ab main aapse formal tarike se baat karungi." if hi else "Of course. I'll keep things more formal from now on.",
            "auto": "Theek hai, main tumhare bolne ke tarike ke hisaab se baat karungi." if hi else "Okay, I'll follow the way you talk again."}[mode]
