"""Parent voice commands for the Parent Portal (plugged into core/voice.py, so the AI planner, the rules fallback and the
meaning matcher all know them).

    parent_overview   "Mera bachcha kaisa chal raha hai abhi?" -> learning, attendance, homework, achievements, support
    child_journey     "Woh kya seekh raha hai?" -> chapter-wise understanding, revision due, mistakes (evidence vs guesses)
    why_struggling    "Maths mein mushkil kyun ho rahi hai?" -> observed gaps with their evidence; what is only a guess
    attendance_report "Kya woh roz school jaata hai?" -> attendance, absences, late days, trend
    absence_info      "Jab woh absent tha tab kya hua?" -> missed lessons, homework, catch-up plan
    homework_status   "Aaj kya homework hai?" -> due today, pending, overdue, last marks, feedback
    compare_tests     "Pichhle do test ki tulna karo" -> scores and topics that changed
    home_learning     "Ghar par main kya karaun?" -> no-device activities for the child's current difficulties
    achievements      "Usne kya achha kiya?" -> milestones, mastered concepts, improvements, consistency
    weekly_briefing   "Is hafte ki report sunao" -> the weekly parent briefing (spoken)
    talk_to_teacher   "Maths teacher se baat karni hai" / "teacher se milna hai" -> message or meeting request (read back,
                      sent only after a spoken yes)
    link_child        "Mera beta Aarav hai, code 4821" -> link (code) or request the teacher's approval
"""
from __future__ import annotations

import re
import time

from ..agent import messages as MSG, users
from ..db import DB
from . import family as F

ACTIONS = ("parent_overview", "child_journey", "why_struggling", "attendance_report", "absence_info", "homework_status",
           "compare_tests", "home_learning", "achievements", "weekly_briefing", "talk_to_teacher", "link_child", "child_thinking")
TEACHER_ACTIONS = ("link_requests",)

PROMPT = """- parent_overview: asks generally how the child is doing right now (learning, attendance, homework together).
- child_journey: asks what the child is learning, which chapters they understand, what needs revision, how they improved.
- why_struggling: asks WHY the child finds something hard, or what exactly the problem is.
- attendance_report: asks whether the child attends school regularly, absences, late days.
- absence_info: asks what happened or what was missed while the child was absent.
- homework_status: asks what homework the child has (today, pending, done, overdue) or the teacher's homework feedback.
- compare_tests: asks to compare tests or marks over time.
- home_learning: asks how to help or teach at home, activities, what to practise at home.
- achievements: asks what the child did well, milestones, improvements, things to celebrate.
- weekly_briefing: asks for the weekly report or briefing, or what happened this week overall.
- talk_to_teacher: wants to talk to, message, or meet the teacher (set message to the content if they already said it).
- link_child: tells their child's name or school code to link their child.
- child_thinking: asks how the child thinks, their learning style, personality, intelligence or "type" of learner."""

PROMPT_TEACHER = """- link_requests: asks about parents waiting to be linked to a student, or approves one ("approve Meena")."""

OVERVIEW_RE = re.compile(r"(how is (my|our) (child|son|daughter|kid)|kaisa (chal|kar) raha|kaisi (chal|kar) rahi|overall|sab (kuch )?batao|"
                         r"how (is|'s) (he|she) doing( overall| right now)?$|बच्चा कैसा)", re.I)
JOURNEY_RE = re.compile(r"(what is (he|she|my child) learning|kya seekh raha|kya seekh rahi|which chapters?|kaun ?se chapter|learning journey|"
                        r"what (does|do) (he|she) understand|kya samajh (aata|aaya))", re.I)
WHY_RE = re.compile(r"(\bwhy\b.*(struggl|difficult|hard|weak|problem|poor)|kyun.*(mushkil|kamzor|problem|nahi aata)|"
                    r"(mushkil|dikkat|problem).*kyun|what exactly is the problem|kya problem hai)", re.I)
ATT_RE = re.compile(r"(attend(s|ing|ance)? (school )?regular|roz school|school (roz|regular)|kitne din (school|absent)|"
                    r"attendance (trend|record|history)|late (aata|aati|arriv)|der se)", re.I)
ABSENT_RE = re.compile(r"(when (he|she) was absent|while (he|she) was (away|absent)|absent tha (tab|to)|chhutti (wale|ke) din|"
                       r"kya chhoot|missed (classes|lessons|class))", re.I)
