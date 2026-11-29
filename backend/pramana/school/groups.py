"""Group practice and short individual assessments on one shared tablet (3-5 students, taking turns).

    "Group mein Aarav, Diya aur Kabir hain, fractions practice karo"
        -> Guru asks Aarav, then Diya, then Kabir, each a question pitched at THEIR level (from their own learner
           model); each answer is saved to that student's profile; friends may help, but the named student answers.
    "Har ek ka chhota test lo" (assessment)
        -> each student in turn gets a few questions with no hints; their score goes to their own record.

Peer learning without shared records: the group shares a screen, never a profile.
"""
from __future__ import annotations

import random
import re
import time

from ..agent import tools
from ..db import DB
from ..guru import attempts, curriculum, memory, misconceptions as M, problems as P
from ..guru.diagnosis import classify
from ..guru.spoken import fmt
from ..service import load_model, save_updates, today

START_RE = re.compile(r"group (practice|mein|me|session)|(group|toli) (banao|bana do|shuru)|practice (together|in a group)|"
                      r"(har ek|everyone|each student|sabka|sab ka).*(test|assessment|turn)|(chhota|short|quick) test", re.I)
ASSESS_RE = re.compile(r"\b(test|assessment|quiz|pariksha|jaanch)\b", re.I)
SKIP_RE = re.compile(r"\b(skip|pass|chhodo|agla bachcha|next student|next person)\b", re.I)
END_RE = re.compile(r"\b(end|stop|khatam|band karo|bas)\b.*\b(group|practice|test|session)?\b", re.I)
HINT_RE = re.compile(r"\b(hint|madad|help)\b", re.I)


def _key(owner: str) -> str:
    return f"school:group:{owner}"


def get(db: DB, owner: str) -> dict | None:
    return db.get_kv(_key(owner))


def _name(m: dict) -> str:
    return m["name"].replace(" (demo)", "").split()[0]


def _ask(db: DB, s: dict) -> None:
    m = s["members"][s["turn"]]
    model = load_model(db, m["id"], curriculum.graph())
    d = model.pick_difficulty(s["concept"], "numeric", today())          # pitched at this student's level
    rng = random.Random(f"{s['seed']}:{s['asked']}")
    pr = P.make(s["concept"], d, "neutral", s["lang"], rng, avoid=s.get("avoid"))
    s["avoid"] = (s.get("avoid") or [])[-20:] + [pr.params]
    s["problem"], s["asked"] = pr.to_dict(), s["asked"] + 1


def _public(s: dict) -> dict:
    m = s["members"][s["turn"]] if s.get("members") else None
    pr = P.Problem.from_dict(s["problem"]) if s.get("problem") else None
    return {"owner": s["owner"], "mode": s["mode"], "concept": s["concept"], "concept_name": curriculum.BY_ID[s["concept"]]["name"],
            "members": [{"id": x["id"], "name": x["name"], "score": x["score"], "answered": x["answered"]} for x in s["members"]],
            "current": {"id": m["id"], "name": m["name"]} if m else None, "question": pr.text if pr else None,
            "per_student": s.get("per_student"), "done": s.get("done", False), "lang": s["lang"]}


def start(db: DB, owner: str, members: list[dict], concept: str | None = None, mode: str = "practice", per_student: int = 3,
          lang: str = "en", seed: int | None = None) -> dict:
    if not 1 <= len(members) <= 8:
        raise ValueError("a group needs 1 to 8 students")
    concept = concept if concept in curriculum.BY_ID else "m-frac-add"
    s = {"owner": owner, "mode": "assessment" if mode == "assessment" else "practice", "concept": concept, "lang": lang,
         "members": [{"id": m["id"], "name": m["name"], "score": 0, "answered": 0} for m in members], "turn": 0, "asked": 0,
         "per_student": per_student if mode == "assessment" else None, "seed": seed if seed is not None else int(time.time()),
         "started": time.time()}
    _ask(db, s)
    db.set_kv(_key(owner), s)
    return _public(s)


def _rotate(s: dict) -> bool:
    """Next student's turn; returns False when an assessment is complete."""
    if s["mode"] == "assessment" and all(m["answered"] >= s["per_student"] for m in s["members"]):
        return False
    for _ in range(len(s["members"])):
        s["turn"] = (s["turn"] + 1) % len(s["members"])
        if s["mode"] != "assessment" or s["members"][s["turn"]]["answered"] < s["per_student"]:
            return True
    return False


