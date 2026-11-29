"""Speaking skills: pronunciation, articulation, fluency, expressiveness and coherence, scored and coached by voice.

Five dimensions, each 0-100, or None when an utterance cannot show it (a reading task says nothing about
coherence; without audio there is no intonation to measure). Every score comes from something measured:

    pronunciation   reading tasks: share of the target's words the recogniser heard as those words, compared
                    phonetically so Devanagari and Roman spellings of the same word match ("फ्रैक्शन" = fraction)
    articulation    how crisply words come through: agreement between Prisma's two passes, speech over room
                    noise, and not rushing (above ~170 words a minute words start to blur)
    fluency         pace in a comfortable band, long pauses, fillers ("umm", "matlab", "like") and stumbles
                    (the same word twice in a row)
    expressiveness  intonation in semitones and loudness variation: a flat, monotone read scores low, lively
                    speech scores high, and shouting-level swings come back down
    coherence       explaining tasks only: an LLM judge with a fixed rubric when one is configured, otherwise
                    counted signals (sequencing words, reasons, maths words, a stated result)

Prisma gives no word timestamps or confidences, so pronunciation is "did the recogniser hear the word you
meant", which is the honest, measurable version of it. The coaching says so: it names the words that did not
come through and models them in the teacher's voice ("Suno: denominator. Ab aap boliye.").
"""
from __future__ import annotations

import difflib
import json
import random
import re
import time

from .. import llm
from ..db import DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS speech_attempts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, ts REAL, kind TEXT, task_id TEXT, target TEXT, heard TEXT,
  scores TEXT, details TEXT);
