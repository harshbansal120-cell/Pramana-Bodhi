"""The Parent Learning & Engagement Portal: understand, participate, support.

Every view here is read from the same records the student and teacher portals use: the learner model (mastery),
the attempt log and evidence ledger, misconception hypotheses, school attendance, homework and submissions, exams,
teacher notes, parent<->teacher messages and milestones. There is no separate parent-side data.

Principles the wording follows:
  * plain language, no jargon ("understands well" / "still learning" / "not practised yet", not "p=0.62");
  * evidence, hypotheses and unknowns are kept apart: "seen in 5 answers" vs "might be" vs "not enough answers yet";
  * never a label about the child (lazy, weak, a "type of learner"); compare the child only with their own past;
  * home activities need no phone, internet, books or purchases: a roti, coins, a glass of water, the local shop.

Linking a child is authorised: with the child's 4-digit school code (the same code as Basic Phone Mode) the link is
made at once; otherwise a request waits for the teacher's approval. Until then no report is shown.
"""
from __future__ import annotations

import json
import re
import time

from ..agent import messages as MSG, users
from ..db import DB
from ..guru import curriculum, memory, radar
from ..service import load_model, today
from . import ledger, motivation, parent as P, recovery

SCHEMA = """
CREATE TABLE IF NOT EXISTS family_link_requests(
  id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id TEXT, student_id TEXT, child_name TEXT, relation TEXT, status TEXT DEFAULT 'pending',
  created_at REAL, decided_at REAL, decided_by TEXT);
CREATE TABLE IF NOT EXISTS family_phones(parent_id TEXT PRIMARY KEY, phone TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS family_briefings(
  student_id TEXT, week TEXT, lang TEXT, data TEXT, created_at REAL, PRIMARY KEY(student_id, week, lang));
"""

# What each concept means, in words a parent can repeat at home
SIMPLE = {
    "m-frac-concept": ("A fraction is a part of a whole: 3/4 means the whole is cut into 4 equal parts and we take 3.",
                       "Fraction matlab poore ka hissa: 3/4 yaani cheez ke 4 barabar tukde, aur unme se 3 liye."),
    "m-frac-equiv": ("Different-looking fractions can be the same amount: half a roti is the same as 2 quarters.",
                     "Alag dikhne wale fraction barabar ho sakte hain: aadhi roti = 2 chauthai roti."),
    "m-frac-add": ("To add fractions, the pieces must be the same size first; then count the pieces.",
                   "Fraction jodne se pehle tukde ek jaise size ke karne padte hain; phir tukde giniye."),
    "m-frac-mul": ("Multiplying by a fraction means taking a part of something: half of a half is a quarter.",
                   "Fraction se guna matlab kisi cheez ka hissa lena: aadhe ka aadha = chauthai."),
    "m-frac-div": ("Dividing by a fraction asks 'how many of these pieces fit?': 2 ÷ 1/4 = 8 quarters fit in 2.",
                   "Fraction se bhaag matlab 'kitne tukde samaayenge?': 2 mein 1/4 wale 8 tukde."),
    "m-pct": ("Percent means 'out of 100': 10% of ₹200 is ₹20, because 10 out of every 100.",
              "Pratishat matlab 'har 100 mein': ₹200 ka 10% = ₹20, kyunki har 100 mein 10."),
    "m-pct-change": ("A percent change compares the change with the starting amount, not the new amount.",
                     "Pratishat badlaav mein badlaav ko shuru wali keemat se milate hain, nayi se nahi."),
    "m-lin-eq": ("An equation is a balance: whatever you do to one side, do to the other, until x is alone.",
                 "Equation ek taraazu hai: ek taraf jo karo, doosri taraf bhi karo, jab tak x akela na reh jaaye."),
    "m-word": ("Word problems are stories: find what is known, what is asked, then the step that connects them.",
               "Word problem ek kahani hai: kya pata hai, kya poocha hai, aur dono ko jodne wala step dhoondhiye."),
    "m-arith": ("Everyday adding, subtracting, multiplying and dividing.", "Roz ka jodna, ghatana, guna aur bhaag."),
}

# More no-device activities, so a family has a choice (the first per concept is in core/parent.py)
MORE_HOME = {
    "m-frac-concept": ("Share a fruit (banana, orange segments) equally and name each person's share as a fraction.",
                       "Ek phal (kela, santre ki phaanken) barabar baantiye aur har ek ke hisse ko fraction mein boliye."),
    "m-frac-equiv": ("Pour a measuring cup half full, then fill two quarter-cups: are they the same?",
                     "Ek cup aadha bhariye, phir do chauthai cup: kya dono barabar hain?"),
    "m-frac-add": ("Mix half a glass of water and a quarter glass: how much of a glass is it? Check by pouring.",
                   "Aadha glass aur chauthai glass paani milaiye: kitna glass hua? Daal kar dekhiye."),
    "m-frac-mul": ("Half the chapatis for 4 people: if each eats half, how many chapatis are eaten?",
                   "4 logon ke liye roti: har ek aadhi khaaye to kul kitni roti?"),
    "m-frac-div": ("How many half-glasses fill a jug of 3 glasses? Pour and count.",
                   "3 glass wale jug mein kitne aadhe-glass aayenge? Daal kar giniye."),
    "m-pct": ("Look at a price tag or a bill together: what is 10%? What is 50%?", "Saath mein koi bill dekhiye: 10% kitna? 50% kitna?"),
    "m-pct-change": ("Compare last month's and this month's electricity bill: by what percent did it change?",
                     "Pichhle aur is mahine ka bijli bill milaiye: kitne pratishat badla?"),
    "m-lin-eq": ("Balance game: 'I added 5 to a number and got 12. What was the number?' Take turns.",
                 "Taraazu khel: 'Kisi number mein 5 joda to 12 aaya. Number kya tha?' Baari baari se."),
    "m-word": ("While cooking, make up a question: 2 cups of rice for 4 people, how much for 6?",
               "Khaana banate hue sawaal banaiye: 4 logon ke liye 2 cup chawal, 6 ke liye kitne?"),
    "m-arith": ("Count change after a purchase at the shop together.", "Dukaan par kharidne ke baad bache paise saath mein giniye."),
}