COMPARE_RE = re.compile(r"(compare|tulna|pichhle do test|last two tests|marks (badhe|kam)|test (results )?over time)", re.I)
HOME_RE = re.compile(r"(what should i teach|how (can|do) i help|ghar (par|pe) (kya|kaise)|ghar par (madad|padha)|at home|activities|"
                     r"main kaise madad|घर पर)", re.I)
ACH_RE = re.compile(r"(achievement|milestone|what did (he|she) do well|kya achha kiya|celebrate|shabaash|proud|improv(ed|ement)s?\b)", re.I)
BRIEF_RE = re.compile(r"(briefing|weekly report|hafte ki report|is hafte ki report|week ka (summary|report)|this week'?s (report|update|briefing))", re.I)
TEACHER_RE = re.compile(r"(talk to (his|her|the|my child'?s)? ?(\w+ )?teacher|teacher se (baat|milna|mil)|meet (the )?teacher|"
                        r"parent.?teacher meeting|ptm|teacher ko (message|bata)|message (the )?teacher|मिलना)", re.I)
LINK_RE = re.compile(r"(\b\d{4}\b|link (my )?(child|son|daughter)|mera (beta|bachcha|beti) .+ hai|my (son|daughter|child) is|"
                     r"(beta|beti|bachche) ka naam|jodo|connect)", re.I)
THINKING_RE = re.compile(r"(kaise sochta|kaise sochti|how does (he|she|my child) think|thinking (pattern|style)|learning style|"
                         r"type of (learner|student)|personality|intelligen|dimaag kaisa|कैसे सोचता|कैसे सोचती|सीखने का तरीका)", re.I)
APPROVE_RE = re.compile(r"(approve|manzoor|haan jodo|link karo)\s+(\w+)", re.I)
CONTENT_RE = re.compile(r"(?:\bthat\b|\bki\b|\bko bata(?:o|iye|na)?\b|\bkehna hai\b|:)\s*(.{6,})$", re.I)


def rules_action(role: str, text: str) -> str | None:
    if role == "teacher":
        return "link_requests" if re.search(r"(link|linking|jodne) (request|ki request)|parents? waiting|approve \w+", text, re.I) else None
    if role != "parent":
        return None
    for a, r in (("child_thinking", THINKING_RE), ("talk_to_teacher", TEACHER_RE), ("why_struggling", WHY_RE), ("absence_info", ABSENT_RE), ("compare_tests", COMPARE_RE),
                 ("weekly_briefing", BRIEF_RE), ("attendance_report", ATT_RE), ("home_learning", HOME_RE), ("achievements", ACH_RE),
                 ("child_journey", JOURNEY_RE), ("parent_overview", OVERVIEW_RE)):
        if r.search(text):
            return a
    return None


def _compose_key(uid: str) -> str:
    return f"family:compose:{uid}"


def composing(db: DB, uid: str) -> dict | None:
    c = db.get_kv(_compose_key(uid))
    return c if c and time.time() - c.get("ts", 0) < 300 else None


def _message_pending(db: DB, uid: str, child_id: str, body: str, kind: str | None, hi: bool) -> dict:
    kid = users.get(db, "student", child_id) or {}
    p = users.get(db, "parent", uid) or {}
    k, _ = MSG.guess_kind(body)
    kind = kind or k
    text = (f"{p.get('name', 'Parent')} would like to meet about {kid.get('name', 'their child')}: {body}" if kind == "meeting" else body)
    say = ((f"Teacher ko yeh bhejungi: \"{text}\". Bhej doon? Haan ya na." if hi else f"I'll send this to the teacher: \"{text}\". Shall I send it? Yes or no.")
           if kind != "meeting" else
           (f"Teacher se milne ki request bhejungi: \"{body}\". Bhej doon? Haan ya na." if hi else f"I'll request a meeting with the teacher: \"{body}\". Shall I send it?"))
    return {"say": say, "pending": {"kind": "school:family_message", "student_id": child_id, "parent_id": uid, "text": text, "msg_kind": kind}}