CREATE INDEX IF NOT EXISTS speech_attempts_s ON speech_attempts(student_id, ts);
"""
DIMS = ("pronunciation", "articulation", "fluency", "expressiveness", "coherence")
FOCUS = ("pronunciation", "articulation", "fluency", "expressiveness", "coherence", "any")

# kind: read (read the line aloud), expressive (read it with feeling), twister (articulation drill),
# explain (say it in your own words). Focus says which dimension a task trains most.
TASKS: list[dict] = [
    {"id": "r1", "kind": "read", "focus": "pronunciation", "lang": "en",
     "text": "The numerator tells us how many parts we have, and the denominator tells us how many equal parts make the whole."},
    {"id": "r2", "kind": "read", "focus": "pronunciation", "lang": "en",
     "text": "To find a percentage of a quantity, we multiply the quantity by the percentage and divide by one hundred."},
    {"id": "r3", "kind": "read", "focus": "pronunciation", "lang": "en",
     "text": "An equation is like a balance. Whatever we do to one side, we must also do to the other side."},
    {"id": "r4", "kind": "read", "focus": "pronunciation", "lang": "hinglish",
     "text": "Fraction ka matlab hai poore ke barabar hisson mein se kuch hisse. Upar wala number numerator hai."},
    {"id": "r5", "kind": "read", "focus": "pronunciation", "lang": "hinglish",
     "text": "Profit tab hota hai jab selling price, cost price se zyada ho. Profit percentage cost price par nikalte hain."},
    {"id": "t1", "kind": "twister", "focus": "articulation", "lang": "en",
     "text": "Seven simple sums, six swift subtractions, and a fraction of a fraction."},
    {"id": "t2", "kind": "twister", "focus": "articulation", "lang": "hinglish",
     "text": "Kachcha papad pakka papad, kachcha papad pakka papad."},
    {"id": "t3", "kind": "twister", "focus": "articulation", "lang": "en",
     "text": "Denominator, numerator, reciprocal, equivalent, percentage, perimeter."},
    {"id": "e1", "kind": "expressive", "focus": "expressiveness", "lang": "en",
     "text": "What a shot! Three sixes in one over! The crowd is on its feet, and India needs just ten runs to win!"},
    {"id": "e2", "kind": "expressive", "focus": "expressiveness", "lang": "hinglish",
     "text": "Arre wah! Maine poora sawaal khud solve kar liya! Kya aap yakeen karoge? Bilkul sahi jawab aaya!"},
    {"id": "e3", "kind": "expressive", "focus": "expressiveness", "lang": "en",
     "text": "Wait, is that really the answer? Let me check again. Yes! It works, and now I know why."},
    {"id": "x1", "kind": "explain", "focus": "coherence", "lang": "any",
     "text": "Explain to a younger friend how you would add one half and one third."},
    {"id": "x2", "kind": "explain", "focus": "coherence", "lang": "any",
     "text": "A shopkeeper gives a ten percent discount. Explain in your own words what that means for the price."},
    {"id": "x3", "kind": "explain", "focus": "fluency", "lang": "any",
     "text": "Tell me about your favourite game or sport for about twenty seconds, without stopping."},
    {"id": "x4", "kind": "explain", "focus": "coherence", "lang": "any",
     "text": "Explain how you would solve x plus five equals twelve, step by step."},
]
BY_ID = {t["id"]: t for t in TASKS}

FILLERS = {"um", "umm", "uh", "uhh", "hmm", "er", "erm", "like", "basically", "actually", "matlab", "woh", "wo", "na",
           "toh", "haan", "aaa", "अं", "उम", "मतलब", "वो", "हम्म", "यानी", "yaani"}
CONNECTIVES = {"first", "then", "next", "after", "finally", "because", "so", "therefore", "since", "which", "means",
               "pehle", "phir", "fir", "uske", "baad", "isliye", "kyunki", "kyonki", "matlab", "toh", "aakhir", "akhir",
               "पहले", "फिर", "इसलिए", "क्योंकि", "बाद", "तो"}
MATHS_WORDS = {"fraction", "numerator", "denominator", "common", "add", "plus", "minus", "multiply", "divide", "percent",
               "percentage", "hundred", "price", "discount", "equation", "side", "subtract", "lcm", "answer", "equal",
               "barabar", "jod", "guna", "bhaag", "hissa", "hisse", "sau", "pratishat", "भिन्न", "प्रतिशत", "जोड़", "बराबर"}


def ensure(db: DB) -> None:
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()


# --------------------------------------------------------------------------- phonetic comparison

_DEV = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ए": "e", "ऐ": "e", "ओ": "o", "औ": "o", "ऋ": "ri",
    "क": "k", "ख": "k", "ग": "g", "घ": "g", "ङ": "n", "च": "ch", "छ": "ch", "ज": "j", "झ": "j", "ञ": "n",
    "ट": "t", "ठ": "t", "ड": "d", "ढ": "d", "ण": "n", "त": "t", "थ": "t", "द": "d", "ध": "d", "न": "n",
    "प": "p", "फ": "f", "ब": "b", "भ": "b", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "s", "ष": "s",
    "स": "s", "ह": "h", "क़": "k", "ख़": "k", "ग़": "g", "ज़": "z", "ड़": "r", "ढ़": "r", "फ़": "f",
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "े": "e", "ै": "e", "ो": "o", "ौ": "o", "ृ": "ri",
    "ं": "n", "ँ": "n", "ः": "", "्": "", "़": "", "ॉ": "o", "ॅ": "e",
}


def phonetic(word: str) -> str:
    """A rough sound key, the same for "फ्रैक्शन", "fraction" and "frakshan"."""
    w = "".join(_DEV.get(ch, ch) for ch in word.lower())
    w = re.sub(r"[^a-z]", "", w)
    for a, b in (("tion", "shan"), ("sion", "shan"), ("ph", "f"), ("ck", "k"), ("q", "k"), ("w", "v"), ("x", "ks"),
                 ("sh", "s"), ("ch", "c"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("kh", "k"), ("gh", "g"), ("z", "j"),
                 ("ee", "i"), ("oo", "u"), ("aa", "a"), ("ou", "o"), ("au", "o"), ("ai", "e"), ("ay", "e"), ("y", "i"),
                 ("c", "k")):
        w = w.replace(a, b)
    w = re.sub(r"(.)\1+", r"\1", w)
    w = re.sub(r"(?<=[^aeiou])h", "", w)
    if len(w) > 3:
        w = w[0] + re.sub(r"[aeiou]", "", w[1:])     # consonant skeleton: vowels are where accents differ most
    return w


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[\wऀ-ॿ']+", (text or "").lower()) if not w.isdigit()]


def _same(a: str, b: str) -> bool:
    pa, pb = phonetic(a), phonetic(b)
    return pa == pb or (len(pa) > 2 and difflib.SequenceMatcher(None, pa, pb).ratio() >= 0.75)


def align(target: str, heard: str) -> dict:
    """Which target words came through. -> {matched, total, missed: [words], extra: int}."""
    t, h = words(target), words(heard)
    if not t:
        return {"matched": 0, "total": 0, "missed": [], "extra": len(h)}
    # dynamic programming alignment with phonetic equality
    n, m = len(t), len(h)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            dp[i][j] = max(dp[i + 1][j], dp[i][j + 1], dp[i + 1][j + 1] + (1 if _same(t[i], h[j]) else 0))
    i = j = 0
    matched, missed = 0, []
    while i < n and j < m:
        if _same(t[i], h[j]) and dp[i][j] == dp[i + 1][j + 1] + 1:
            matched += 1
            i += 1
            j += 1
        elif dp[i + 1][j] >= dp[i][j + 1]:
            missed.append(t[i])
            i += 1
        else:
            j += 1
    missed += t[i:]
    return {"matched": matched, "total": n, "missed": missed, "extra": max(0, m - matched)}


# --------------------------------------------------------------------------- scoring

def _band(x: float, lo: float, hi: float, floor_at: float, ceil_at: float) -> float:
    """100 inside [lo, hi], falling linearly to 0 at floor_at (below) and ceil_at (above)."""
    if lo <= x <= hi:
        return 100.0
    if x < lo:
        return max(0.0, 100 * (x - floor_at) / (lo - floor_at))
    return max(0.0, 100 * (ceil_at - x) / (ceil_at - hi))


def _clip(x: float) -> int:
    return int(round(max(0.0, min(100.0, x))))


def fluency_details(heard: str, feats: dict | None) -> dict:
    ws = words(heard)
    fillers = sum(1 for w in ws if w in FILLERS)
    stumbles = sum(1 for a, b in zip(ws, ws[1:]) if a == b and a not in FILLERS)
    span = (feats or {}).get("speaking_span_secs") or 0
    wpm = round(len(ws) / span * 60) if span >= 1 else None
    return {"words": len(ws), "fillers": fillers, "stumbles": stumbles, "wpm": wpm,
            "long_pauses": (feats or {}).get("long_pauses"), "pauses": (feats or {}).get("pauses")}


def score(task: dict | None, heard: str, alternatives: list[str] | None, feats: dict | None, lang: str = "en") -> dict:
    """-> {scores: {dim: int|None}, details: {...}}"""
    kind = (task or {}).get("kind", "free")
    feats = feats or {}
    has_audio = bool(feats.get("voiced_secs"))
    s: dict[str, int | None] = {d: None for d in DIMS}
    det: dict = {"has_audio": has_audio, "features": feats}

    # pronunciation: only when we know what was meant to be said
    if task and kind in ("read", "twister", "expressive", "words"):
        al = align(task["text"], heard)
        det["alignment"] = al
        if al["total"]:
            s["pronunciation"] = _clip(100 * al["matched"] / al["total"])

    fl = fluency_details(heard, feats)
    det["fluency"] = fl
    # fluency
    if fl["words"] >= 3:
        f = 100.0
        if fl["wpm"] is not None:
            f = 0.5 * f + 0.5 * _band(fl["wpm"], 85, 160, 30, 230)
        per10 = 10 / max(fl["words"], 1)
        f -= min(35, (fl["fillers"] * 8 + fl["stumbles"] * 10) * per10)
        f -= min(30, (fl["long_pauses"] or 0) * 10)
        if task and kind == "read" and s["pronunciation"] is not None and s["pronunciation"] < 60:
            f = min(f, 70)                      # skipping half the line is not fluent reading
        s["fluency"] = _clip(f)

    # articulation
    parts = []
    if alternatives:
        a, b = words(heard), words(alternatives[0])
        if a and b:
            agree = difflib.SequenceMatcher(None, [phonetic(x) for x in a], [phonetic(x) for x in b]).ratio()
            parts.append(100 * agree)
            det["pass_agreement"] = round(agree, 2)
    if has_audio and "snr_db" in feats:
        parts.append(_band(feats["snr_db"], 22, 80, 6, 200))
    if fl["wpm"] is not None:
        parts.append(_band(fl["wpm"], 60, 170, 20, 250))
    if s["pronunciation"] is not None:
        parts.append(s["pronunciation"])
    if parts and (has_audio or alternatives or s["pronunciation"] is not None):
        s["articulation"] = _clip(sum(parts) / len(parts))

    # expressiveness
    if has_audio and "pitch_sd_st" in feats:
        sd = feats["pitch_sd_st"]
        p = _band(sd, 2.2, 5.0, 0.6, 9.0)
        loud = _band(feats.get("loudness_sd_db", 0), 3.0, 9.0, 0.5, 16)
        e = 0.75 * p + 0.25 * loud
        if kind == "expressive":
            e = 0.85 * e + 0.15 * (100 if re.search(r"[!?]", task["text"]) and sd > 2.8 else 50)
        s["expressiveness"] = _clip(e)

    # coherence
    if kind in ("explain", "free") and fl["words"] >= 6:
        c = _coherence(task, heard, lang, det)
        s["coherence"] = c
    return {"scores": s, "details": det}


COHERENCE_RUBRIC = """You judge how coherent a school student's SPOKEN explanation is (a speech-recognition transcript, \
Hindi/English/Hinglish, with recognition errors; do not penalise grammar, accent or code-mixing). Score 0-100:
- 90-100: clear order of steps, reasons given ("because", "isliye"), stays on the question, reaches a conclusion
- 60-89: mostly ordered and on topic, a step or reason missing
- 30-59: pieces of the idea without connecting them, or drifts off topic
- 0-29: not an attempt at the question
Give one short, kind, specific tip (max 20 words) the student can use next time, in the language given."""


def _coherence(task: dict | None, heard: str, lang: str, det: dict) -> int:
    ws = words(heard)
    if llm.available("agent"):
        try:
            out = llm.ask("agent", COHERENCE_RUBRIC,
                          json.dumps({"question": (task or {}).get("text"), "transcript": heard,
                                      "tip_language": "Hinglish in Roman script" if lang != "en" else "English"}, ensure_ascii=False),
                          llm.obj(score=llm.INT, tip=llm.STR), max_tokens=300)
            det["coherence_tip"] = str(out.get("tip") or "")[:200]
            det["coherence_source"] = "llm"
            return _clip(float(out.get("score", 0)))
        except Exception as e:                      # never lose an attempt to a model hiccup
            det["coherence_error"] = str(e)[:120]
    conn = sum(1 for w in ws if w in CONNECTIVES)
    maths = sum(1 for w in ws if w in MATHS_WORDS)
    sentences = max(1, len(re.findall(r"[.!?।]", heard)) or len(ws) // 10)
    c = 25 + min(30, conn * 8) + min(25, maths * 6) + min(20, len(ws) * 0.8) - (10 if sentences == 1 and len(ws) > 35 else 0)
    if task and task["focus"] == "fluency":            # talk-about-anything task: maths words don't apply
        c += 15
    det["coherence_source"] = "signals"
    det["coherence_signals"] = {"connectives": conn, "maths_words": maths}
    return _clip(c)


# --------------------------------------------------------------------------- coaching

TIPS = {
    "pronunciation": ("Some words didn't come through clearly: {missed}. Listen: {model}. Now you say it.",
                      "Kuch shabd saaf nahi aaye: {missed}. Suno: {model}. Ab aap boliye."),
    "articulation": ("Open your mouth a little more and finish the end of each word, a bit slower.",
                     "Munh thoda zyada kholo aur har shabd ka aakhri hissa poora bolo, thoda dheere."),
    "fluency": ("Try to keep going without stopping. If you need to think, take a breath instead of saying umm.",
                "Bina ruke bolne ki koshish karo. Sochna ho toh umm ki jagah ek saans lo."),
    "fluency_fast": ("You spoke very fast. Slow down a little so every word is clear.",
                     "Aap bahut tez bole. Thoda dheere boliye taaki har shabd saaf aaye."),
    "fluency_slow": ("Good care with each word. Now try it a little faster, like talking to a friend.",
                     "Har shabd dhyaan se bola, accha hai. Ab thoda tez, jaise dost se baat karte ho."),
    "expressiveness": ("Your voice stayed quite flat. Let it go up on questions and get excited on the exciting parts.",
                       "Awaaz thodi seedhi rahi. Sawaal par awaaz upar le jao, aur mazedaar hisse par josh dikhao."),
    "coherence": ("Say it in steps: first, then, so. And give the reason with because.",
                  "Steps mein boliye: pehle, phir, isliye. Aur kyunki se wajah bataiye."),
}
PRAISE = {
    "pronunciation": ("Every word came through clearly.", "Har shabd saaf aaya."),
    "articulation": ("Your words were crisp and clear.", "Aapke shabd ekdum saaf the."),
    "fluency": ("You spoke smoothly, at a nice pace.", "Aap aaraam se, sahi raftaar mein bole."),
    "expressiveness": ("Your voice was full of expression.", "Aapki awaaz mein bahut jaan thi."),
    "coherence": ("Your explanation was clear and in order.", "Aapne bahut saaf aur kram se samjhaya."),
}
NAMES = {"pronunciation": ("pronunciation", "uchchaaran"), "articulation": ("clarity", "saaf bolna"),
         "fluency": ("fluency", "pravaah"), "expressiveness": ("expression", "bhaav"), "coherence": ("coherence", "samjhaana")}


def coach(result: dict, lang: str) -> dict:
    """One strength and one thing to work on, spoken. -> {say, strength, work_on, model_words}."""
    hi = lang != "en"
    s = {k: v for k, v in result["scores"].items() if v is not None}
    det = result["details"]
    if not s:
        return {"say": ("Mujhe theek se sunai nahi diya. Ek baar phir boliye?" if hi else
                        "I couldn't hear that well enough to check it. Could you say it once more?"),
                "strength": None, "work_on": None, "model_words": []}
    best = max(s, key=s.get)
    worst = min(s, key=s.get)
    parts = []
    if s[best] >= 70:
        parts.append(PRAISE[best][hi])
    model_words: list[str] = []
    if s[worst] >= 85:
        parts.append("Bahut badhiya, aise hi bolte raho." if hi else "Excellent. Keep speaking just like that.")
        worst = None
    else:
        if worst == "pronunciation":
            model_words = list(dict.fromkeys(det.get("alignment", {}).get("missed", [])))[:3]
            if model_words:
                parts.append(TIPS["pronunciation"][hi].format(missed=", ".join(model_words), model=". ".join(model_words)))
            else:
                parts.append(TIPS["articulation"][hi])
        elif worst == "fluency":
            wpm = det.get("fluency", {}).get("wpm")
            key = "fluency_fast" if wpm and wpm > 170 else "fluency_slow" if wpm and wpm < 75 else "fluency"
            parts.append(TIPS[key][hi])
        elif worst == "coherence" and det.get("coherence_tip"):
            parts.append(det["coherence_tip"])
        else:
            parts.append(TIPS[worst][hi])
    return {"say": " ".join(parts), "strength": best, "work_on": worst, "model_words": model_words}


# --------------------------------------------------------------------------- tasks and storage

def pick_task(db: DB, student_id: str, focus: str | None, lang: str) -> dict:
    """A task for the requested focus, else for the student's weakest dimension; not one just done."""
    ensure(db)
    recent = [r["task_id"] for r in db.q("SELECT task_id FROM speech_attempts WHERE student_id=? ORDER BY id DESC LIMIT 4",
                                         (student_id,))]
    if not focus or focus == "any":
        prof = profile(db, student_id)
        scored = {d: v["avg"] for d, v in prof["dims"].items() if v["avg"] is not None}
        focus = min(scored, key=scored.get) if scored else "pronunciation"
    want_lang = "en" if lang == "en" else "hinglish"
    pool = [t for t in TASKS if t["focus"] == focus and t["lang"] in (want_lang, "any", "en")]
    pool = [t for t in pool if t["id"] not in recent] or pool or TASKS
    pool.sort(key=lambda t: t["lang"] != want_lang)          # the student's language first
    rng = random.Random(f"{student_id}:{len(recent)}:{time.strftime('%Y%m%d%H')}")
    best = [t for t in pool if t["lang"] == pool[0]["lang"]]
    return dict(rng.choice(best))