def ensure(db: DB) -> None:
    """This module's own tables (links, phones, briefings) plus the shared ones it reads."""
    from ..school import store as sstore
    from . import store as cstore

    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()
    memory.ensure(db)
    cstore.ensure(db)
    sstore.ensure(db)
    MSG.ensure(db)


def _hi(lang: str) -> bool:
    return lang != "en"


def _name(db: DB, student_id: str) -> str:
    ensure(db)
    s = db.one("SELECT name FROM students WHERE id=?", (student_id,))
    if not s:
        raise KeyError(student_id)
    return s["name"].replace(" (demo)", "").split()[0]


def _cname(c: str) -> str:
    return curriculum.BY_ID.get(c, {}).get("name", c)


def _plain(p: float | None, n: int, hi: bool) -> str:
    """Mastery in everyday words (with how much evidence it rests on)."""
    if not n:
        return "abhi practice nahi kiya" if hi else "not practised yet"
    if n < 3:
        return "abhi kam jawab, pakka nahi keh sakte" if hi else "too few answers to say yet"
    if p >= 0.8:
        return "achhi tarah samajh gaya" if hi else "understands well"
    if p >= 0.55:
        return "samajh raha hai, thodi practice chahiye" if hi else "getting there, needs a little practice"
    return "abhi seekh raha hai, madad chahiye" if hi else "still learning, needs support"


def parent_reasons(reasons: list[str], name: str, lang: str = "en") -> list[str]:
    """The teacher-facing support reasons (school/insight.risk), rewritten in plain words for a parent.

    "a misconception persisted after re-teaching: ... persisted after 1 remediation(s)" is precise for a teacher and
    meaningless to a parent; the parent gets what it means for their child and what will help."""
    hi = _hi(lang)
    out = []
    for r in reasons or []:
        low = r.lower()
        m = re.match(r"(\d+) overdue assignment", low)
        a = re.search(r"attendance (\d+)%", low)
        f = re.search(r"accuracy fell from (\d+)% to (\d+)%", low)
        h = re.search(r"needs hints for most answers in (.+)$", low)
        if m:
            n = int(m.group(1))
            out.append(f"{name} ka {n} homework der se hai" if hi else f"{name} has {n} homework {'task' if n == 1 else 'tasks'} past the due date")
        elif a:
            out.append(f"{name} haal ke dinon mein {a.group(1)}% din school aaya" if hi else f"{name} came to school on {a.group(1)}% of recent school days")
        elif "misconception persisted" in low:
            out.append(f"{name} practice ke baad bhi ek maths idea mein uljha hai; teacher ki thodi alag se madad kaam aayegi" if hi else
                       f"{name} is still mixing up one maths idea even after practice; a little one-to-one help from the teacher would help")
        elif f:
            out.append(f"is hafte {name} ke jawab pehle se kam sahi rahe ({f.group(2)}%, pehle {f.group(1)}%)" if hi else
                       f"{name}'s answers were less often right this week ({f.group(2)}%, down from {f.group(1)}%)")
        elif h:
            out.append(f"{h.group(1)} mein {name} ko zyaadatar sawaalon par hint chahiye" if hi else f"{name} needs hints for most questions in {h.group(1)}")
        elif "no learning activity" in low:
            out.append((f"{name} ne pichhle hafte Guru ke saath practice nahi ki" if hi else f"{name} hasn't practised with Guru in the last week")
                       if "7 days" in low else (f"{name} ne abhi Guru ke saath practice shuru nahi ki" if hi else f"{name} hasn't started practising with Guru yet"))
        else:
            out.append(r)
    return out


def _table(db: DB, name: str) -> bool:
    return bool(db.one("SELECT name FROM sqlite_master WHERE name=?", (name,)))


# --------------------------------------------------------------------------- child linking (authorised)

def link_status(db: DB, parent_id: str) -> dict:
    ensure(db)
    kids = users.children_of(db, parent_id)
    reqs = db.q("SELECT id, child_name, relation, status, created_at FROM family_link_requests WHERE parent_id=? ORDER BY id DESC LIMIT 5",
                (parent_id,))
    return {"children": kids, "requests": reqs, "linked": bool(kids)}


def request_link(db: DB, parent_id: str, child_name: str, code: str | None = None, relation: str = "parent") -> dict:
    """Link with the child's 4-digit school code (immediate), or ask the teacher to approve (pending)."""
    ensure(db)
    from ..school import ivr, store

    ivr.ensure(db)
    store.ensure(db)
    name = (child_name or "").strip()
    code = re.sub(r"\D", "", code or "")[:4]
    if code:
        from .. import auth                       # 4-digit codes: guessing them must be slow
        auth.rate_limit(f"linkcode:{parent_id}", 8, 3600)
        row = db.one("SELECT student_id FROM school_phone_codes WHERE code=?", (code,))
        if not row:
            return {"ok": False, "status": "bad_code", "message": "That code was not found. Ask the class teacher for your child's 4-digit code."}
        sid = row["student_id"]
        sname = db.one("SELECT name FROM students WHERE id=?", (sid,))["name"]
        if name and name.lower().split()[0] not in sname.lower():
            return {"ok": False, "status": "name_mismatch", "message": "The code and the name don't match. Please check both."}
        _link(db, parent_id, sid)
        return {"ok": True, "status": "linked", "student": {"id": sid, "name": sname}}
    if not name:
        return {"ok": False, "status": "need_name", "message": "Please say or type your child's name."}
    matches = [r for r in db.q("SELECT id, name FROM students") if name.lower().split()[0] in r["name"].lower()]
    sid = matches[0]["id"] if len(matches) == 1 else None
    if db.one("SELECT 1 FROM family_link_requests WHERE parent_id=? AND lower(child_name)=lower(?) AND status='pending'", (parent_id, name)):
        return {"ok": True, "status": "pending", "message": "Your request is already with the teacher."}
    db.x("INSERT INTO family_link_requests(parent_id, student_id, child_name, relation, created_at) VALUES(?,?,?,?,?)",
         (parent_id, sid, name, relation, time.time()))
    return {"ok": True, "status": "pending",
            "message": "Request sent to the class teacher. You'll see the reports as soon as they approve. With your child's 4-digit code it is instant."}


