"""Sign in by voice: "Main Sunita, teacher hoon" -> the right profile, or a new one, without typing.

Built for teachers and parents who are not comfortable with forms. Each call takes what was just said plus the
small state the client carries between turns, and returns what to say next:

    1. work out role, name, language (and, for a parent, the child's name) from free speech: the agent model
       when one is configured, otherwise multilingual rules;
    2. ask only for what is missing ("Aap teacher hain, parent ya student?");
    3. read back what it understood and wait for "haan" before signing in or creating anything.
"""
from __future__ import annotations

import json
import logging
import re
import time

from .. import config, llm
from ..db import DB
from ..voice.verbalize import verbalize
from . import i18n, lang as LANG, tools, users

log = logging.getLogger("pramana.agent")

ROLE_WORDS = {
    "teacher": r"teacher|tichar|टीचर|shikshak|shikshika|शिक्षक|शिक्षिका|adhyapak|adhyapika|अध्यापक|अध्यापिका|"
               r"masterji|master ji|madam|ma'am|maam|sir\b|padhata|padhati|पढ़ाता|पढ़ाती|teach",
    "parent": r"parent|पेरेंट|mummy|mumm?y|mother|mom\b|papa|father|dad\b|maa\b|maata|pita|पिता|माता|मम्मी|पापा|"
              r"abhibhavak|अभिभावक|guardian|ki mummy|ka papa|ke papa",
    "student": r"student|स्टूडेंट|chhatra|chhatra|छात्र|छात्रा|bachcha|bachchi|बच्चा|बच्ची|padhta|padhti|पढ़ता|पढ़ती|"
               r"class \d|kaksha|कक्षा|school mein",
}
YES = re.compile(r"\b(haan|haa|han|ha|yes|yeah|yep|ji|ji haan|sahi|theek|thik|ok|okay|bilkul|correct|right|hmm)\b|हाँ|हां|जी|ठीक|सही|बिल्कुल", re.I)
NO = re.compile(r"\b(nahi|nahin|nai|no|nope|galat|wrong|mat)\b|नहीं|नही|गलत", re.I)
NAME_PATTERNS = [
    r"(?:mera naam|meraa naam|my name is|name is|naam hai|naam)\s+([A-Za-zऀ-ॿ]+(?:\s+[A-Za-zऀ-ॿ]+)?)",
    r"(?:main|mai|मैं|मै|i am|i'm|this is|im)\s+([A-Za-zऀ-ॿ]+(?:\s+(?!hoon|hun|hu|हूँ|हूं|ji|जी)[A-Za-zऀ-ॿ]+)?)\s*(?:hoon|hun|hu|हूँ|हूं|ji|जी|,|$|\s)",
    r"मेरा नाम\s+([ऀ-ॿ]+(?:\s+[ऀ-ॿ]+)?)",
]
STOP_NAMES = {"teacher", "student", "parent", "ek", "a", "the", "hoon", "hun", "hai", "mummy", "papa", "maa", "sir", "madam",
              "here", "yahan", "school", "class", "aapka", "aapki", "your", "ki", "ka", "ke", "naam", "name"}
CHILD_PATTERNS = [
    r"([A-Za-zऀ-ॿ]+)\s+(?:ki|ka|ke|की|का|के)\s+(?:mummy|mumm?i|maa|mother|papa|father|pita|mata|parent|abhibhavak|मम्मी|पापा|माँ|माता|पिता)",
    r"(?:child|son|daughter|beta|beti|bachcha|bachchi|बेटा|बेटी)(?:'s name is| ka naam| ki naam| का नाम| की नाम| is| hai)?\s+([A-Za-zऀ-ॿ]+)",
    r"(?:parent of|mother of|father of)\s+([A-Za-zऀ-ॿ]+)",
]


def _clean_name(n: str | None) -> str | None:
    if not n:
        return None
    parts = [p for p in re.split(r"\s+", n.strip(" ,.!?")) if p.lower() not in STOP_NAMES]
    name = " ".join(parts[:2]).strip()
    if not name or len(name) < 2:
        return None
    return name[:1].upper() + name[1:] if name.isascii() else name


