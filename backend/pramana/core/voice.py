"""Voice commands for the Intelligence Core, plugged into the agent brain next to the classroom commands.

Student  my_journey ("meri progress kahan tak pahunchi", "what have I mastered"), mixed_practice ("mix karke sawaal do"),
         catch_up ("main absent tha, kya chhoota?"), recovery_path ("mujhe kahan se shuru karna chahiye")
Teacher  lesson_plan ("kal ke liye 40 minute ka fractions lesson plan banao"), weekly_report, class_recommendations,
         parent_updates (drafts; sending needs a yes), revision_homework (draft; publishing needs a yes), outcomes,
         pair_students ("fractions ke liye pairs banao"), student_evidence ("Aarav ke baare mein kya pakka pata hai?")
Parent   weekly_summary ("mera bachcha is hafte kya seekha?")
"""
from __future__ import annotations

import re

from ..agent import tools
from ..db import DB
from ..guru import curriculum
from . import copilot, ledger, lesson_plan, motivation, outcomes, parent, peer, recovery, revision

ACTIONS = {
    "student": ("my_journey", "mixed_practice", "catch_up", "recovery_path"),
    "teacher": ("lesson_plan", "weekly_report", "class_recommendations", "parent_updates", "revision_homework", "outcomes_report",
                "pair_students", "student_evidence"),
    "parent": ("weekly_summary",),
}
PROMPT = {
    "student": """- my_journey: asks about their own progress journey: what they have mastered, mistakes they no longer make, their next goal.
- mixed_practice: wants mixed / revision practice across topics they have learned.
- catch_up: was absent or away and asks what they missed or how to catch up.
- recovery_path: asks where to start, or what basics to fix first ("mujhe kahan se shuru karna chahiye").
- teach_back: wants to explain the current topic in their own words ("main samjhaun?", "let me explain").""",
    "teacher": """- lesson_plan: wants a lesson plan for a concept (maybe a duration and resources like projector or tablets).
- weekly_report: wants this week's class summary.
- class_recommendations: asks what to do next with the class, what to reteach, or for teaching advice.
- parent_updates: wants progress updates drafted for parents (they are only sent after the teacher confirms).
- revision_homework: wants revision work for students whose topics are fading (a draft; published only after a yes).
- outcomes_report: asks whether students are actually learning: retention, transfer, misconceptions fixed, independence.
- pair_students: wants students paired or grouped for peer learning on a concept.
- student_evidence: asks what is actually known (with evidence) about one student; set student.""",
    "parent": """- weekly_summary: asks what the child learned this week, what is going well, where to help, or what to practise at home.""",
}
from . import family_voice as FV     # Parent Portal commands   # noqa: E402
from . import student_voice as STV   # student commands added in the engineering audit   # noqa: E402

ACTIONS["parent"] = (*ACTIONS["parent"], *FV.ACTIONS)
ACTIONS["teacher"] = (*ACTIONS["teacher"], *FV.TEACHER_ACTIONS)
ACTIONS["student"] = (*ACTIONS["student"], *STV.ACTIONS)
PROMPT["student"] = PROMPT["student"] + "\n" + STV.PROMPT
PROMPT["parent"] = PROMPT["parent"] + "\n" + FV.PROMPT
PROMPT["teacher"] = PROMPT["teacher"] + "\n" + FV.PROMPT_TEACHER

JOURNEY_RE = re.compile(r"\b(my journey|learning journey|what have i (mastered|learned)|kya kya seekh|next goal|agla goal|mistakes i no longer)\b", re.I)
MIXED_RE = re.compile(r"\b(mix(ed)?|mila(kar|ke)|revision|dohra(na|o)|revise)\b.*\b(practice|sawal|sawaal|questions?|karo|karna)?", re.I)
CATCH_RE = re.compile(r"\b(absent|chhutti|chhoot|missed|was away|bimaar tha|catch up)\b", re.I)
RECOVER_RE = re.compile(r"(kahan se shuru|where (should|do) i start|basics?|neev|foundation|kya pehle seekhun)", re.I)
PLAN_RE = re.compile(r"\b(lesson plan|plan (a|the|my)? ?lesson|lesson ka plan|padhane ka plan|class plan)\b", re.I)
WEEKLY_T_RE = re.compile(r"\b(weekly (report|summary)|this week'?s (report|summary)|hafte ki report|is hafte (class|ka))\b", re.I)
RECS_RE = re.compile(r"\b(what should i (teach|do)|kya padhaun|reteach|advice|recommend|suggest)\b", re.I)
PUPD_RE = re.compile(r"\b(parent (updates?|messages?|reports?)|parents ko (update|batao|report))\b", re.I)
REV_HW_RE = re.compile(r"\b(revision (homework|work|worksheet)|fading|bhool rahe)\b", re.I)
OUT_RE = re.compile(r"\b(outcomes?|actually learning|sach mein seekh|retention|is it working)\b", re.I)
PAIR_RE = re.compile(r"\b(pair|pairs|jodi|jodiyan|peer|groups? banao)\b", re.I)
EVID_RE = re.compile(r"\b(evidence|pakka pata|what do we know|kya pata hai)\b", re.I)
WEEKLY_P_RE = re.compile(r"(is hafte|this week|hafte mein).*(seekha|learn|kiya|did)|ghar par kya|practise at home|kya practice karaun", re.I)