def _link(db: DB, parent_id: str, student_id: str) -> None:
    ids = [k["id"] for k in users.children_of(db, parent_id)]
    if student_id not in ids:
        users.set_children(db, parent_id, ids + [student_id])


def pending_requests(db: DB) -> list[dict]:
    ensure(db)
    out = []
    for r in db.q("SELECT * FROM family_link_requests WHERE status='pending' ORDER BY id"):
        p = users.get(db, "parent", r["parent_id"]) or {}
        cands = [x for x in db.q("SELECT id, name FROM students") if r["child_name"].lower().split()[0] in x["name"].lower()]
        out.append({**r, "parent_name": p.get("name"), "candidates": cands})
    return out


def decide_request(db: DB, request_id: int, approve: bool, teacher_id: str | None = None, student_id: str | None = None) -> dict:
    ensure(db)
    r = db.one("SELECT * FROM family_link_requests WHERE id=?", (request_id,))
    if not r:
        raise KeyError(request_id)
    sid = student_id or r["student_id"]
    if approve:
        if not sid:
            raise ValueError("Choose which student this parent belongs to.")
        _link(db, r["parent_id"], sid)
    db.x("UPDATE family_link_requests SET status=?, student_id=?, decided_at=?, decided_by=? WHERE id=?",
         ("approved" if approve else "declined", sid, time.time(), teacher_id, request_id))
    return db.one("SELECT * FROM family_link_requests WHERE id=?", (request_id,))


# --------------------------------------------------------------------------- 1. overview

def overview(db: DB, student_id: str, lang: str = "en", parent_id: str | None = None) -> dict:
    """How is my child doing right now?"""
    from ..school import insight

    hi = _hi(lang)
    name = _name(db, student_id)
    school = insight.student_school_snapshot(db, student_id)
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    practised = [c for c in g.ids if model.s[c].n > 0 and c != "m-arith"]
    overall = round(sum(model.p_now(c, t) for c in practised) / len(practised), 3) if practised else None
    stand = ledger.standing(db, student_id)
    support = [x for x in stand if x["standing"] == "difficulty"]
    since = time.time() - 14 * 86400
    ach = [m for m in db.q("SELECT kind, text, ts FROM core_milestones WHERE student_id=? AND ts>=? ORDER BY ts DESC LIMIT 5", (student_id, since))] \
        if _table(db, "core_milestones") else []
    pid = parent_id or users_parent_any(db, student_id)
    msgs = [m for m in MSG.for_parent(db, pid, student_id) if m["direction"] == "to_parent"][:3] if pid else []
    updates = [{"text": f["text"], "from": f["from"], "when": f["when"]} for f in school["teacher_feedback"]] + \
              [{"text": m["text"], "from": m.get("teacher") or "Teacher", "when": m["when"]} for m in msgs]
    hw = school["homework"]
    att = school["attendance_last_30_days"]
    parts = []
    if overall is None:
        parts.append(f"{name} ne abhi Guru ke saath practice shuru nahi ki." if hi else f"{name} hasn't started practising with Guru yet.")
    else:
        good = len([x for x in stand if x["standing"] == "demonstrated" and x["concept_id"] != "m-arith"])
        parts.append((f"{name} ne {len(practised)} topic practice kiye: {good} achhi tarah samajh aaye, {len(practised) - good} abhi seekh raha hai."
                      if hi else f"{name} has practised {len(practised)} topic{'s' if len(practised) != 1 else ''}: {good} understood well, "
                      f"{len(practised) - good} still being learned."))
    if att["rate_pct"] is not None:
        parts.append(f"Pichhle 30 din haaziri {att['rate_pct']}%." if hi else f"Attendance over the last 30 days: {att['rate_pct']}%.")
    if hw["overdue"] or hw["pending"]:
        parts.append(f"{len(hw['overdue']) + len(hw['pending'])} homework baaki" + (f", {len(hw['overdue'])} der se." if hw["overdue"] else ".")
                     if hi else f"{len(hw['overdue']) + len(hw['pending'])} homework to do" + (f", {len(hw['overdue'])} overdue." if hw["overdue"] else "."))
    if support:
        parts.append(("Madad chahiye: " if hi else "Needs support with: ") + ", ".join(x["name"].lower() for x in support[:2]) + ".")
    if ach:
        parts.append(("Haal ki uplabdhi: " if hi else "Recent achievement: ") + ach[0]["text"] + ".")
    return {"child": name, "student_id": student_id,
            "progress": {"overall": overall, "overall_words": _plain(overall or 0, len(practised) * 3, hi) if practised else None,
                         "topics_practised": len(practised), "understood": len([x for x in stand if x["standing"] == "demonstrated"])},
            "attendance": att, "homework": hw, "upcoming_tests": school["upcoming_exams"], "achievements": ach,
            "teacher_updates": updates[:4], "needs_support": [{"name": x["name"], "evidence": x["evidence"], "latest": x["latest"]} for x in support[:3]],
            "intervention": {"recommended": school["needs_extra_support"], "reasons": parent_reasons(school["support_reasons"], name, lang)},
            "say": " ".join(parts)}