def answer(db: DB, owner: str, text: str) -> dict:
    s = get(db, owner)
    if not s or s.get("done"):
        raise KeyError("no group session")
    hi = s["lang"] != "en"
    m = s["members"][s["turn"]]
    pr = P.Problem.from_dict(s["problem"])
    ev = classify(pr, text)
    if ev.kind in ("no_number", "speech", "unclear_audio"):
        return {**_public(s), "say": (f"{_name(m)}, number phir se bolo." if hi else f"{_name(m)}, please say the number again.")}
    diag = memory.load_diagnoser(db, m["id"])
    diag.update(pr, ev, text)
    memory.save_diagnoser(db, m["id"], diag)
    attempts.record(db, m["id"], pr, ev, "group", text, s["lang"])
    model = load_model(db, m["id"], curriculum.graph())
    sc = 1.0 if ev.kind == "correct" else 0.0
    save_updates(db, m["id"], model, model.observe(pr.concept, sc, "numeric", pr.difficulty, today(), weight=0.8 if s["mode"] == "practice" else 1.0,
                                                   learn=s["mode"] == "practice"), f"group_{s['mode']}", sc, text)
    m["answered"] += 1
    m["score"] += int(sc)
    if s["mode"] == "assessment":
        fb = "Theek hai, likh liya." if hi else "Thank you, noted."           # no feedback during a test
    elif ev.kind == "correct":
        fb = f"Shabaash {_name(m)}, bilkul sahi!" if hi else f"Well done {_name(m)}, that's right!"
    elif ev.matches:
        fb = (f"{_name(m)}, poora nahi. " if hi else f"Not quite, {_name(m)}. ") + M.remedy(M.BY_ID[ev.matches[0]], pr.params, s["lang"])
    else:
        fb = (f"{_name(m)}, poora nahi. " if hi else f"Not quite, {_name(m)}. ") + P.solution(pr, s["lang"])
    if not _rotate(s):
        s["done"] = True
        db.set_kv(_key(owner), s)
        return {**_public(s), "say": fb + " " + summary_text(s), "summary": summary(s)}
    _ask(db, s)
    db.set_kv(_key(owner), s)
    nxt = s["members"][s["turn"]]
    q = P.Problem.from_dict(s["problem"]).text
    return {**_public(s), "say": f"{fb} {_name(nxt)}, " + (f"ab tumhari baari: {q}" if hi else f"your turn: {q}"), "correct": sc == 1.0}


def skip(db: DB, owner: str) -> dict:
    s = get(db, owner)
    if not s:
        raise KeyError("no group session")
    _rotate(s)
    _ask(db, s)
    db.set_kv(_key(owner), s)
    nxt = s["members"][s["turn"]]
    q = P.Problem.from_dict(s["problem"]).text
    return {**_public(s), "say": (f"{_name(nxt)}, tumhari baari: {q}" if s["lang"] != "en" else f"{_name(nxt)}, your turn: {q}")}


def summary(s: dict) -> list[dict]:
    return [{"name": m["name"], "score": m["score"], "answered": m["answered"]} for m in s["members"]]


def summary_text(s: dict) -> str:
    hi = s["lang"] != "en"
    parts = ", ".join(f"{_name(m)} {m['score']}/{m['answered']}" for m in s["members"])
    return (f"Group khatam: {parts}. Sabki progress alag-alag save ho gayi." if hi else
            f"Group finished: {parts}. Everyone's progress is saved to their own profile.")


def end(db: DB, owner: str) -> dict:
    s = get(db, owner)
    if not s:
        raise KeyError("no group session")
    db.set_kv(_key(owner), None)
    return {"ended": True, "summary": summary(s), "say": summary_text(s)}


def handle_utterance(db: DB, owner: str, text: str, roster: list[dict], lang: str = "en") -> dict:
    """Voice for group sessions: start (with names), answers (from whoever's turn it is), skip, hint, end."""
    s = get(db, owner)
    hi = (s["lang"] != "en") if s else lang != "en"
    if not s or (START_RE.search(text) and not re.search(r"\d", text)):
        names = [st for st in (tools.find_student(db, n, roster) for n in re.split(r",|\band\b|\baur\b|&|\bmein\b|\bhain\b|\bgroup\b", text)
                               if n.strip() and len(n.strip()) > 1) if st]
        uniq = list({m["id"]: m for m in names}.values()) or roster[:4]
        if not uniq:
            raise ValueError("no students on this device")
        concept = next((c["id"] for c in curriculum.CONCEPTS if c["name"].lower() in text.lower()), None) or curriculum.match_topic(text.lower())
        mode = "assessment" if ASSESS_RE.search(text) else "practice"
        g = start(db, owner, uniq, concept, mode, lang="hinglish" if hi else "en")
        first = _name(g["members"][0])
        say = ((f"Group {'test' if mode == 'assessment' else 'practice'}: {', '.join(_name(m) for m in g['members'])}. Baari-baari jawab do. {first}, pehla sawaal: "
                if hi else f"Group {'test' if mode == 'assessment' else 'practice'} with {', '.join(_name(m) for m in g['members'])}. Take turns. {first}, first question: ")
               + g["question"])
        return {**g, "say": say}
    if END_RE.search(text) and not re.search(r"\d", text):
        return end(db, owner)
    if SKIP_RE.search(text):
        return skip(db, owner)
    if HINT_RE.search(text) and s["mode"] == "practice":
        return {**_public(s), "say": P.hint(P.Problem.from_dict(s["problem"]), s["lang"])}
    return answer(db, owner, text)