def handle(db: DB, role: str, uid: str, action: str, text: str, lang: str, child_id: str | None = None) -> dict:
    hi = lang != "en"
    if action == "link_requests":
        return _link_requests(db, uid, text, hi)
    if action == "link_child":
        return _link(db, uid, text, hi)
    if not child_id:
        return {"say": "Pehle apne bachche ko jodiye: bachche ka naam aur school ka 4 ank ka code boliye." if hi else
                "First link your child: tell me their name and their 4-digit school code."}
    if action == "parent_overview":
        return {"say": F.overview(db, child_id, lang, parent_id=uid)["say"], "navigate": {"view": "overview", "child": child_id}}
    if action == "child_journey":
        return {"say": F.journey(db, child_id, lang)["say"], "navigate": {"view": "journey", "child": child_id}}
    if action == "why_struggling":
        return {"say": F.why_struggling(db, child_id, lang), "navigate": {"view": "journey", "child": child_id}}
    if action == "child_thinking":
        # never a personality, intelligence or learning-style label: say what the answers show, and what they cannot show
        j = F.journey(db, child_id, lang)
        lead = ("Practice ke jawabon se bachche ki personality, buddhi ya 'learning style' pata nahi chalti, isliye main aisa koi label nahi dungi. "
                "Jo jawabon mein dikhta hai woh yeh hai: " if hi else
                "Practice answers can't show a child's personality, intelligence or 'learning style', so I won't give a label like that. "
                "What the answers do show: ")
        return {"say": lead + F.why_struggling(db, child_id, lang) + (" " + j["say"] if j["say"] else ""),
                "navigate": {"view": "journey", "child": child_id}}
    if action == "attendance_report":
        return {"say": F.attendance(db, child_id, lang)["say"], "navigate": {"view": "attendance", "child": child_id}}
    if action == "absence_info":
        return {"say": F.absence_info(db, child_id, lang), "navigate": {"view": "attendance", "child": child_id}}
    if action == "homework_status":
        return {"say": F.homework(db, child_id, lang)["say"], "navigate": {"view": "attendance", "child": child_id}}
    if action == "compare_tests":
        return {"say": F.compare_tests(db, child_id, lang)["say"], "navigate": {"view": "attendance", "child": child_id}}
    if action == "home_learning":
        return {"say": F.home_learning(db, child_id, lang)["say"], "navigate": {"view": "home_learning", "child": child_id}}
    if action == "achievements":
        return {"say": F.achievements(db, child_id, lang)["say"], "navigate": {"view": "achievements", "child": child_id}}
    if action == "weekly_briefing":
        b = F.briefing(db, child_id, lang)
        return {"say": b["say"], "navigate": {"view": "briefing", "child": child_id}, "data": {"briefing": b}}
    if action == "talk_to_teacher":
        m = CONTENT_RE.search(text)
        meeting = bool(re.search(r"\b(meet|meeting|milna|mil(na)? hai|ptm)\b|मिलना", text, re.I))
        if m and len(m.group(1).split()) >= 2:
            return {**_message_pending(db, uid, child_id, m.group(1).strip(), "meeting" if meeting else None, hi),
                    "navigate": {"view": "messages", "child": child_id}}
        db.set_kv(_compose_key(uid), {"ts": time.time(), "kind": "meeting" if meeting else None})
        ask = (("Zaroor. Kab milna chahenge, aur kis baare mein? Boliye, main padh kar sunaungi phir bhejungi." if hi else
                "Sure. When would you like to meet, and about what? Tell me and I'll read it back before sending.") if meeting else
               ("Boliye, teacher ko kya kehna hai? Main padh kar sunaungi, phir bhejungi." if hi else
                "Go ahead: what should I tell the teacher? I'll read it back before sending."))
        return {"say": ask, "navigate": {"view": "messages", "child": child_id}}
    return {"say": "Theek hai." if hi else "Okay."}


def compose(db: DB, uid: str, child_id: str, text: str, lang: str) -> dict | None:
    """The utterance after "teacher se baat karni hai": it is the message (read back; sent only on a yes)."""
    c = composing(db, uid)
    if not c or not child_id:
        return None
    db.set_kv(_compose_key(uid), None)
    return {**_message_pending(db, uid, child_id, text.strip(), c.get("kind"), lang != "en"), "navigate": {"view": "messages", "child": child_id}}


def cancel_compose(db: DB, uid: str) -> None:
    db.set_kv(_compose_key(uid), None)


NAME_RE = re.compile(r"\bmy\s+(?:son|daughter|child|kid)(?:'s name)?\s+is\s+([A-Za-z]+)|"
                     r"\b(?:mera|meri)\s+(?:beta|beti|bachcha|bachchi)\s+(?:ka naam\s+|ki naam\s+)?([A-Za-z\u0900-\u097F]+)\s+(?:hai|he|h)\b|"
                     r"\b([A-Za-z\u0900-\u097F]+)\s+(?:ka|ki|ke)\s+(?:papa|mummy|maa|pita|mata|father|mother|parent|dada|dadi|nana|nani)\b|"
                     r"\b(?:child'?s name is|name is|naam)\s+([A-Za-z\u0900-\u097F]+)", re.I)