def users_parent_any(db: DB, student_id: str) -> str | None:
    r = db.one("SELECT parent_id FROM guardianships WHERE student_id=? LIMIT 1", (student_id,)) if _table(db, "guardianships") else None
    return r["parent_id"] if r else None


# --------------------------------------------------------------------------- 2. learning journey

def journey(db: DB, student_id: str, lang: str = "en") -> dict:
    """What is my child learning, and where are they struggling?"""
    hi = _hi(lang)
    name = _name(db, student_id)
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    stand = {x["concept_id"]: x for x in ledger.standing(db, student_id)}
    due = {r["name"] for r in radar.scan(db, student_id)["due"]}
    chapters: dict[str, list[dict]] = {}
    for c in g.ids:
        if c == "m-arith":
            continue
        st = model.s[c]
        x = stand.get(c, {})
        chapters.setdefault(curriculum.BY_ID[c]["topic"], []).append({
            "concept_id": c, "name": _cname(c), "mastery": round(model.p_now(c, t), 3) if st.n else None, "answers": st.n,
            "words": _plain(model.p_now(c, t), st.n, hi), "standing": x.get("standing", "not assessed"),
            "evidence": x.get("evidence"), "revise": _cname(c) in due, "simple": SIMPLE.get(c, ("", ""))[1 if hi else 0]})
    flat = [c for cs in chapters.values() for c in cs]
    understood = [c["name"] for c in flat if c["standing"] == "demonstrated"]
    revise = [c["name"] for c in flat if c["revise"]]
    struggling = [c["name"] for c in flat if c["standing"] == "difficulty"]
    mistakes = []
    for p in memory.profile(db, student_id):
        if p["status"] == "rejected":
            continue
        kind = {"confirmed": "observed", "resolved": "fixed", "open": "possible"}.get(p["status"], "possible")
        mistakes.append({"belief": p["belief"], "topic": p["concept"], "status": kind, "seen_in": p["items"],
                         "label": {"observed": "seen repeatedly (checked with follow-up questions)" if not hi else "baar baar dikha (follow-up se jaancha)",
                                   "fixed": "fixed now" if not hi else "ab theek ho gaya",
                                   "possible": "might be; not confirmed yet" if not hi else "ho sakta hai; abhi pakka nahi"}[kind]})
    weeks = recovery.weekly(db, student_id, 6)
    acc = [w["accuracy"] for w in weeks if w["accuracy"] is not None]
    trend = None
    if len(acc) >= 2:
        d = acc[-1] - acc[0]
        trend = "improving" if d > 0.05 else "steady" if d > -0.05 else "dipped"
    vs_self = None
    if len(weeks) >= 2 and weeks[-1]["accuracy"] is not None and weeks[-2]["accuracy"] is not None:
        vs_self = {"this_week": weeks[-1]["accuracy"], "last_week": weeks[-2]["accuracy"]}
    strengths = understood[:3]
    say = ((f"{name} ko achhi tarah aata hai: {', '.join(strengths).lower()}. " if strengths else "" if struggling else f"{name} ke baare mein abhi kam jaankari hai. ")
           + (f"Mehnat chahiye: {', '.join(struggling[:2]).lower()}. " if struggling else "")
           + (f"Dohraana chahiye: {', '.join(revise[:2]).lower()}. " if revise else "")) if hi else \
          ((f"{name} understands {', '.join(strengths).lower()} well. " if strengths else "" if struggling else f"There isn't much evidence about {name} yet. ")
           + (f"Needs work on {', '.join(struggling[:2]).lower()}. " if struggling else "")
           + (f"Due for revision: {', '.join(revise[:2]).lower()}. " if revise else ""))
    if trend:
        say += {"improving": "Pichhle hafton se behtar ho raha hai." if hi else "Improving over the past weeks.",
                "steady": "Pichhle hafton jaisa hi chal raha hai." if hi else "About the same as the past weeks.",
                "dipped": "Pichhle hafton se thoda neeche aaya hai." if hi else "A little lower than in previous weeks."}[trend]
    return {"child": name, "chapters": chapters, "understood": understood, "needs_revision": revise, "struggling": struggling,
            "mistakes": mistakes, "weekly": weeks, "trend": trend, "compared_with_self": vs_self, "strengths": strengths,
            "areas_needing_attention": struggling[:3],
            "evidence_note": ("Sirf bachche ke apne jawabon se. 'Ho sakta hai' ka matlab abhi pakka nahi; 'kam jawab' ka matlab abhi keh nahi sakte."
                              if hi else "Based only on your child's own answers. 'Might be' means not confirmed yet; 'too few answers' means we can't tell yet."),
            "say": say.strip()}


def why_struggling(db: DB, student_id: str, lang: str = "en") -> str:
    """'Why is he struggling in maths?': the observed gaps, with their evidence, and what is only a guess."""
    hi = _hi(lang)
    j = journey(db, student_id, lang)
    name = j["child"]
    obs = [m for m in j["mistakes"] if m["status"] == "observed"]
    poss = [m for m in j["mistakes"] if m["status"] == "possible"]
    parts = []
    if obs:
        m = obs[0]
        parts.append((f"Jo dikha hai: {m['topic'].lower()} mein {name} sochta hai ki {m['belief'].lower()}. Yeh {m['seen_in']} sawaalon mein dikha aur follow-up se pakka kiya."
                      if hi else f"What we've seen: in {m['topic'].lower()}, {name} believes that {m['belief'].lower()}. This showed up in {m['seen_in']} questions and was checked with follow-ups."))
    if j["struggling"]:
        parts.append((f"Mushkil topic: {', '.join(j['struggling'][:2]).lower()}." if hi else f"Topics that are hard right now: {', '.join(j['struggling'][:2]).lower()}."))
    if poss:
        parts.append((f"Ho sakta hai (abhi pakka nahi): {poss[0]['belief'].lower()}." if hi else f"A possibility, not confirmed yet: {poss[0]['belief'].lower()}."))
    if not parts:
        return (f"Abhi {name} mein koi pakki mushkil nahi dikhi. Jitna zyada practice karega, utna saaf pata chalega." if hi else
                f"No clear difficulty has shown up for {name} so far. More practice will make the picture clearer.")
    parts.append("Yeh kamzori nahi, bas ek galat samajh hai jo theek ho sakti hai." if hi else "This is a misunderstanding that can be fixed, not a lack of ability.")
    return " ".join(parts)


