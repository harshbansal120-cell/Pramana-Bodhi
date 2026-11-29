"""Classroom Mode and group practice: one device runs the lesson for a whole class or a small group.

"Pramana, aaj Class 6 ko fractions padhana hai" opens a session on the teacher's device (or a shared tablet):

    1. Guru explains on the big screen (the explainer: story, pictures, a worked example);
    2. asks the whole class one checked question;
    3. the teacher says who answered what ("Aarav ne kaha 3 by 5", "Diya and Kabir say 50", "group 2: 7");
    4. each named student's answer goes to THEIR profile (diagnosis, mastery, attempt log), group answers to the tally;
    5. "answers dikhao" reveals the tally: how many were right, which misconceptions appeared and who showed them;
    6. "agla sawal" moves on, harder or easier depending on how the class did; "khatam" ends with a summary.

A shared device never means shared records: every answer is stored under the student who gave it.
"""
from __future__ import annotations

import random
import re
import time

from ..agent import tools
from ..db import DB
from ..guru import attempts, curriculum, memory, misconceptions as M, problems as P, teach
from ..guru.diagnosis import classify
from ..guru.spoken import fmt, read
from ..service import load_model, save_updates, today
from . import store

START_RE = re.compile(r"classroom mode|class mode|(class|kaksha|bachchon)\s*(\d+)?\s*(ko|ke saath)\s*.*(padha|sikha|teach)|"
                      r"(teach|padhana|padhao)\b.*\b(class|whole class|poori class)|start (a )?class (lesson|session)|group practice", re.I)
REVEAL_RE = re.compile(r"\b(reveal|show (the )?answers?|answers? dikhao|jawab dikhao|results?|kitne sahi|how many (got it|were right))\b", re.I)
NEXT_RE = re.compile(r"\b(next( question)?|agla( sawal)?|agli|another question|ek aur sawal|aage badho)\b", re.I)
END_RE = re.compile(r"\b(end (the )?(class|session|lesson)|stop classroom mode|class khatam|khatam karo|session band|band karo)\b", re.I)
EXPLAIN_RE = re.compile(r"\b(explain|samjhao|samjha do|picture dikhao|visual|teach it|padhao)\b", re.I)
SAYS_RE = re.compile(r"\b(says?|said|ne kaha|bola|boli|bole|answered|ka jawab|answer is|:)\b", re.I)


def _key(owner: str) -> str:
    return f"school:live:{owner}"


def get(db: DB, owner: str) -> dict | None:
    return db.get_kv(_key(owner))


def _public(s: dict) -> dict:
    pr = P.Problem.from_dict(s["problem"]) if s.get("problem") else None
    out = {k: s.get(k) for k in ("owner", "class_id", "class_name", "concept", "concept_name", "round", "lang", "revealed", "card",
                                 "history", "students", "started", "join_code")}
    out["question"] = pr.text if pr else None
    out["answers"] = [{"who": a["who"], "student_id": a.get("student_id"), "heard": a["heard"], "correct": a["correct"],
                       "misconception": a.get("misconception_name")} for a in s.get("answers", [])]
    if s.get("revealed") and pr:
        out["solution"] = P.solution(pr, s["lang"])
        out["key"] = fmt(pr.key)
        out["tally"] = tally(s)
    return out