STOP = {"hai", "hain", "is", "the", "mera", "meri", "naam", "code", "school", "aur", "and", "main", "mai", "i", "doing", "kaisa", "kya"}


def _link(db: DB, uid: str, text: str, hi: bool) -> dict:
    code = re.search(r"\b(\d{4})\b", re.sub(r"(\d)\s+(?=\d)", r"\1", text))
    m = NAME_RE.search(text)
    name = next((g for g in (m.groups() if m else ()) if g and g.lower() not in STOP), None)
    if not name and not code:
        return {"say": "Aapke account se abhi koi bachcha juda nahi hai. Bachche ka naam boliye, aur ho sake to school ka 4 ank ka code bhi." if hi else
                "No child is linked to your account yet. Tell me your child's name, and their 4-digit school code if you have it."}
    r = F.request_link(db, uid, name or "", code.group(1) if code else None)
    if r["status"] == "linked":
        s = r["student"]
        return {"say": (f"{s['name']} aapke account se jud gaya. Ab poochiye: '{s['name']} kaisa kar raha hai?'" if hi else
                        f"{s['name']} is now linked to your account. Ask me: 'how is {s['name']} doing?'"),
                "navigate": {"view": "overview", "child": s["id"]}, "data": {"school_changed": True, "linked": s}}
    msg = {"bad_code": ("Yeh code nahi mila. Class teacher se bachche ka 4 ank ka code poochiye." if hi else r.get("message")),
           "name_mismatch": ("Code aur naam mel nahi kha rahe. Dono phir se boliye." if hi else r.get("message")),
           "pending": ((f"{name} ke liye request teacher ko bhej di hai. Unke approve karte hi report dikhne lagegi. 4 ank ke code se turant jud jaata hai."
                        if hi else r.get("message")) if r.get("ok") else r.get("message")),
           "need_name": ("Bachche ka naam boliye." if hi else r.get("message"))}
    return {"say": msg.get(r["status"], r.get("message", "")), "navigate": {"view": "link"}}


def _link_requests(db: DB, uid: str, text: str, hi: bool) -> dict:
    reqs = F.pending_requests(db)
    m = APPROVE_RE.search(text)
    if m:
        who = m.group(2).lower()
        r = next((x for x in reqs if who in (x["parent_name"] or "").lower() or who in x["child_name"].lower()), None)
        if not r:
            return {"say": "Is naam ki koi request nahi mili." if hi else "I couldn't find a request with that name."}
        if len(r["candidates"]) != 1:
            return {"say": (f"{r['child_name']} naam ke {len(r['candidates'])} students hain; Classroom screen par sahi student chuniye." if hi else
                            f"There are {len(r['candidates'])} students matching {r['child_name']}; choose the right one on the Classroom screen."),
                    "navigate": {"view": "classroom"}}
        st = r["candidates"][0]
        say = (f"{r['parent_name']} ko {st['name']} ke parent ke roop mein jodun? Unhe sirf {st['name']} ki jaankari milegi. Haan ya na?" if hi else
               f"Link {r['parent_name']} as {st['name']}'s parent? They will only see {st['name']}'s records. Yes or no?")
        return {"say": say, "pending": {"kind": "school:family_link", "request_id": r["id"], "student_id": st["id"], "text": say}}
    if not reqs:
        return {"say": "Koi parent request baaki nahi hai." if hi else "No parents are waiting to be linked."}
    names = "; ".join(f"{x['parent_name']} for {x['child_name']}" for x in reqs[:4])
    return {"say": (f"{len(reqs)} parent request: {names}. Approve karne ke liye boliye: approve aur naam." if hi else
                    f"{len(reqs)} parent request(s): {names}. To approve, say 'approve' and the name."), "navigate": {"view": "classroom"}}


def confirm(db: DB, uid: str, p: dict, hi: bool) -> dict | None:
    if p["kind"] == "school:family_message":
        MSG.send(db, student_id=p["student_id"], parent_id=p["parent_id"], direction="to_teacher", text=p["text"], kind=p.get("msg_kind"),
                 lang="hinglish" if hi else "en")
        return {"say": "Bhej diya. Teacher ka jawab aate hi main bataungi." if hi else "Sent. I'll tell you when the teacher replies.",
                "data": {"sent": True}}
    if p["kind"] == "school:family_link":
        F.decide_request(db, p["request_id"], True, uid, p["student_id"])
        return {"say": "Jod diya." if hi else "Linked.", "data": {"school_changed": True}}
    return None