# --------------------------------------------------------------------------- 3. attendance

def attendance(db: DB, student_id: str, lang: str = "en", days: int = 60) -> dict:
    """Is my child regularly attending school?"""
    from ..school import store

    store.ensure(db)
    hi = _hi(lang)
    name = _name(db, student_id)
    since = store.today_str(time.time() - days * 86400)
    rows = db.q("SELECT day, status FROM school_attendance WHERE student_id=? AND day>=? ORDER BY day DESC", (student_id, since))
    weeks = []
    for w in range(7, -1, -1):
        a, b = store.today_str(time.time() - (w + 1) * 7 * 86400), store.today_str(time.time() - w * 7 * 86400)
        wk = [r for r in rows if a < r["day"] <= b]
        weeks.append({"week_ending": b, "marked": len(wk), "present": sum(1 for r in wk if r["status"] in ("present", "late")),
                      "rate": round(sum(1 for r in wk if r["status"] in ("present", "late")) / len(wk), 3) if wk else None})
    absences = [r["day"] for r in rows if r["status"] == "absent"]
    late = [r["day"] for r in rows if r["status"] == "late"]
    notes = [{"text": n["text"], "from": n["teacher"], "when": store.today_str(n["ts"])} for n in store.notes_for(db, student_id, True)
             if n.get("kind") in ("absence", "attendance")]
    pid = users_parent_any(db, student_id)
    notes += [{"text": m["text"], "from": "You" if not hi else "Aap", "when": m["when"]} for m in (MSG.for_parent(db, pid, student_id) if pid else [])
              if m["direction"] == "to_teacher" and (m["kind"] == "absence" or re.search(r"absent|bimaar|chhutti|sick|leave|nahi aa", m["text"], re.I))][:5]
    cu = recovery.catch_up(db, student_id, days=30)
    n = len(rows)
    rate = round(sum(1 for r in rows if r["status"] in ("present", "late")) / n, 3) if n else None
    rated = [w["rate"] for w in weeks if w["rate"] is not None]
    trend = None if len(rated) < 2 else ("better" if rated[-1] > rated[0] + 0.05 else "worse" if rated[-1] < rated[0] - 0.05 else "steady")
    if not n:
        say = "School ne abhi haaziri record nahi ki hai." if hi else "The school hasn't recorded attendance yet."
    else:
        say = (f"Pichhle {days} din: {n} mein se {n - len(absences)} din {name} school aaya" + (f", {len(absences)} din absent" if absences else "")
               + (f", {len(late)} din der se" if late else "") + ".") if hi else \
              (f"Last {days} days: {name} was in school {n - len(absences)} of {n} days" + (f", absent {len(absences)}" if absences else "")
               + (f", late {len(late)}" if late else "") + ".")
        if cu["missed_lessons"]:
            say += (f" Chhoote hue lesson: {', '.join(sorted({m['name'].lower() for m in cu['missed_lessons']})[:2])}." if hi
                    else f" Missed lessons: {', '.join(sorted({m['name'].lower() for m in cu['missed_lessons']})[:2])}.")
    return {"child": name, "days": days, "rate": rate, "records": rows[:60], "absences": absences, "late": late, "weekly": weeks,
            "trend": trend, "notes": notes, "missed": {"lessons": cu["missed_lessons"], "homework": cu["missed_homework"], "plan": cu["plan"]},
            "say": say}


def absence_info(db: DB, student_id: str, lang: str = "en") -> str:
    """'What happened when he was absent?'"""
    hi = _hi(lang)
    cu = recovery.catch_up(db, student_id, days=30)
    name = _name(db, student_id)
    if not cu["absent_days"]:
        return f"Pichhle mahine {name} ki koi chhutti record nahi hui." if hi else f"No absences were recorded for {name} in the last month."
    lessons = sorted({m["name"].lower() for m in cu["missed_lessons"]})
    hw = [h["title"] for h in cu["missed_homework"]]
    s = (f"{name} {len(cu['absent_days'])} din absent tha ({', '.join(cu['absent_days'][-3:])}). " if hi
         else f"{name} was absent {len(cu['absent_days'])} day(s) ({', '.join(cu['absent_days'][-3:])}). ")
    if lessons:
        s += (f"Us din class mein hua: {', '.join(lessons[:3])}. " if hi else f"The class covered: {', '.join(lessons[:3])}. ")
    if hw:
        s += (f"Chhoota homework: {', '.join(hw[:2])}. " if hi else f"Homework missed: {', '.join(hw[:2])}. ")
    todo = [p for p in cu["plan"] if p["status"] != "ok"]
    if todo:
        s += (f"Guru ke saath pehle {todo[0]['name'].lower()} dohraana achha rahega; {name} Guru se bole: 'main absent tha, kya chhoota?'" if hi
              else f"Catching up on {todo[0]['name'].lower()} with Guru first would help; {name} can tell Guru: 'I was absent, what did I miss?'")
    else:
        s += "Zaroori cheezein pehle se aati hain." if hi else "The important parts are already understood."
    return s.strip()


# --------------------------------------------------------------------------- 4. homework