def rules_action(role: str, text: str) -> str | None:
    if role == "student":
        own = STV.rules_action(role, text)        # reading help, "how do I think", "mock exam dena hai"
        if own:
            return own
        for a, r in (("my_journey", JOURNEY_RE), ("catch_up", CATCH_RE), ("recovery_path", RECOVER_RE), ("mixed_practice", MIXED_RE)):
            if r.search(text):
                return a
    elif role == "teacher":
        for a, r in (("lesson_plan", PLAN_RE), ("weekly_report", WEEKLY_T_RE), ("parent_updates", PUPD_RE), ("revision_homework", REV_HW_RE),
                     ("outcomes_report", OUT_RE), ("pair_students", PAIR_RE), ("student_evidence", EVID_RE), ("class_recommendations", RECS_RE)):
            if r.search(text):
                return a
    elif role == "parent" and WEEKLY_P_RE.search(text):
        return FV.rules_action(role, text) if FV.HOME_RE.search(text) else "weekly_summary"
    return FV.rules_action(role, text)


def _concept(text: str) -> str | None:
    low = text.lower()
    return next((c["id"] for c in curriculum.CONCEPTS if c["name"].lower() in low), None) or curriculum.match_topic(low)


def _class(db: DB, uid: str, text: str) -> dict | None:
    from ..school import voice as SV
    return SV._current_class(db, uid, text)