def words_task(missed: list[str]) -> dict:
    return {"id": "w", "kind": "words", "focus": "pronunciation", "lang": "any", "text": ", ".join(missed)}


def save(db: DB, student_id: str, kind: str, task: dict | None, heard: str, result: dict) -> int:
    ensure(db)
    return db.x("INSERT INTO speech_attempts(student_id, ts, kind, task_id, target, heard, scores, details) VALUES(?,?,?,?,?,?,?,?)",
                (student_id, time.time(), kind, (task or {}).get("id"), (task or {}).get("text"), heard,
                 json.dumps(result["scores"]), json.dumps(result["details"], default=str)))


def profile(db: DB, student_id: str, n: int = 30) -> dict:
    """Averages and trend per dimension over the last n attempts (practice and lesson speech)."""
    ensure(db)
    rows = db.q("SELECT ts, kind, task_id, heard, scores FROM speech_attempts WHERE student_id=? ORDER BY id DESC LIMIT ?",
                (student_id, n))
    dims = {}
    for d in DIMS:
        vals = [json.loads(r["scores"]).get(d) for r in rows]
        vals = [v for v in vals if v is not None]
        recent, older = vals[:5], vals[5:15]
        avg = round(sum(vals) / len(vals)) if vals else None
        trend = None
        if len(recent) >= 2 and len(older) >= 2:
            delta = sum(recent) / len(recent) - sum(older) / len(older)
            trend = "improving" if delta >= 5 else "slipping" if delta <= -5 else "steady"
        dims[d] = {"avg": avg, "n": len(vals), "trend": trend, "last": vals[0] if vals else None}
    return {"attempts": len(rows), "practice_attempts": sum(1 for r in rows if r["kind"] == "practice"), "dims": dims,
            "recent": [{"ts": r["ts"], "kind": r["kind"], "task_id": r["task_id"], "heard": r["heard"],
                        "scores": json.loads(r["scores"])} for r in rows[:10]]}


def class_summary(db: DB) -> dict:
    ensure(db)
    rows = db.q("SELECT s.name, a.scores FROM speech_attempts a JOIN students s ON s.id=a.student_id ORDER BY a.id DESC LIMIT 2000")
    per: dict[str, dict[str, list[int]]] = {}
    for r in rows:
        sc = json.loads(r["scores"])
        for d in DIMS:
            if sc.get(d) is not None:
                per.setdefault(r["name"], {}).setdefault(d, []).append(sc[d])
    avg = {}
    for d in DIMS:
        vals = [sum(v[d]) / len(v[d]) for v in per.values() if d in v]
        avg[d] = round(sum(vals) / len(vals)) if vals else None
    needs = []
    for name, dd in per.items():
        m = {d: round(sum(v) / len(v)) for d, v in dd.items()}
        if m:
            w = min(m, key=m.get)
            if m[w] < 55:
                needs.append({"student": name, "weakest_skill": w, "score": m[w]})
    needs.sort(key=lambda x: x["score"])
    return {"students_with_speech_data": len(per), "class_average": avg, "needs_help": needs[:10]}