def homework(db: DB, student_id: str, lang: str = "en") -> dict:
    """What homework does my child have, and how did the last ones go?"""
    from ..school import assign, store

    store.ensure(db)
    hi = _hi(lang)
    name = _name(db, student_id)
    rows = assign.for_student(db, student_id)
    out = []
    for a in rows:
        fb = db.one("SELECT feedback, submitted_at FROM school_submissions WHERE assignment_id=? AND student_id=?", (a["id"], student_id)) or {}
        due_day = store.today_str(a["due"]) if a["due"] else None
        out.append({**a, "due_day": due_day, "feedback": fb.get("feedback") or "", "on_time": bool(fb.get("submitted_at") and (not a["due"] or fb["submitted_at"] <= a["due"])),
                    "score_pct": round(a["score"] * 100) if a["score"] is not None else None})
    today_s = store.today_str()
    due_today = [a for a in out if a["due_day"] == today_s and a["status"] in ("not_started", "in_progress")]
    pending = [a for a in out if a["status"] in ("not_started", "in_progress") and not a["overdue"]]
    overdue = [a for a in out if a["overdue"]]
    done = [a for a in out if a["status"] in ("graded", "submitted", "needs_review")]
    revise = [r["name"] for r in radar.scan(db, student_id)["due"]][:3]
    if not out:
        say = f"{name} ko abhi koi homework nahi mila hai." if hi else f"{name} has no homework assigned right now."
    else:
        say = ((f"Aaj tak dena hai: {', '.join(a['title'] for a in due_today)}. " if due_today else "")
               + (f"Baaki: {', '.join(a['title'] for a in pending[:3])}. " if pending else "")
               + (f"Der se: {', '.join(a['title'] for a in overdue[:2])}. " if overdue else "")
               + (f"Pichhla jama kiya: {done[0]['title']}" + (f", {done[0]['score_pct']}%." if done[0]['score_pct'] is not None else ".") if done else "")) if hi else \
              ((f"Due today: {', '.join(a['title'] for a in due_today)}. " if due_today else "")
               + (f"To do: {', '.join(a['title'] for a in pending[:3])}. " if pending else "")
               + (f"Overdue: {', '.join(a['title'] for a in overdue[:2])}. " if overdue else "")
               + (f"Last handed in: {done[0]['title']}" + (f", {done[0]['score_pct']}%." if done[0]['score_pct'] is not None else ".") if done else ""))
        if not (due_today or pending or overdue):
            say = (f"Saara homework ho gaya hai. " if hi else "All homework is done. ") + say
    return {"child": name, "assignments": out, "due_today": due_today, "pending": pending, "overdue": overdue, "completed": done,
            "consistency": {"done": len(done), "on_time": sum(1 for a in done if a["on_time"]), "total": len(out)},
            "suggested_revision": revise, "say": say.strip()}


def compare_tests(db: DB, student_id: str, lang: str = "en") -> dict:
    """'Compare his last two tests': scores, and which topics changed."""
    hi = _hi(lang)
    name = _name(db, student_id)
    if not _table(db, "school_submissions"):
        rows = []
    else:
        rows = db.q("SELECT s.assignment_id, s.score, s.results, s.submitted_at, a.title, a.items FROM school_submissions s "
                    "JOIN school_assignments a ON a.id=s.assignment_id WHERE s.student_id=? AND s.score IS NOT NULL "
                    "ORDER BY s.submitted_at DESC LIMIT 2", (student_id,))
    if len(rows) < 2:
        return {"child": name, "tests": rows, "say": (f"{name} ke abhi do jaanche hue test nahi hain, isliye tulna nahi ho sakti." if hi else
                                                    f"{name} doesn't have two marked tests yet, so there's nothing to compare.")}

    def by_concept(r):
        items = json.loads(r["items"] or "[]")
        res = list(json.loads(r["results"] or "{}").values())
        acc: dict[str, list[float]] = {}
        for it, x in zip(items, res):
            if x.get("score") is not None and it.get("concept"):
                acc.setdefault(_cname(it["concept"]), []).append(x["score"])
        return {k: sum(v) / len(v) for k, v in acc.items()}

    new, old = rows[0], rows[1]
    cn, co = by_concept(new), by_concept(old)
    better = [k for k in cn if k in co and cn[k] > co[k] + 0.1]
    worse = [k for k in cn if k in co and cn[k] < co[k] - 0.1]
    d = round((new["score"] - old["score"]) * 100)
    say = (f"{old['title']}: {round(old['score'] * 100)}%, {new['title']}: {round(new['score'] * 100)}%. "
           + ("Sudhaar hua. " if d > 3 else "Thoda kam. " if d < -3 else "Lagbhag barabar. ")
           + (f"Behtar: {', '.join(better).lower()}. " if better else "") + (f"Dhyaan do: {', '.join(worse).lower()}." if worse else "")) if hi else \
          (f"{old['title']}: {round(old['score'] * 100)}%, then {new['title']}: {round(new['score'] * 100)}%. "
           + ("An improvement. " if d > 3 else "A little lower. " if d < -3 else "About the same. ")
           + (f"Better at {', '.join(better).lower()}. " if better else "") + (f"Watch {', '.join(worse).lower()}." if worse else ""))
    return {"child": name, "tests": [{"title": r["title"], "score_pct": round(r["score"] * 100)} for r in rows], "change_pct": d,
            "improved": better, "declined": worse, "say": say.strip()}


# --------------------------------------------------------------------------- 6. home learning