def start(db: DB, owner: str, concept: str | None, class_id: str | None = None, lang: str = "en", students: list[dict] | None = None,
          seed: int | None = None) -> dict:
    store.ensure(db)
    concept = concept or "m-frac-add"
    if concept not in curriculum.BY_ID:
        raise KeyError(concept)
    roster = students if students is not None else (store.roster(db, class_id) if class_id else [])
    s = {"owner": owner, "class_id": class_id, "class_name": store.get_class(db, class_id)["name"] if class_id else None,
         "concept": concept, "concept_name": curriculum.BY_ID[concept]["name"], "lang": lang, "round": 0, "difficulty": 1,
         "students": [{"id": r["id"], "name": r["name"]} for r in roster], "answers": [], "history": [], "revealed": False,
         "started": time.time(), "seed": seed if seed is not None else int(time.time()), "asked": []}
    s["card"] = teach.designed(concept, lang, "kitchen", seed=s["seed"])
    # group tablets join this session with a short code shown on the projector, and send their answers to it
    rng = random.Random(f"{owner}:{s['started']}")
    for _ in range(50):
        code = f"{rng.randint(1000, 9999)}"
        if not db.get_kv(f"school:livecode:{code}"):
            break
    s["join_code"] = code
    db.set_kv(f"school:livecode:{code}", owner)
    _new_question(s)
    db.set_kv(_key(owner), s)
    return _public(s)


def join(db: DB, code: str) -> dict:
    """A group tablet joins the teacher's classroom session by its code."""
    owner = db.get_kv(f"school:livecode:{(code or '').strip()}")
    s = get(db, owner) if owner else None
    if not s:
        raise KeyError("no classroom session with that code")
    return _public(s)


def _new_question(s: dict) -> None:
    rng = random.Random(s["seed"] + s["round"])
    pr = P.make(s["concept"], s["difficulty"], "neutral", s["lang"], rng, avoid=s.get("asked"))
    s["asked"] = (s.get("asked") or []) + [pr.params]
    s["problem"], s["answers"], s["revealed"] = pr.to_dict(), [], False
    s["round"] += 1


def _who(db: DB, s: dict, phrase: str) -> list[dict]:
    """Names (or 'group 2') in the phrase -> [{'who', 'student_id'?}] matched against the class roster."""
    phrase = phrase.strip(" ,.:")
    g = re.search(r"(group|team|toli)\s*(\w+)", phrase, re.I)
    if g:
        return [{"who": f"Group {g.group(2)}", "student_id": None}]
    pool = s["students"] or db.q("SELECT id, name FROM students")
    out = []
    for part in re.split(r",|\band\b|\baur\b|&", phrase):
        part = re.sub(r"(?i)\b(ne|says?|said|bola|boli|ka|ki|ke|answer|jawab)\b", "", part).strip()
        if not part:
            continue
        st = tools.find_student(db, part, pool)
        if st:
            out.append({"who": st["name"], "student_id": st["id"]})
    return out


def record(db: DB, owner: str, who_text: str, answer_text: str) -> dict:
    s = get(db, owner)
    if not s:
        raise KeyError("no classroom session")
    pr = P.Problem.from_dict(s["problem"])
    people = _who(db, s, who_text)
    if not people:
        raise ValueError(f"I couldn't find '{who_text.strip()}' in this class")
    ev = classify(pr, answer_text)
    if ev.kind in ("no_number",):
        raise ValueError("I couldn't hear a number in that answer")
    misc = ev.matches[0] if ev.matches else None
    for person in people:
        s["answers"] = [a for a in s["answers"] if a["who"] != person["who"]]     # a corrected answer replaces the old one
        entry = {"who": person["who"], "student_id": person["student_id"], "heard": fmt(read(answer_text).answer) if read(answer_text).answer is not None else answer_text,
                 "correct": ev.kind == "correct", "misconception": misc, "misconception_name": M.BY_ID[misc].name if misc else None}
        s["answers"].append(entry)
        s.setdefault("all_answers", []).append(entry)
        sid = person["student_id"]
        if sid:                                            # individual records, even on a shared device
            diag = memory.load_diagnoser(db, sid)
            diag.update(pr, ev, answer_text)
            memory.save_diagnoser(db, sid, diag)
            attempts.record(db, sid, pr, ev, "classroom", answer_text, s["lang"])
            model = load_model(db, sid, curriculum.graph())
            sc = 1.0 if ev.kind == "correct" else 0.0
            ups = model.observe(pr.concept, sc, "numeric", pr.difficulty, today(), weight=0.7)
            save_updates(db, sid, model, ups, "classroom", sc, answer_text)
    db.set_kv(_key(owner), s)
    return {**_public(s), "recorded": [p["who"] for p in people], "correct": ev.kind == "correct"}