def _lang(text: str) -> str:
    if re.search(r"[ऀ-ॿ]", text) or re.search(r"\b(main|mera|meri|hoon|hun|hai|naam|ki|ka|bachcha)\b", text.lower()):
        return "hinglish"
    return "en"


def rules_parse(text: str) -> dict:
    low = text.lower()
    role = None
    child_hit = any(re.search(p, text, re.I) for p in CHILD_PATTERNS)
    for r in ("parent", "teacher", "student"):
        if re.search(ROLE_WORDS[r], low):
            role = r
            break
    if child_hit and role != "teacher":
        role = "parent"
    name = None
    for pat in NAME_PATTERNS:
        m = re.search(pat, text, re.I)
        if m and _clean_name(m.group(1)):
            name = _clean_name(m.group(1))
            break
    child = None
    for pat in CHILD_PATTERNS:
        m = re.search(pat, text, re.I)
        if m:
            child = _clean_name(m.group(1))
            if child:
                break
    if name and child and name.lower() == child.lower():
        name = None
    return {"role": role, "name": name, "child": child, "language": _lang(text)}


SYSTEM = """You help someone sign in to a school learning app by voice. They speak English, Hindi or Hinglish; the \
transcript may have recognition errors. From what they said (and what was understood before), extract: role \
(student, teacher or parent; "mummy/papa/X ki maa" = parent; "main padhati hoon / sir / madam" = teacher), their own \
name as they said it, the child's name if a parent mentioned one, and the language they are speaking: "en" English, \
"hinglish" Hindi or a mix in Roman script, "hi" Hindi in Devanagari, "mr" Marathi, "bn" Bengali, "ta" Tamil, "te" Telugu, \
"kn" Kannada, "ml" Malayalam, "gu" Gujarati, "pa" Punjabi, "or" Odia (any dialect counts as its language). Also say \
whether the latest utterance is a yes, a no, or neither, in any language. Use null for anything not said."""


def llm_parse(text: str, known: dict) -> dict:
    out = llm.ask("agent", SYSTEM, json.dumps({"understood_so_far": known, "utterance": text}, ensure_ascii=False),
                  llm.obj(role=llm.nullable(llm.enum("student", "teacher", "parent")), name=llm.NSTR, child=llm.NSTR,
                          language=llm.enum(*LANG.ALL), answer=llm.enum("yes", "no", "neither")), max_tokens=300,
                  timeout=config.AGENT_TIMEOUT_S)
    out["name"] = _clean_name(out.get("name"))
    out["child"] = _clean_name(out.get("child"))
    return out


ROLE_HI = {"student": "student", "teacher": "teacher", "parent": "parent"}


def _reply(say: str, lang: str, state: dict, done: dict | None = None) -> dict:
    speak = verbalize(say, lang)
    out = {"say": say, "speak": speak, "lang": lang, "state": state, "done": done, "tts_lang": LANG.BCP.get(lang, "en-IN")}
    if lang in ("hinglish", "hi"):                 # browser Hindi voices read Devanagari far better than Roman Hinglish
        from ..voice import translit
        out["speak_deva"] = translit.to_devanagari(speak)
    return out