def home_learning(db: DB, student_id: str, lang: str = "en") -> dict:
    """How can I help my child learn even if I'm not a teacher? No phone, internet, books or purchases needed."""
    hi = _hi(lang)
    i = 1 if hi else 0
    name = _name(db, student_id)
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    stand = ledger.standing(db, student_id)
    focus = [x["concept_id"] for x in stand if x["standing"] == "difficulty"]
    focus += [x["concept_id"] for x in stand if x["standing"] in ("suspected", "partly demonstrated") and x["concept_id"] not in focus]
    st = None
    try:
        from . import state
        st = state.build(db, student_id).get("next")
    except Exception:
        st = None
    current = st.get("concept_id") if isinstance(st, dict) else None
    if current and current not in focus:
        focus.append(current)
    focus = [c for c in focus if c in P.HOME and c != "m-arith"][:3] or ["m-frac-concept"]
    cards = []
    for c in focus:
        acts = [P.HOME[c][i]] + ([MORE_HOME[c][i]] if c in MORE_HOME else [])
        cards.append({"concept_id": c, "concept": _cname(c), "simple": SIMPLE.get(c, ("", ""))[i], "activities": acts,
                      "mastery_words": _plain(model.p_now(c, t), model.s[c].n, hi), "no_device": True})
    tips = []
    for m in memory.profile(db, student_id):
        if m["status"] in ("confirmed", "open") and m["posterior"] >= 0.5:
            tips.append({"belief": m["belief"], "topic": m["concept"],
                         "tip": (f"Jab {name} yeh galti kare, seedha jawab mat bataiye; poochhiye 'kaise socha?' aur roti/sikkon se dikhaiye." if hi else
                                 f"When {name} makes this mistake, don't give the answer; ask 'how did you think?' and show it with a roti or coins."),
                         "certainty": "observed" if m["status"] == "confirmed" else "possible"})
    goals = [(f"Is hafte {cards[0]['concept'].lower()} ki ghar wali activity 2 baar kariye." if hi else f"Do the {cards[0]['concept'].lower()} home activity twice this week."),
             (f"{name} Guru ke saath 3 din 10 minute practice kare." if hi else f"{name} practises with Guru for 10 minutes on 3 days.")]
    say = (f"Ghar par {cards[0]['concept'].lower()} ke liye: {cards[0]['activities'][0]} " if hi else f"At home, for {cards[0]['concept'].lower()}: {cards[0]['activities'][0]} ") + \
          (f"Samjhaane ke liye: {cards[0]['simple']}" if hi else f"To explain it: {cards[0]['simple']}")
    return {"child": name, "cards": cards, "misconception_tips": tips[:3], "weekly_goals": goals,
            "note": ("Kisi phone, internet, kitaab ya kharidaari ki zaroorat nahi." if hi else "No phone, internet, books or purchases needed."), "say": say}


# --------------------------------------------------------------------------- 7. achievements

def achievements(db: DB, student_id: str, lang: str = "en") -> dict:
    """Celebrate improvement, not marks or rank."""
    hi = _hi(lang)
    name = _name(db, student_id)
    j = motivation.journey(db, student_id)
    since = time.time() - 21 * 86400
    improved = []
    for r in db.q("SELECT concept_id, MIN(ts) t0, MAX(ts) t1 FROM events WHERE student_id=? AND ts>=? GROUP BY concept_id", (student_id, since)):
        a = db.one("SELECT p_before FROM events WHERE student_id=? AND concept_id=? AND ts=? LIMIT 1", (student_id, r["concept_id"], r["t0"]))
        b = db.one("SELECT p_after FROM events WHERE student_id=? AND concept_id=? AND ts=? LIMIT 1", (student_id, r["concept_id"], r["t1"]))
        if a and b and a["p_before"] is not None and b["p_after"] is not None and b["p_after"] - a["p_before"] >= 0.15 and r["concept_id"] in curriculum.BY_ID:
            improved.append({"name": _cname(r["concept_id"]), "from": round(a["p_before"], 2), "to": round(b["p_after"], 2)})
    hw = homework(db, student_id, lang)["consistency"]
    from ..school import store
    praise = [{"text": n["text"], "from": n["teacher"], "when": store.today_str(n["ts"])} for n in store.notes_for(db, student_id, True)
              if re.search(r"good|well|great|excellent|improv|proud|shabaash|accha|badhiya|बढ़िया|शाबाश", n["text"], re.I)][:3] \
        if _table(db, "school_notes") else []
    items = []
    for m in j["milestones"][:6]:
        items.append({"kind": m["kind"], "text": m["text"], "when": store.today_str(m["ts"])})
    say = (f"{name} ki uplabdhiyan: " if hi else f"{name}'s achievements: ")
    bits = []
    if j["mastered"]:
        bits.append((f"{len(j['mastered'])} concept pakke" if hi else f"{len(j['mastered'])} concept(s) mastered"))
    if j["mistakes_no_longer_made"]:
        bits.append((f"{len(j['mistakes_no_longer_made'])} purani galti ab nahi karta" if hi else f"{len(j['mistakes_no_longer_made'])} old mistake(s) no longer made"))
    if improved:
        bits.append((f"{improved[0]['name'].lower()} mein sudhaar" if hi else f"improved in {improved[0]['name'].lower()}"))
    if hw["done"]:
        bits.append((f"{hw['on_time']} homework samay par" if hi else f"{hw['on_time']} homework on time"))
    say += ", ".join(bits) + "." if bits else ("abhi shuruaat hai; har practice ke saath yahan kuch judega." if hi else "just getting started; every practice adds something here.")
    return {"child": name, "milestones": items, "mastered": j["mastered"], "mistakes_fixed": j["mistakes_no_longer_made"], "improved": improved,
            "homework_consistency": hw, "teacher_praise": praise, "next_goal": j["next_goal"],
            "note": "Compared with your child's own past, never with other children." if not hi else "Sirf bachche ke apne pichhle kaam se tulna, doosron se nahi.",
            "say": say}


# --------------------------------------------------------------------------- 5. teacher communication