def tally(s: dict) -> dict:
    ans = s.get("answers", [])
    by_value: dict[str, list[str]] = {}
    for a in ans:
        by_value.setdefault(a["heard"], []).append(a["who"])
    misc: dict[str, dict] = {}
    for a in ans:
        if a.get("misconception"):
            m = misc.setdefault(a["misconception"], {"id": a["misconception"], "name": a["misconception_name"], "who": []})
            m["who"].append(a["who"])
    return {"answered": len(ans), "correct": sum(1 for a in ans if a["correct"]),
            "values": [{"value": v, "who": w} for v, w in sorted(by_value.items(), key=lambda x: -len(x[1]))],
            "misconceptions": sorted(misc.values(), key=lambda m: -len(m["who"]))}


def reveal(db: DB, owner: str) -> dict:
    s = get(db, owner)
    if not s:
        raise KeyError("no classroom session")
    s["revealed"] = True
    t = tally(s)
    pr = P.Problem.from_dict(s["problem"])
    s["history"].append({"round": s["round"], "question": pr.text, "answered": t["answered"], "correct": t["correct"],
                         "misconceptions": [m["name"] for m in t["misconceptions"]]})
    db.set_kv(_key(owner), s)
    out = _public(s)
    if t["misconceptions"]:
        top = t["misconceptions"][0]
        out["remedy"] = M.remedy(M.BY_ID[top["id"]], pr.params, s["lang"])
    from ..core import lesson_plan
    out["advice"] = lesson_plan.adapt(out)                  # the lesson plan adapts to how the class actually did
    return out


def next_question(db: DB, owner: str) -> dict:
    s = get(db, owner)
    if not s:
        raise KeyError("no classroom session")
    t = tally(s)
    if t["answered"]:
        rate = t["correct"] / t["answered"]
        s["difficulty"] = min(3, s["difficulty"] + 1) if rate >= 0.7 else max(1, s["difficulty"] - 1) if rate < 0.4 else s["difficulty"]
    _new_question(s)
    db.set_kv(_key(owner), s)
    return _public(s)


def end(db: DB, owner: str) -> dict:
    s = get(db, owner)
    if not s:
        raise KeyError("no classroom session")
    if s.get("answers") and not s.get("revealed"):
        reveal(db, owner)
        s = get(db, owner)
    db.set_kv(_key(owner), None)
    from ..core import events
    events.on_lesson_end(db, s)
    if s.get("join_code"):
        db.set_kv(f"school:livecode:{s['join_code']}", None)
    h = s["history"]
    total = sum(x["answered"] for x in h)
    right = sum(x["correct"] for x in h)
    misc: dict[str, int] = {}
    for x in h:
        for m in x["misconceptions"]:
            misc[m] = misc.get(m, 0) + 1
    return {"ended": True, "rounds": len(h), "answers": total, "correct": right, "concept_name": s["concept_name"],
            "common_misconceptions": sorted(misc, key=lambda k: -misc[k])[:3]}


# --------------------------------------------------------------------------- voice

def split_answer(text: str) -> tuple[str | None, str | None]:
    """'Aarav ne kaha teen bata chaar' -> ('Aarav', 'teen bata chaar'); 'group 2 says 50' -> ('group 2', '50')."""
    g = re.match(r"\s*((?:group|team|toli)\s*\w+)\s*(?:says?|said|ne kaha|bola|:|-)?\s*(.+)", text, re.I)
    if g and read(g.group(2)).answer is not None:
        return g.group(1), g.group(2)
    toks = text.split()
    for i, tok in enumerate(toks):
        if i and read(" ".join(toks[i:])).answer is not None and read(tok.strip(":,.")).numbers:
            who = " ".join(toks[:i])
            who = SAYS_RE.split(who)[0] if SAYS_RE.search(who) else who
            return who.strip(" :,-") or None, " ".join(toks[i:])
    return None, None