def identify(db: DB, text: str, state: dict | None = None, lang_hint: str | None = None) -> dict:
    """One spoken turn of signing in, in any supported Indian language. `state` is whatever the previous call returned;
    `lang_hint` (the screen's language) sets the language of the very first greeting."""
    users.ensure(db)
    st = dict(state or {})
    known = st.get("known") or {}
    text = (text or "").strip()
    answer = None
    p = rules_parse(text)
    heard = LANG.detect(text)
    # every language's own words for role, name and yes/no (Tamil, Telugu, Bengali, Marathi ...)
    if not p.get("role"):
        p["role"] = i18n.role_in(text)
    if not p.get("name"):
        p["name"] = i18n.name_in(text)
    yn = i18n.yes_no(text)
    if yn:
        answer = yn
    if heard:
        p["language"] = heard
    # Rules first: they answer in microseconds and handle the common turns ("Student", "haan", "Main Asha hoon").
    # The model is asked only when the rules found nothing useful in a non-trivial utterance.
    short_answer = bool(YES.search(text) or NO.search(text) or yn) and len(text.split()) <= 4
    rules_found = bool(p.get("role") or p.get("name") or p.get("child")) or short_answer
    awaiting_name = bool(known.get("role")) and not known.get("name")
    if not rules_found and awaiting_name and text and 1 <= len(text.split()) <= 3 and not re.search(r"\d", text):
        p["name"] = _clean_name(text)            # the reply to "What is your name?" is usually just the name
        rules_found = bool(p["name"])
    if not rules_found and text and llm.available("agent"):
        t0 = time.time()
        try:
            p = llm_parse(text, known)
            answer = p.pop("answer", None)
        except Exception:
            pass
        log.info("agent identify llm ms=%d", (time.time() - t0) * 1000)
    if answer is None:
        answer = "yes" if YES.search(text) and len(text.split()) <= 4 else "no" if NO.search(text) and len(text.split()) <= 4 else "neither"
    # the language follows the person: the latest clear utterance wins, then what we knew, then the screen's hint
    lang = (heard if heard and len(text.split()) >= 2 else None) or known.get("language") or (p.get("language") if text else None) \
        or (lang_hint if lang_hint in LANG.ALL else None) or "hinglish"
    hi = lang != "en"
    T = lambda key, **kw: i18n.say(key, lang, **kw)                    # noqa: E731
    R = lambda role: i18n.role_name(role, lang)                         # noqa: E731

    # waiting for a yes/no on what we read back
    if st.get("confirm") and answer in ("yes", "no"):
        c = st["confirm"]
        if answer == "no":
            return _reply(T("no_problem"), lang, {"known": {"language": lang}})
        if c.get("user_id"):
            u = users.get(db, c["role"], c["user_id"])
            return _reply(T("welcome", name=u["name"]), lang, {}, {"role": c["role"], "user": u})
        u = _create(db, c)
        return _reply(T("created", name=u["name"]), lang, {}, {"role": c["role"], "user": u})

    for k in ("role", "name", "child"):
        if p.get(k):
            known[k] = p[k]
    known["language"] = lang
    if not text and not (known.get("role") or known.get("name")):
        return _reply(T("hello"), lang, {"known": known})
    if not known.get("role"):
        return _reply(T("ask_role"), lang, {"known": known})
    if not known.get("name"):
        return _reply(T("ask_name"), lang, {"known": known})
    role, name = known["role"], known["name"]
    match = tools.find_student(db, name, [{"id": u["id"], "name": u["name"]} for u in users.list_users(db, role)])
    if match:
        say = T("confirm_existing", name=match["name"], role=R(role))
        return _reply(say, lang, {"known": known, "confirm": {"role": role, "user_id": match["id"]}})
    extra = ""
    child_id = None
    if role == "parent":
        if not known.get("child"):
            return _reply(T("ask_child", name=name), lang, {"known": known})
        kid = tools.find_student(db, known["child"])
        if not kid:
            return _reply(T("child_not_found", child=known["child"]), lang, {"known": {**known, "child": None}})
        child_id = kid["id"]
        extra = T("parent_of", child=kid["name"])
    say = T("confirm_new", name=name, role=R(role), extra=extra)
    return _reply(say, lang, {"known": known, "confirm": {"role": role, "name": name, "language": lang,
                                                          "child_id": child_id}})


def _create(db: DB, c: dict) -> dict:
    import time
    import uuid

    if c["role"] == "student":
        sid = f"s-{uuid.uuid4().hex[:8]}"
        db.x("INSERT INTO students(id, name, level, language, created_at) VALUES(?,?,?,?,?)",
             (sid, c["name"], "beginner", c.get("language") or "hinglish", time.time()))
        return users.get(db, "student", sid)
    return users.create(db, c["name"], c["role"], c.get("language") or "hinglish",
                        [c["child_id"]] if c.get("child_id") else None)