def communication(db: DB, parent_id: str, student_id: str, lang: str = "en") -> dict:
    from ..school import store

    hi = _hi(lang)
    _name(db, student_id)
    msgs = MSG.for_parent(db, parent_id, student_id)
    ann = []
    for e in store.upcoming_exams(db, student_id)[:3]:
        ann.append({"kind": "exam", "text": (f"{e['title']} {e['day']} ko" if hi else f"{e['title']} on {e['day']}")})
    from ..school import assign
    for a in assign.for_student(db, student_id)[:3]:
        if a["status"] == "not_started":
            ann.append({"kind": "homework", "text": (f"Naya homework: {a['title']}" if hi else f"New homework: {a['title']}")})
    for n in store.notes_for(db, student_id, True)[:3]:
        ann.append({"kind": "note", "text": n["text"], "from": n["teacher"]})
    meetings = [m for m in msgs if m["kind"] == "meeting"]
    return {"messages": msgs, "announcements": ann, "meeting_requests": meetings, "kinds": list(MSG.KINDS),
            "how": ("Boliye: 'teacher ko bataiye ki...' ya 'teacher se milna hai'. Bhejne se pehle main padh kar sunaungi." if hi else
                    "Say: 'tell the teacher that...' or 'I want to meet the teacher'. I'll read it back before sending.")}


# --------------------------------------------------------------------------- weekly parent briefing

def week_key(ts: float | None = None) -> str:
    return time.strftime("%G-W%V", time.localtime(ts or time.time()))


def briefing(db: DB, student_id: str, lang: str = "en", *, store_it: bool = True) -> dict:
    """The weekly briefing: learned, improved, still difficult, homework pending, what to do at home, and whether the
    teacher should step in. Short enough to listen to."""
    ensure(db)
    from ..school import insight

    hi = _hi(lang)
    name = _name(db, student_id)
    base = P.weekly(db, student_id, "hinglish" if hi else "en")
    ach = achievements(db, student_id, lang)
    hw = homework(db, student_id, lang)
    home = home_learning(db, student_id, lang)
    r = insight.risk(db, student_id)
    week_ago = time.time() - 7 * 86400
    improved = [x["name"] for x in ach["improved"]]
    new_ms = [m["text"] for m in db.q("SELECT text FROM core_milestones WHERE student_id=? AND ts>=?", (student_id, week_ago))] \
        if _table(db, "core_milestones") else []
    difficult = base["needs_support"]
    pend = [a["title"] for a in hw["pending"] + hw["overdue"]]
    intervene = r["level"] != "low"
    plain = parent_reasons(r["reasons"], name, lang)            # parents read what it means, not the teacher's diagnostics
    parts = []
    if hi:
        parts.append(f"{name} ki is hafte ki report.")
        parts.append(f"Seekha: {', '.join(base['learned']).lower()}." if base["learned"] else f"Is hafte {name} ne Guru ke saath practice nahi ki.")
        if improved:
            parts.append(f"Sudhaar: {', '.join(improved[:2]).lower()}.")
        if new_ms:
            parts.append(f"Uplabdhi: {new_ms[0]}.")
        if difficult:
            parts.append(f"Abhi mushkil: {', '.join(difficult[:2]).lower()}.")
        parts.append(f"Baaki homework: {', '.join(pend[:2])}." if pend else "Koi homework baaki nahi.")
        parts.append(f"Ghar par: {home['cards'][0]['activities'][0]}")
        parts.append("Teacher se baat karna achha rahega: " + "; ".join(plain[:2]) + "." if intervene else "Teacher ki alag madad ki abhi zaroorat nahi dikhti.")
    else:
        parts.append(f"{name}'s week.")
        parts.append(f"Learned: {', '.join(base['learned']).lower()}." if base["learned"] else f"{name} didn't practise with Guru this week.")
        if improved:
            parts.append(f"Improved: {', '.join(improved[:2]).lower()}.")
        if new_ms:
            parts.append(f"Achievement: {new_ms[0]}.")
        if difficult:
            parts.append(f"Still difficult: {', '.join(difficult[:2]).lower()}.")
        parts.append(f"Homework pending: {', '.join(pend[:2])}." if pend else "No homework pending.")
        parts.append(f"At home: {home['cards'][0]['activities'][0]}")
        parts.append("It would help to talk to the teacher: " + "; ".join(plain[:2]) + "." if intervene else "No extra teacher support seems needed right now.")
    out = {"child": name, "week": week_key(), "lang": lang, "learned": base["learned"], "improved": improved, "achievements": new_ms,
           "difficult": difficult, "homework_pending": pend, "home_activity": home["cards"][0],
           "teacher_intervention": {"recommended": intervene, "reasons": plain[:3]},
           "evidence_note": journey(db, student_id, lang)["evidence_note"], "say": " ".join(parts)}
    if lang not in ("en", "hinglish", "hi"):
        from ..guru import lingua
        tr = lingua.translate(out["say"], lang)
        out["say_translated"] = tr["text"] if tr.get("translated") else None
    if store_it:
        db.x("INSERT OR REPLACE INTO family_briefings(student_id, week, lang, data, created_at) VALUES(?,?,?,?,?)",
             (student_id, out["week"], lang, json.dumps(out, ensure_ascii=False), time.time()))
    return out


def past_briefings(db: DB, student_id: str, limit: int = 8) -> list[dict]:
    ensure(db)
    return [json.loads(r["data"]) for r in db.q("SELECT data FROM family_briefings WHERE student_id=? ORDER BY week DESC LIMIT ?", (student_id, limit))]


# --------------------------------------------------------------------------- phone (Basic Phone Mode for parents)

def set_phone(db: DB, parent_id: str, phone: str) -> None:
    ensure(db)
    digits = re.sub(r"\D", "", phone or "")[-10:]
    if digits:
        db.x("INSERT OR REPLACE INTO family_phones(parent_id, phone) VALUES(?,?)", (parent_id, digits))


def parent_by_phone(db: DB, phone: str) -> str | None:
    ensure(db)
    digits = re.sub(r"\D", "", phone or "")[-10:]
    r = db.one("SELECT parent_id FROM family_phones WHERE phone=?", (digits,)) if digits else None
    return r["parent_id"] if r else None