def handle_utterance(db: DB, owner: str, text: str, lang: str = "en", class_hint: dict | None = None) -> dict:
    """One spoken classroom command -> {say, live?}. Used by the agent brain and by the classroom screen."""
    s = get(db, owner)
    # a running session keeps its language unless this utterance is clearly English (short commands are ambiguous)
    hi = (s["lang"] != "en" and not (lang == "en" and len(text.split()) >= 5)) if s else lang != "en"
    low = text.lower()
    if not s or (START_RE.search(text) and not SAYS_RE.search(text)):
        concept = next((c["id"] for c in curriculum.CONCEPTS if c["name"].lower() in low), None) or curriculum.match_topic(low)
        live = start(db, owner, concept, (class_hint or {}).get("id"), "hinglish" if hi else "en")
        intro = teach.spoken_summary(live["card"], 2)
        say = ((f"Classroom mode shuru. Aaj {live['concept_name'].lower()}. " if hi else f"Classroom mode is on: {live['concept_name'].lower()}. ")
               + intro + (" Poori class se sawaal: " if hi else " Question for the whole class: ") + live["question"]
               + (" Jawab aise bataiye: 'Aarav ne kaha 3 by 5'." if hi else " Tell me answers like: 'Aarav says 3 by 5'."))
        return {"say": say, "live": live}
    if END_RE.search(text):
        r = end(db, owner)
        say = (f"Class khatam. {r['rounds']} sawaal, {r['answers']} jawab, {r['correct']} sahi." if hi else
               f"Session ended: {r['rounds']} questions, {r['answers']} answers, {r['correct']} correct.")
        if r["common_misconceptions"]:
            say += (" Sabse aam galti: " if hi else " Most common misconception: ") + r["common_misconceptions"][0].lower() + "."
        return {"say": say, "live": None, "summary": r}
    if REVEAL_RE.search(text):
        live = reveal(db, owner)
        t = live["tally"]
        say = (f"{t['answered']} mein se {t['correct']} sahi. Sahi jawab {live['key']}." if hi else
               f"{t['correct']} of {t['answered']} got it right. The answer is {live['key']}.")
        if t["misconceptions"]:
            m = t["misconceptions"][0]
            say += (f" {len(m['who'])} ne yeh galti ki: {m['name'].lower()}. " if hi else f" {len(m['who'])} showed this misconception: {m['name'].lower()}. ") + (live.get("remedy") or "")
        if live.get("advice"):
            say += " " + live["advice"]["say"]
        return {"say": say, "live": live}
    if NEXT_RE.search(text):
        live = next_question(db, owner)
        return {"say": ("Agla sawaal: " if hi else "Next question: ") + live["question"], "live": live}
    if EXPLAIN_RE.search(text) and not read(text).answer:
        card = teach.designed(s["concept"], s["lang"], "kitchen", seed=s["round"])
        s["card"] = card
        db.set_kv(_key(owner), s)
        return {"say": teach.spoken_summary(card, 4), "live": _public(s)}
    # "<name(s)> says <answer>" / "<name>: <answer>" / "Aarav 3 by 5"
    who, answer = split_answer(text)
    if who and answer:
        try:
            live = record(db, owner, who, answer)
        except ValueError as e:
            return {"say": str(e) + (". Naam phir se boliye." if hi else ". Please say the name again."), "live": _public(s)}
        n = len(live["answers"])
        say = (f"{', '.join(live['recorded'])}: likh liya. {n} jawab aa gaye." if hi else f"Got it for {', '.join(live['recorded'])}. {n} answers so far.")
        return {"say": say, "live": live}
    return {"say": ("Kisne kya jawab diya, boliye. Ya: answers dikhao, agla sawaal, khatam." if hi else
                    "Tell me who answered what, or say: show answers, next question, or end the class."), "live": _public(s)}