def handle(db: DB, role: str, uid: str, action: str, text: str, lang: str, child_id: str | None = None) -> dict:
    hi = lang != "en"
    if action in FV.ACTIONS or action in FV.TEACHER_ACTIONS:
        return FV.handle(db, role, uid, action, text, lang, child_id)
    if action in STV.ACTIONS:
        return STV.handle(db, uid, action, text, hi)
    if action == "my_journey":
        j = motivation.journey(db, uid)
        parts = []
        if j["mastered"]:
            parts.append(("Tumne seekh liya: " if hi else "You have mastered ") + ", ".join(x.lower() for x in j["mastered"][:3]))
        if j["mistakes_no_longer_made"]:
            parts.append(("Ab yeh galti nahi karte: " if hi else "you no longer make the mistake ") + j["mistakes_no_longer_made"][0])
        g = j["next_goal"]
        parts.append(("Agla lakshya: " if hi else "your next goal is ") + g["name"].lower() + (f", kyunki {g['why']}" if hi else f", because {g['why']}"))
        return {"say": ". ".join(p[0].upper() + p[1:] for p in parts) + ".", "navigate": {"view": "journey"}}
    if action == "mixed_practice":
        m = revision.mixed(db, uid, lang="en" if not hi else "hinglish")
        return {"say": ("Milake sawaal, pehle socho kaunsa tareeka lagega. Pehla: " if hi else "Mixed practice: first decide which method each question needs. First: ")
                + m["items"][0]["question"], "navigate": {"view": "journey"}, "data": {"mixed": m}}
    if action == "catch_up":
        c = recovery.catch_up(db, uid)
        return {"say": c["summary"], "navigate": {"view": "journey"}, "data": {"catch_up": c}}
    if action == "recovery_path":
        p = recovery.remedial_path(db, uid)
        return {"say": p["summary"], "navigate": {"view": "journey"}, "data": {"remedial": p}}
    if action == "lesson_plan":
        concept = _concept(text) or "m-frac-add"
        m = re.search(r"(\d+)\s*(min|minute)", text.lower())
        res = [r for r in ("projector", "tablets", "phone", "blackboard") if r[:5] in text.lower()]
        c = _class(db, uid, text)
        p = lesson_plan.plan(db, concept, int(m.group(1)) if m else 40, c["id"] if c else None, res or None, "hinglish" if hi else "en")
        first = p["sections"][0]
        return {"say": (f"{p['title']} ka plan taiyaar hai. Shuru mein: {first['do']} {first.get('if', '')}" if hi else
                        f"Lesson plan ready: {p['title']}. Start with: {first['do']} {first.get('if', '')}").strip(),
                "navigate": {"view": "copilot"}, "data": {"lesson_plan": p}}
    if action == "weekly_report":
        c = _class(db, uid, text)
        r = copilot.weekly_report(db, c["id"] if c else None)
        return {"say": r["summary"], "navigate": {"view": "copilot"}, "data": {"weekly": r}}
    if action == "class_recommendations":
        c = _class(db, uid, text)
        recs = copilot.recommendations(db, c["id"] if c else None)
        return {"say": recs[0]["text"] if recs else ("Abhi koi khaas sujhaav nahi; class theek chal rahi hai." if hi else "Nothing stands out right now; the class is on track."),
                "navigate": {"view": "copilot"}, "data": {"recommendations": recs}}
    if action == "parent_updates":
        c = _class(db, uid, text)
        d = copilot.parent_drafts(db, c["id"] if c else None, "hinglish" if hi else "en")
        sendable = [x for x in d if x["can_send"]]
        return {"say": (f"{len(sendable)} parents ke liye update taiyaar hain. Copilot screen par dekh lijiye; bhej doon?" if hi else
                        f"I've drafted updates for {len(sendable)} parents. Review them on the Copilot screen. Shall I send them?"),
                "navigate": {"view": "copilot"}, "pending": {"kind": "school:parent_drafts", "drafts": sendable, "text": "parent updates"} if sendable else None}
    if action == "revision_homework":
        c = _class(db, uid, text)
        if not c:
            return {"say": "Kis class ke liye?" if hi else "For which class?"}
        r = copilot.revision_drafts(db, c["id"], uid)
        if not r["assignment"]:
            return {"say": r["message"]}
        return {"say": (f"{r['assignment']['title']} taiyaar hai, {r['assignment']['items']} sawaal. Class ko bhej doon?" if hi else
                        f"Drafted {r['assignment']['title']} with {r['assignment']['items']} questions. Publish it to the class?"),
                "pending": {"kind": "school:publish", "assignment_id": r["assignment"]["id"], "text": r["assignment"]["title"]},
                "navigate": {"view": "classroom"}, "data": {"school_changed": True}}
    if action == "outcomes_report":
        c = _class(db, uid, text)
        o = outcomes.compute(db, c["id"] if c else None)
        m = o["metrics"]
        bits = []
        for k, label in (("mastery_improvement", "average mastery gain"), ("delayed_retention", "retention after time away"), ("transfer", "transfer to new settings"),
                         ("misconception_resolution", "misconceptions corrected")):
            v = m.get(k, {}).get("value")
            if v is not None:
                n = m[k].get("n")
                bits.append(f"{label} {round(v * 100)} points" if k == "mastery_improvement" else f"{label} {round(v * 100)}%" + (f" (from {n} answers)" if n and n < 10 else ""))
        return {"say": ("Seekhne ke parinaam: " if hi else "Learning outcomes: ") + (", ".join(bits) if bits else ("abhi data kam hai" if hi else "not enough data yet")) + ".",
                "navigate": {"view": "copilot"}, "data": {"outcomes": o}}
    if action == "pair_students":
        c = _class(db, uid, text)
        if not c:
            return {"say": "Kis class ke liye?" if hi else "For which class?"}
        pr = peer.pairs(db, c["id"], _concept(text) or "m-frac-add")
        g = pr["groups"][:3]
        return {"say": ("Jodiyan: " if hi else "Pairs: ") + "; ".join(x["explainer"]["name"] + " + " + ", ".join(p["name"] for p in x["partners"]) for x in g) + ".",
                "navigate": {"view": "copilot"}, "data": {"pairs": pr}}
    if action == "student_evidence":
        st = tools.find_student(db, re.sub(r"(?i)\b(evidence|about|ke baare mein|kya|pakka|pata|hai|what|do|we|know)\b", " ", text).strip())
        if not st:
            return {"say": "Kis student ke baare mein?" if hi else "Which student?"}
        s = ledger.standing(db, st["id"])
        dem = [x["name"].lower() for x in s if x["standing"] == "demonstrated"]
        diff = [x["name"].lower() for x in s if x["standing"] == "difficulty"]
        sus = [x["name"].lower() for x in s if x["standing"] == "suspected"]
        say = f"{st['name']}: " + "; ".join(p for p in (
            ("demonstrated " + ", ".join(dem[:3])) if dem else "", ("difficulty with " + ", ".join(diff[:3])) if diff else "",
            ("suspected but not yet verified: " + ", ".join(sus[:2])) if sus else "") if p) + "."
        return {"say": say, "navigate": {"view": "student", "id": st["id"]}}
    if action == "weekly_summary" and child_id:
        return {"say": parent.weekly(db, child_id, "hinglish" if hi else "en")["say"]}
    return {"say": "Theek hai." if hi else "Okay."}


def confirm(db: DB, uid: str, p: dict, hi: bool) -> dict | None:
    fam = FV.confirm(db, uid, p, hi)
    if fam:
        return fam
    if p["kind"] == "school:parent_drafts":
        r = copilot.send_drafts(db, p["drafts"], uid)
        return {"say": f"{r['sent']} parents ko bhej diya." if hi else f"Sent to {r['sent']} parents.", "data": {"sent": True}}
    return None
