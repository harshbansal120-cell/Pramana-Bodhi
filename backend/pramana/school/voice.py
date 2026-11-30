"""Voice commands for classroom management, plugged into the agent brain as extra actions.

Teacher  create_class, enrol_students, mark_attendance, assign_homework, create_quiz, add_parent, assign_teacher,
         add_exam, student_note, class_status, interventions_report
Student  study_today, my_homework
Parent   school_update (homework, attendance, study time, exams, teacher feedback, whether extra help is needed)

Arguments are read from the utterance with rules first (fast, no model); anything that changes records is read back
and waits for a spoken yes, through the brain's existing pending-confirmation flow (kinds prefixed 'school:').
"""
from __future__ import annotations

import datetime as dt
import re
import time

from ..agent import tools
from ..db import DB
from ..guru import curriculum
from . import assign, insight, store

ACTIONS = {
    "teacher": ("add_content", "create_class", "enrol_students", "mark_attendance", "assign_homework", "create_quiz", "add_parent",
                "assign_teacher", "add_exam", "student_note", "class_status", "interventions_report", "classroom_live"),
    "student": ("study_today", "my_homework"),
    "parent": ("school_update",),
}

PROMPT = {
    "teacher": """- create_class: create a class or section ("Class 8 Mathematics section B"). Also when they add students in the same sentence.
- enrol_students: add or enrol students into a class.
- mark_attendance: mark attendance ("sab present hain, Aarav absent", "mark everyone present except Diya").
- assign_homework: give homework, a worksheet or a quiz on a topic to a class, possibly with a due date and count.
- create_quiz: make a quiz from uploaded material or a chapter ("create a 15-question quiz from this chapter").
- add_content: wants to add or upload teaching content (notes, PDF, textbook, video, worksheet) for a class.
- add_parent: add a parent and link them to a student ("add Suresh as Rahul's father").
- assign_teacher: assign another teacher to a subject or class.
- add_exam: schedule a test or exam for a class.
- student_note: record feedback about one student for the student and their parent.
- class_status: asks about homework completion, attendance or quiz results of a class.
- interventions_report: asks which students need intervention or extra help now, or who is at risk.
- classroom_live: Classroom Mode on the teacher's device for the whole class: starting it ("aaj Class 6 ko fractions padhana hai", "start classroom mode for percentages"), and while state.classroom_live is set: a student's or group's answer ("Aarav ne kaha 3 by 5", "group 2 says 50"), "answers dikhao", "agla sawaal", "explain it", "class khatam".""",
    "student": """- study_today: asks what to study or do today ("aaj mujhe kya padhna chahiye?").
- my_homework: asks about their homework, assignments, quizzes or tests due.""",
    "parent": """- school_update: asks about homework, attendance, time spent studying, upcoming exams, teacher feedback, or \
whether the child needs extra help. Answer in `say` from state.child.school only.""",
}

from ..core import voice as CV      # Intelligence Core commands share this voice layer   # noqa: E402

for _r, _extra in CV.ACTIONS.items():
    ACTIONS[_r] = (*ACTIONS[_r], *_extra)
    PROMPT[_r] = PROMPT[_r] + "\n" + CV.PROMPT[_r]

ATT_RE = re.compile(r"attendance|haziri|hazri|हाज़िरी|हाजिरी|present|absent|gairhazir|गैरहाज़िर|अनुपस्थित|उपस्थित", re.I)
HOMEWORK_GIVE_RE = re.compile(r"(homework|home work|assignment|worksheet|quiz|test)\b.*\b(give|assign|set|create|bana|de do|dedo|do|due|for class)|"
                              r"(give|assign|set)\b.*\b(homework|assignment|worksheet)", re.I)
QUIZ_FROM_RE = re.compile(r"quiz.*(from|se)\b.*(chapter|material|pdf|upload|this|isse|is chapter)|(chapter|material).*(quiz|questions)", re.I)
CREATE_CLASS_RE = re.compile(r"(create|make|new|bana|banao|start)\b.*\b(class|section|kaksha)|(class|section)\b.*\b(create|bana)", re.I)
CONTENT_ADD_RE = re.compile(r"(content|material|notes|pdf|video|textbook|worksheet|chapter|study material|सामग्री|कंटेंट|नोट्स|वीडियो)"
                            r".{0,25}(add|upload|daal|dal|jod|share|डाल|जोड़|जोड|अपलोड|शेयर)|"
                            r"(add|upload|share|daalna|jodna)\b.{0,15}\b(content|material|notes|pdf|video|textbook|worksheet)", re.I)
ENROL_RE = re.compile(r"(add|enrol|enroll|jodo|daalo|onboard)\b.*\bstudents?|students?\b.*\b(add|enrol|jodo)", re.I)
PARENT_ADD_RE = re.compile(r"(add|jodo|link)\b.*\b(father|mother|parent|papa|mummy|maa|guardian)|(father|mother|parent|papa|mummy).*\b(add|link|jodo)", re.I)
ASSIGN_TEACHER_RE = re.compile(r"assign\b.*\b(teacher|sir|madam|ma'am)?.*\bto\b.*\b(math|science|english|hindi|social|computer|physics|chemistry|biology)", re.I)
EXAM_RE = re.compile(r"(schedule|add|set|rakho)\b.*\b(test|exam|pariksha)|(test|exam|pariksha)\b.*\b(on|ko|date|friday|monday|tuesday|wednesday|thursday|saturday|tomorrow|kal)", re.I)
NOTE_RE = re.compile(r"(note|feedback|remark)\b.*\b(for|about|ke liye)", re.I)
STATUS_RE = re.compile(r"(who|kaun|kitne|how many).*(submitted|completed|homework|absent|present|attendance)|"
                       r"(homework|attendance|quiz).*(status|completion|results|kisne)", re.I)
INTERVENE_RE = re.compile(r"interven|at risk|at-risk|need(s)? (extra )?help|madad chahiye|extra support|kis(ko|e) madad", re.I)
TODAY_RE = re.compile(r"(aaj|today).*(kya|what).*(padh|study|seekh|learn|karu|karun|do)|what should i (study|learn|do)|आज.*(पढ़|सीख)", re.I)
MY_HW_RE = re.compile(r"\b(my )?(homework|assignment|home work|quiz due|test due)\b|गृहकार्य|होमवर्क", re.I)
PARENT_SCHOOL_RE = re.compile(r"homework|home work|assignment|attendance|haziri|absent|school (gaya|aaya)|exam|test|pariksha|"
                              r"time.*(study|padh)|kitna (time|samay)|how much time|feedback|teacher ne (kya )?kaha|extra help|"
                              r"need(s)? help|teacher (say|said|wrote|write|feedback|note)|what did (the )?teacher|होमवर्क|परीक्षा|हाज़िरी", re.I)

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
HI_WEEKDAYS = {"somvar": 0, "mangalvar": 1, "budhvar": 2, "guruvar": 3, "shukravar": 4, "shanivar": 5, "ravivar": 6}


def rules_action(role: str, text: str, live: bool = False) -> str | None:
    """A school action for this utterance, or None to let the existing rules decide."""
    from . import live_class as LC

    if role == "teacher" and (LC.START_RE.search(text) or (live and (LC.REVEAL_RE.search(text) or LC.NEXT_RE.search(text) or
                                                                    LC.END_RE.search(text) or LC.split_answer(text)[0]))):
        return "classroom_live"
    if role == "teacher":
        if CONTENT_ADD_RE.search(text) and not ENROL_RE.search(text):
            return "add_content"
        for name, pat in (("interventions_report", INTERVENE_RE), ("class_status", STATUS_RE), ("create_quiz", QUIZ_FROM_RE),
                          ("create_class", CREATE_CLASS_RE), ("add_parent", PARENT_ADD_RE), ("enrol_students", ENROL_RE),
                          ("assign_teacher", ASSIGN_TEACHER_RE), ("add_exam", EXAM_RE), ("assign_homework", HOMEWORK_GIVE_RE),
                          ("mark_attendance", ATT_RE), ("student_note", NOTE_RE)):
            if pat.search(text):
                return name
    elif role == "student":
        if TODAY_RE.search(text):
            return "study_today"
        if MY_HW_RE.search(text) and not re.search(r"\d", text):
            return "my_homework"
    elif role == "parent" and PARENT_SCHOOL_RE.search(text) and not CV.WEEKLY_P_RE.search(text):
        specific = CV.FV.rules_action(role, text)            # "why is he weak", "compare tests", "when he was absent"
        return specific if specific in ("why_struggling", "absence_info", "compare_tests", "attendance_report", "talk_to_teacher",
                                        "weekly_briefing") else "school_update"
    return CV.rules_action(role, text)


# --------------------------------------------------------------------------- argument reading

def parse_due(text: str, now: float | None = None) -> float | None:
    low = text.lower()
    base = dt.datetime.fromtimestamp(now or time.time()).replace(hour=23, minute=59, second=0, microsecond=0)
    if re.search(r"\b(tomorrow|kal)\b", low):
        return (base + dt.timedelta(days=1)).timestamp()
    if re.search(r"\b(parso|day after tomorrow)\b", low):
        return (base + dt.timedelta(days=2)).timestamp()
    if re.search(r"\b(today|aaj)\b", low):
        return base.timestamp()
    m = re.search(r"in (\d+) days|(\d+) din (mein|me|baad)", low)
    if m:
        return (base + dt.timedelta(days=int(m.group(1) or m.group(2)))).timestamp()
    if re.search(r"next week|agle hafte", low):
        return (base + dt.timedelta(days=7)).timestamp()
    for i, d in enumerate(WEEKDAYS):
        if d in low:
            return (base + dt.timedelta(days=(i - base.weekday()) % 7 or 7)).timestamp()
    for w, i in HI_WEEKDAYS.items():
        if w in low:
            return (base + dt.timedelta(days=(i - base.weekday()) % 7 or 7)).timestamp()
    m = re.search(r"(\d{4}-\d{2}-\d{2})", low)
    if m:
        return dt.datetime.strptime(m.group(1), "%Y-%m-%d").replace(hour=23, minute=59).timestamp()
    return None


def _count(text: str, default: int) -> int:
    m = re.search(r"(\d{1,2})\s*(?:-?\s*question|sawal|prashn|items?|problems?|sums?)", text.lower())
    return max(1, min(30, int(m.group(1)))) if m else default


def _grade(text: str) -> str | None:
    m = re.search(r"(?:class|kaksha|grade)\s*(\d{1,2})|\b(\d{1,2})(?:st|nd|rd|th)\b", text.lower())
    return (m.group(1) or m.group(2)) if m else None


def _concepts(db: DB, text: str) -> list[str]:
    low = text.lower()
    hits = [c["id"] for c in curriculum.CONCEPTS if c["name"].lower() in low]
    if not hits:
        t = curriculum.match_topic(low)
        hits = [t] if t else []
    if not hits:
        hits = [r["id"] for r in db.q("SELECT id, name FROM concepts") if r["name"].lower() in low]
    return hits


def _current_class(db: DB, uid: str, text: str) -> dict | None:
    c = store.find_class(db, text, uid)
    if c:
        db.set_kv(f"school:current_class:{uid}", c["id"])
        return c
    cid = db.get_kv(f"school:current_class:{uid}")
    if cid and db.one("SELECT 1 FROM school_classes WHERE id=?", (cid,)):
        return store.get_class(db, cid)
    rows = store.list_classes(db, uid)
    return rows[0] if len(rows) == 1 else None


def _names_after(text: str, words: str) -> list[str]:
    m = re.search(rf"(?:{words})\s+(.+)", text, re.I)
    if not m:
        return []
    tail = re.split(r"\b(?:are|is|hai|hain|ko|absent|present|late|today|aaj|for|in|of|mein|class)\b", m.group(1), flags=re.I)[0]
    return [n.strip(" .,") for n in re.split(r",|\band\b|\baur\b|&", tail) if n.strip(" .,")]


# --------------------------------------------------------------------------- handlers

def handle(db: DB, role: str, uid: str, action: str, text: str, lang: str, *, child_id: str | None = None) -> dict:
    """Returns {say, navigate?, data?, pending?}. `pending` is stored by the brain for a spoken yes/no."""
    store.ensure(db)
    hi = lang != "en"
    if action in CV.ACTIONS.get(role, ()):
        return CV.handle(db, role, uid, action, text, lang, child_id)
    fn = globals().get(f"_{action}")
    if not fn:
        return {"say": "Sorry, I can't do that yet." if not hi else "Maaf kijiye, yeh abhi nahi kar sakti."}
    return fn(db, uid, text, hi, child_id=child_id) if role == "parent" else fn(db, uid, text, hi)


def _create_class(db, uid, text, hi):
    grade = _grade(text)
    subject = store.subject_of(text) or "maths"
    if not grade:
        return {"say": "Which class should I create? For example: Class 8 Mathematics, section B." if not hi
                else "Kaunsi class banaun? Jaise: Class 8 Maths, section B."}
    sec = re.search(r"section\s*([a-z])\b", text.lower())
    c = store.create_class(db, grade, subject, sec.group(1) if sec else "", teacher_id=uid)
    db.set_kv(f"school:current_class:{uid}", c["id"])
    say = (f"Maine {c['name']} bana di hai." if hi else f"I've created {c['name']}.")
    if ENROL_RE.search(text) or re.search(r"\b(add|jodo)\b.*\d+", text.lower()):
        return _enrol_students(db, uid, text, hi, created=c)
    return {"say": say + (" Students jodne ke liye boliye: students add karo, ya Classroom screen par list daaliye." if hi else
                          " To add students, say 'add the students', or paste the list on the Classroom screen."),
            "navigate": {"view": "classroom"}, "data": {"school_changed": True}}


def _enrol_students(db, uid, text, hi, created=None):
    c = created or _current_class(db, uid, text)
    want = re.search(r"(\d{1,3})\s*(?:new |naye |nae |नए |नये )?(students|bachch|स्टूडेंट|बच्च|छात्र)", _digits(text).lower())
    if not c:
        classes = store.list_classes(db, uid)
        if not classes:                      # nothing to add them to yet: offer the next real step instead of a dead end
            return {"say": ((f"{want.group(1)} naye students jodne ke liye pehle ek class banani hogi. " if want else
                             "Students jodne ke liye pehle ek class banani hogi. ") +
                            "Boliye, jaise: Class 8 Maths section B banao. Phir students ke naam boliye ya Classroom screen par list daaliye.") if hi else
                           ((f"To add {want.group(1)} new students, we first need a class. " if want else "To add students, we first need a class. ") +
                            "Say, for example: create Class 8 Maths section B. Then tell me their names, or paste the list on the Classroom screen."),
                    "navigate": {"view": "classroom"}}
        names = ", ".join(x["name"] for x in classes[:4])
        return {"say": (f"Kis class mein jodun? Aapki classes: {names}." if hi else f"Which class should I add them to? Your classes: {names}."),
                "navigate": {"view": "classroom"}}
    if want and not db.get_kv(f"school:roster:{uid}"):
        names = _names_after(text, r"names? (are|is)|naam (hain|hai)|:")
        if not names:                        # "5 new students": ask for the names, they are new records
            db.set_kv(_names_key(uid), {"class_id": c["id"], "n": int(want.group(1)), "ts": time.time()})
            return {"say": (f"Theek hai, {c['name']} mein {want.group(1)} naye students. Unke naam boliye, jaise: Riya, Kabir, Asha. "
                            "Ya Classroom screen par list paste kijiye." if hi else
                            f"Okay, {want.group(1)} new students for {c['name']}. Tell me their names, for example: Riya, Kabir, Asha. "
                            "Or paste the list on the Classroom screen."),
                    "navigate": {"view": "classroom"}}
    draft = db.get_kv(f"school:roster:{uid}") or []
    if draft:
        found, source = draft, "the list you pasted"
        ids = None
    else:
        enrolled = {r["student_id"] for r in db.q("SELECT student_id FROM school_enrolments")}
        ids = [s["id"] for s in db.q("SELECT id FROM students ORDER BY created_at") if s["id"] not in enrolled]
        found, source = ids, "students not yet in any class"
    want = re.search(r"(\d{1,3})\s*(students|bachch)", text.lower())
    n = len(found)
    if n == 0:
        return {"say": (f"{'I created ' + c['name'] + '. ' if created else ''}I found no student records to add yet. Paste or upload "
                        f"the list on the Classroom screen, then say 'enrol them'." if not hi else
                        f"{'Maine ' + c['name'] + ' bana di. ' if created else ''}Abhi jodne ke liye koi student record nahi mila. "
                        "Classroom screen par list daaliye, phir boliye: enrol karo."), "navigate": {"view": "classroom"},
                "data": {"school_changed": True}}
    note = f" You mentioned {want.group(1)}." if want and int(want.group(1)) != n else ""
    say = ((f"I've created {c['name']}. " if created else "") +
           f"I found {n} student record{'s' if n != 1 else ''} from {source}.{note} Would you like me to confirm and enrol them?") if not hi else \
        ((f"Maine {c['name']} bana di. " if created else "") + f"Mujhe {n} student record mile. Kya main inhe enrol kar doon?")
    return {"say": say, "pending": {"kind": "school:enrol", "class_id": c["id"], "draft": bool(draft), "ids": ids, "text": c["name"]},
            "data": {"school_changed": True}}


def _names_key(uid: str) -> str:
    return f"school:await_names:{uid}"


def awaiting_names(db: DB, uid: str) -> dict | None:
    w = db.get_kv(_names_key(uid))
    return w if w and time.time() - w.get("ts", 0) < 600 else None


NAME_SPLIT = re.compile(r"\s*(?:,|،|\band\b|\baur\b|\bतथा\b|\bऔर\b|।|\n)\s*", re.I)


def take_names(db: DB, uid: str, text: str, hi: bool) -> dict | None:
    """The utterance after "Unke naam boliye": the new students' names. Read back; created only after a spoken yes."""
    w = awaiting_names(db, uid)
    if not w:
        return None
    db.set_kv(_names_key(uid), None)
    raw = re.sub(r"(?i)^.*?\b(names? (are|is)|naam (hain|hai)|naam)\b[:\s]*", "", text.strip())
    names = [n.strip(" .") for n in NAME_SPLIT.split(raw) if n.strip(" .")]
    names = [n for n in names if 1 <= len(n.split()) <= 3 and not re.search(r"\d", n)][:60]
    if not names:
        return {"say": "Naam samajh nahi aaye. Ek ek karke boliye, jaise: Riya, Kabir, Asha." if hi else
                "I didn't catch the names. Say them one by one, for example: Riya, Kabir, Asha."}
    c = store.get_class(db, w["class_id"])
    db.set_kv(f"school:roster:{uid}", [{"name": n.title() if n.isascii() else n, "roll_no": "", "parent": None, "language": None} for n in names])
    note = ((f" Aapne {w['n']} kahe the, mujhe {len(names)} naam mile." if hi else f" You said {w['n']}; I heard {len(names)} names.")
            if w.get("n") and w["n"] != len(names) else "")
    say = (f"Yeh {len(names)} students {c['name']} mein jodun: {', '.join(names)}?{note} Haan ya na." if hi else
           f"Shall I add these {len(names)} students to {c['name']}: {', '.join(names)}?{note} Yes or no.")
    return {"say": say, "pending": {"kind": "school:enrol", "class_id": c["id"], "draft": True, "ids": None, "text": c["name"]},
            "navigate": {"view": "classroom"}}


def _digits(text: str) -> str:
    """'पाँच नए students' -> '5 नए students' (number words to digits, so counts can be read in any script)."""
    from ..guru.spoken import read

    out = text
    for nb in sorted(read(text).numbers, key=lambda n: -n.start):
        if nb.value.denominator == 1 and nb.text:
            out = out.replace(nb.text, str(nb.value.numerator), 1) if nb.text in out else out
    return out


def _add_content(db, uid, text, hi):
    """'Mujhe content add karna hai': open the real upload form on the Classroom screen and say what it takes."""
    c = _current_class(db, uid, text)
    kind = next((k for k, pat in (("video", r"video|वीडियो|youtube"), ("textbook", r"textbook|kitaab|किताब"), ("worksheet", r"worksheet"),
                                   ("notes", r"notes|नोट्स|pdf")) if re.search(pat, text, re.I)), None)
    if not c and not store.list_classes(db, uid):
        return {"say": ("Content kisi class ke liye jodte hain, aur abhi koi class nahi hai. Pehle boliye, jaise: Class 8 Maths banao." if hi else
                        "Content is added to a class, and there is no class yet. First say, for example: create Class 8 Maths."),
                "navigate": {"view": "classroom"}}
    target = c["name"] if c else None
    say = ((f"{target} ke liye " if target else "") + "Classroom screen par 'Add material' khol diya hai. "
           "Type chuniye (notes, textbook, video, worksheet), file chuniye ya YouTube link daaliye, aur Upload dabaiye. "
           "PDF ko Guru padhkar sawaal aur samjhaane ke liye taiyaar karega." if hi else
           (f"For {target}: " if target else "") + "I've opened 'Add material' on the Classroom screen. "
           "Pick the type (notes, textbook, video, worksheet), choose the file or paste a YouTube link, then press Upload. "
           "PDFs are processed so Guru can teach and ask questions from them.")
    return {"say": say, "navigate": {"view": "classroom", "section": "content", "kind": kind, "class_id": c["id"] if c else None}}


def _mark_attendance(db, uid, text, hi):
    c = _current_class(db, uid, text)
    if not c:
        return {"say": "For which class? Say, for example, 'attendance for Class 8 maths'." if not hi else "Kis class ki haziri?"}
    pool = store.roster(db, c["id"])
    if not pool:
        return {"say": f"{c['name']} has no students yet." if not hi else f"{c['name']} mein abhi koi student nahi hai."}
    low = text.lower()
    absent_names = _names_after(text, r"except|siwaay|sivay|chhodkar|but")
    if not absent_names:
        m = re.search(r"(.+?)\s+(?:is|are|hai|hain)?\s*(?:absent|gairhazir|nahi aaya|nahi aayi|nahi aaye)", text, re.I)
        if m:
            absent_names = [n.strip(" .,") for n in re.split(r",|\band\b|\baur\b", re.sub(r"(?i)^.*?\b(mark|aaj)\b", "", m.group(1))) if n.strip(" .,")]
    absent = [s for s in (tools.find_student(db, n, pool) for n in absent_names) if s]
    everyone_present = bool(re.search(r"everyone|everybody|all|sab|sabhi|poori class", low))
    if not absent and not everyone_present:
        return {"say": "Tell me who is absent, or say 'everyone is present'." if not hi else "Bataiye kaun absent hai, ya boliye 'sab present hain'."}
    statuses = {s["id"]: "present" for s in pool}
    statuses.update({s["id"]: "absent" for s in absent})
    names = ", ".join(s["name"] for s in absent) or ("nobody" if not hi else "koi nahi")
    say = (f"Marking {c['name']} for today: {len(pool) - len(absent)} present, absent: {names}. Shall I save it?" if not hi else
           f"{c['name']} aaj: {len(pool) - len(absent)} present, absent: {names}. Save kar doon?")
    return {"say": say, "pending": {"kind": "school:attendance", "class_id": c["id"], "statuses": statuses, "text": say}}


def _assign_homework(db, uid, text, hi):
    c = _current_class(db, uid, text)
    if not c:
        return {"say": "Which class is it for?" if not hi else "Yeh kis class ke liye hai?"}
    concepts = _concepts(db, text)
    if not concepts:
        return {"say": "Which topic should the homework cover?" if not hi else "Homework kis topic par ho?"}
    n = _count(text, 10)
    due = parse_due(text)
    kind = "quiz" if re.search(r"\bquiz|test\b", text.lower()) else "worksheet" if "worksheet" in text.lower() else "homework"
    names = ", ".join(curriculum.BY_ID[x]["name"].lower() if x in curriculum.BY_ID else x for x in concepts)
    a = assign.create(db, c["id"], f"{kind.title()}: {names}", kind=kind, concept_ids=concepts, n=n, due=due, teacher_id=uid)
    when = time.strftime("%A %d %B", time.localtime(due)) if due else "no due date"
    say = (f"I've drafted {len(a['items'])} questions on {names} for {c['name']}, due {when}. You can review them on the Classroom "
           f"screen. Shall I publish it to the class now?" if not hi else
           f"Maine {c['name']} ke liye {names} par {len(a['items'])} sawaal taiyaar kiye, due {when}. Classroom screen par dekh sakte hain. "
           "Abhi class ko bhej doon?")
    return {"say": say, "pending": {"kind": "school:publish", "assignment_id": a["id"], "text": a["title"]},
            "navigate": {"view": "classroom"}, "data": {"school_changed": True, "assignment_id": a["id"]}}


def _create_quiz(db, uid, text, hi):
    c = _current_class(db, uid, text)
    if not c:
        return {"say": "Which class is the quiz for?" if not hi else "Quiz kis class ke liye?"}
    content = store.content_for_class(db, c["id"])
    low = text.lower()
    item = next((x for x in content if x["title"].lower() in low or (x["chapter"] and x["chapter"].lower() in low)), None) or \
        (content[0] if content else None)
    if not item:
        return {"say": f"There's no uploaded material in {c['name']} yet. Upload the chapter on the Classroom screen first." if not hi else
                f"{c['name']} mein abhi koi material upload nahi hai. Pehle Classroom screen par chapter upload kijiye.",
                "navigate": {"view": "classroom"}}
    n = _count(text, 10)
    a = assign.create(db, c["id"], f"Quiz: {item['title']}", kind="quiz", content_id=item["id"], n=n, teacher_id=uid)
    if not a["items"]:
        return {"say": "I couldn't make questions from that material yet; it may still be processing, or it needs a model key "
                       "for course topics. Maths chapters work without one." if not hi else
                "Is material se abhi sawaal nahi ban paaye; shaayad abhi process ho raha hai.", "navigate": {"view": "classroom"}}
    say = (f"I've drafted a {len(a['items'])}-question quiz from {item['title']}. Please review it on the Classroom screen; shall I "
           f"publish it to {c['name']}?" if not hi else
           f"{item['title']} se {len(a['items'])} sawaalon ka quiz taiyaar hai. Classroom screen par dekh lijiye; {c['name']} ko bhej doon?")
    return {"say": say, "pending": {"kind": "school:publish", "assignment_id": a["id"], "text": a["title"]},
            "navigate": {"view": "classroom"}, "data": {"school_changed": True, "assignment_id": a["id"]}}


def _add_parent(db, uid, text, hi):
    m = re.search(r"(?:add|link|jodo)\s+(\w+(?:\s\w+)?)\s+(?:as|ko)\s+(\w+)(?:'s|s|\sko|\ske)?\s+(father|mother|parent|papa|mummy|maa|guardian)",
                  text, re.I) or re.search(r"(\w+)\s+(?:ke|ki)\s+(papa|mummy|maa|father|mother)\s+(\w+(?:\s\w+)?)", text, re.I)
    if not m:
        return {"say": "Tell me like this: 'add Suresh as Rahul's father'." if not hi else "Aise boliye: 'Suresh ko Rahul ke papa ke roop mein jodo'."}
    if m.re.pattern.startswith("(?:add"):
        parent, child, rel = m.group(1), m.group(2), m.group(3)
    else:
        child, rel, parent = m.group(1), m.group(2), m.group(3)
    s = tools.find_student(db, child)
    if not s:
        return {"say": f"I couldn't find a student called {child}." if not hi else f"{child} naam ka student nahi mila."}
    say = (f"Add {parent.title()} as {s['name']}'s {rel} and give them access to {s['name']}'s progress only? Please say yes or no." if not hi else
           f"{parent.title()} ko {s['name']} ke {rel} ke roop mein jodun? Unhe sirf {s['name']} ki jaankari milegi. Haan ya na?")
    return {"say": say, "pending": {"kind": "school:parent", "student_id": s["id"], "parent": parent, "relation": rel.lower(), "text": say}}


def _assign_teacher(db, uid, text, hi):
    m = re.search(r"assign\s+(?:teacher\s+)?(?:mr\.?|mrs\.?|ms\.?|sir|madam)?\s*(\w+(?:\s\w+)?)\s+to\s+(.+)", text, re.I)
    subject = store.subject_of(text)
    if not m or not subject:
        return {"say": "Tell me like this: 'assign Meena to science for class 8'." if not hi else "Aise boliye: 'Meena ko class 8 science do'."}
    c = _current_class(db, uid, text)
    if not c:
        return {"say": "Which class?" if not hi else "Kaunsi class?"}
    name = re.sub(r"(?i)\b(teacher|sir|madam)\b", "", m.group(1)).strip()
    say = (f"Assign {name.title()} to {subject} in {c['name']}?" if not hi else f"{name.title()} ko {c['name']} mein {subject} doon?")
    return {"say": say, "pending": {"kind": "school:teacher", "class_id": c["id"], "teacher": name, "subject": subject, "text": say}}


def _add_exam(db, uid, text, hi):
    c = _current_class(db, uid, text)
    if not c:
        return {"say": "For which class?" if not hi else "Kis class ka?"}
    due = parse_due(text)
    if not due:
        return {"say": "On which day is the test?" if not hi else "Test kis din hai?"}
    concepts = _concepts(db, text)
    day = store.today_str(due)
    title = ("Test: " + ", ".join(curriculum.BY_ID[x]["name"] if x in curriculum.BY_ID else x for x in concepts)) if concepts else f"{c['subject'].title()} test"
    store.add_exam(db, c["id"], title, day, concepts)
    return {"say": f"Scheduled {title} for {c['name']} on {day}. Students and parents will see it." if not hi else
            f"{c['name']} ka {title} {day} ko rakh diya. Students aur parents ko dikhega.", "data": {"school_changed": True}}


def _student_note(db, uid, text, hi):
    m = re.search(r"(?:note|feedback|remark)\s+(?:for|about)\s+(\w+)\s*[:,-]?\s*(.*)", text, re.I)
    if not m or not m.group(2).strip():
        return {"say": "Tell me like this: 'note for Aarav: he explained his steps well today'." if not hi else
                "Aise boliye: 'Aarav ke liye note: aaj steps achhe se samjhaye'."}
    s = tools.find_student(db, m.group(1))
    if not s:
        return {"say": f"I couldn't find {m.group(1)}." if not hi else f"{m.group(1)} nahi mila."}
    store.add_note(db, s["id"], m.group(2).strip(), uid)
    return {"say": f"Saved. {s['name']} and their parent will see it." if not hi else f"Save kar diya. {s['name']} aur unke parent dekh paayenge."}


def _class_status(db, uid, text, hi):
    c = _current_class(db, uid, text)
    if not c:
        return {"say": "Which class?" if not hi else "Kaunsi class?"}
    rows = assign.for_class(db, c["id"])
    att = store.attendance_day(db, c["id"])
    parts = []
    pub = [a for a in rows if a["status"] == "published"]
    if pub:
        a = pub[0]
        parts.append(f"{a['submitted']} of {a['enrolled']} have submitted {a['title']}" + (f", average {round(a['mean_score'] * 100)}%" if a["mean_score"] is not None else ""))
    if att["counts"].get("present") or att["counts"].get("absent"):
        absent = [r["name"] for r in att["rows"] if r["status"] == "absent"]
        parts.append(f"today {att['counts']['present']} present" + (f", absent: {', '.join(absent[:6])}" if absent else ""))
    an = assign.class_analytics(db, c["id"])
    if an["frequently_misunderstood"]:
        h = an["frequently_misunderstood"][0]
        parts.append(f"the most missed topic is {h['name'].lower()} ({round(h['rate'] * 100)}% wrong)")
    say = (f"{c['name']}: " + "; ".join(parts) + ".") if parts else f"Nothing recorded for {c['name']} yet."
    return {"say": say, "navigate": {"view": "classroom"}}


def _interventions_report(db, uid, text, hi):
    c = _current_class(db, uid, text)
    rows = insight.interventions(db, c["id"] if c else None)
    if not rows:
        return {"say": "No student shows signs of needing intervention right now." if not hi else "Abhi kisi student ko khaas madad ki zaroorat nahi dikh rahi."}
    top = rows[:3]
    say = (f"{len(rows)} student{'s' if len(rows) > 1 else ''} may need help. " + " ".join(
        f"{r['name']}: {r['reasons'][0]}{'; suggested: ' + r['recommendation'] if r['recommendation'] else ''}." for r in top) +
        " These are estimates from recorded work; please review them on the Classroom screen.")
    return {"say": say, "navigate": {"view": "classroom"}, "data": {"interventions": rows}}


def _classroom_live(db, uid, text, hi):
    from . import live_class as LC

    c = _current_class(db, uid, text)
    r = LC.handle_utterance(db, uid, text, "hinglish" if hi else "en", {"id": c["id"]} if c else None)
    return {"say": r["say"], "navigate": {"view": "classmode"}, "data": {"live": r.get("live"), "live_summary": r.get("summary"), "school_changed": True}}


def _study_today(db, uid, text, hi):
    plan = insight.today_plan(db, uid, "hinglish" if hi else "en")
    return {"say": plan["say"], "navigate": {"view": "today"}, "data": {"today": plan["items"]}}


def _my_homework(db, uid, text, hi):
    hw = assign.for_student(db, uid)
    pending = [a for a in hw if a["status"] in ("not_started", "in_progress")]
    if not pending:
        return {"say": "You have no pending homework. Well done!" if not hi else "Koi homework baaki nahi hai. Shabaash!", "navigate": {"view": "today"}}
    parts = [f"{a['title']}" + (" (overdue)" if a["overdue"] else f", due {time.strftime('%A', time.localtime(a['due']))}" if a["due"] else "") for a in pending[:3]]
    return {"say": (f"You have {len(pending)} pending: " if not hi else f"Aapke {len(pending)} kaam baaki hain: ") + "; ".join(parts) +
            (". Shall we start the first one?" if not hi else ". Pehle wala shuru karein?"), "navigate": {"view": "today"}}


def _school_update(db, uid, text, hi, child_id=None):
    if not child_id:
        return {"say": "No child is linked to your account yet." if not hi else "Aapke account se abhi koi bachcha juda nahi hai."}
    s = insight.student_school_snapshot(db, child_id)
    name = db.one("SELECT name FROM students WHERE id=?", (child_id,))["name"].replace(" (demo)", "")
    low = text.lower()
    parts = []
    if re.search(r"homework|assignment|home work|होमवर्क", low) or not any(re.search(p, low) for p in (r"attend|haziri|absent", r"exam|test|pariksha", r"time|samay", r"feedback|kaha|teacher (say|said|wrote)|what did")):
        hw = s["homework"]
        if hw["overdue"]:
            parts.append(f"{name} has {len(hw['overdue'])} overdue: {', '.join(hw['overdue'][:2])}" if not hi else f"{name} ke {len(hw['overdue'])} kaam overdue hain: {', '.join(hw['overdue'][:2])}")
        if hw["pending"]:
            parts.append(f"{len(hw['pending'])} pending: {', '.join(hw['pending'][:2])}" if not hi else f"{len(hw['pending'])} baaki: {', '.join(hw['pending'][:2])}")
        if hw["completed"]:
            c = hw["completed"][0]
            parts.append(f"completed {c['title']}" + (f" with {c['score_pct']}%" if c["score_pct"] is not None else "") if not hi else
                         f"{c['title']} poora kiya" + (f", {c['score_pct']}%" if c["score_pct"] is not None else ""))
        if not (hw["overdue"] or hw["pending"] or hw["completed"]):
            parts.append("there is no homework assigned right now" if not hi else "abhi koi homework nahi diya gaya hai")
    if re.search(r"attend|haziri|absent|school (gaya|aaya)|हाज़िरी", low):
        a = s["attendance_last_30_days"]
        parts.append((f"attended {a['present']} of {a['days_marked']} marked days this month" if a["days_marked"] else "attendance has not been marked yet")
                     if not hi else (f"is mahine {a['days_marked']} mein se {a['present']} din aaye" if a["days_marked"] else "haziri abhi lagi nahi hai"))
    if re.search(r"time|samay|kitna|how much|how long", low):
        parts.append(f"studied about {s['study_minutes_this_week']} minutes on {s['study_days_this_week']} days this week" if not hi else
                     f"is hafte {s['study_days_this_week']} din mein lagbhag {s['study_minutes_this_week']} minute padhai ki")
    if re.search(r"exam|test|pariksha|परीक्षा", low):
        ex = s["upcoming_exams"]
        parts.append(("upcoming: " + "; ".join(f"{e['title']} on {e['day']}" for e in ex)) if ex else "no exam is scheduled yet" if not hi else
                     ("aane wale: " + "; ".join(f"{e['title']} {e['day']} ko" for e in ex)) if ex else "abhi koi exam tay nahi hai")
    if re.search(r"feedback|teacher ne|kaha|said|teacher say|wrote|what did", low):
        fb = s["teacher_feedback"]
        parts.append((f"the teacher wrote: {fb[0]['text']}") if fb else "no new teacher feedback" if not hi else
                     (f"teacher ne likha: {fb[0]['text']}") if fb else "teacher ka koi naya feedback nahi")
    if re.search(r"help|madad|support|need", low):
        parts.append((("the teacher may suggest extra support: " + "; ".join(s["support_reasons"][:2])) if s["needs_extra_support"]
                      else "there are no signs that extra help is needed right now") if not hi else
                     (("thodi extra madad achhi rahegi: " + "; ".join(s["support_reasons"][:2])) if s["needs_extra_support"] else "abhi extra madad ki zaroorat nahi dikh rahi"))
    say = "; ".join(parts) + "."
    return {"say": say[0].upper() + say[1:], "navigate": None}


def school_brief(school: dict | None, lang: str) -> str:
    """One extra sentence about school for a parent's general question: homework and the next exam."""
    if not school or not school.get("classes"):
        return ""
    hi = lang != "en"
    hw = school["homework"]
    bits = []
    if hw["overdue"]:
        bits.append(f"{len(hw['overdue'])} overdue assignment{'s' if len(hw['overdue']) > 1 else ''}" if not hi else f"{len(hw['overdue'])} kaam overdue")
    if hw["pending"]:
        bits.append(f"{len(hw['pending'])} pending assignment{'s' if len(hw['pending']) > 1 else ''}" if not hi else f"{len(hw['pending'])} kaam baaki")
    if hw["completed"] and hw["completed"][0]["score_pct"] is not None:
        c = hw["completed"][0]
        bits.append(f"scored {c['score_pct']}% on {c['title']}" if not hi else f"{c['title']} mein {c['score_pct']}%")
    if school["upcoming_exams"]:
        e = school["upcoming_exams"][0]
        bits.append(f"{e['title']} on {e['day']}" if not hi else f"{e['day']} ko {e['title']}")
    if not bits:
        return ""
    return (" At school: " if not hi else " School mein: ") + "; ".join(bits) + "."


# --------------------------------------------------------------------------- confirmed changes

def confirm(db: DB, uid: str, p: dict, hi: bool) -> dict:
    kind = p["kind"]
    core = CV.confirm(db, uid, p, hi)
    if core:
        return core
    if kind == "school:enrol":
        if p.get("draft"):
            rows = db.get_kv(f"school:roster:{uid}") or []
            res = store.onboard(db, p["class_id"], rows)
            db.set_kv(f"school:roster:{uid}", None)
            n = len(res["class"]["students"])
        else:
            n = store.enroll(db, p["class_id"], p.get("ids") or [])
        return {"say": f"Done. {p['text']} now has {n} students." if not hi else f"Ho gaya. {p['text']} mein ab {n} students hain.",
                "data": {"school_changed": True}}
    if kind == "school:attendance":
        store.mark_attendance(db, p["class_id"], p["statuses"], teacher_id=uid)
        return {"say": "Attendance saved." if not hi else "Haziri save ho gayi.", "data": {"school_changed": True}}
    if kind == "school:publish":
        a = assign.publish(db, p["assignment_id"])
        return {"say": f"Published {a['title']} to {a['class_name']}." if not hi else f"{a['title']} {a['class_name']} ko bhej diya.",
                "data": {"school_changed": True}}
    if kind == "school:parent":
        par = store.link_parent(db, p["student_id"], p["parent"], p.get("relation", "parent"))
        return {"say": f"Added {par['name']}. They can sign in by voice and will only hear about their own child." if not hi else
                f"{par['name']} jud gaye. Woh awaaz se sign in kar sakte hain aur sirf apne bachche ke baare mein sunenge.",
                "data": {"school_changed": True}}
    if kind == "school:teacher":
        t = store.teacher_by_name(db, p["teacher"])
        store.assign_teacher(db, p["class_id"], t["id"], p["subject"])
        return {"say": f"{t['name']} now teaches {p['subject']} in that class." if not hi else f"{t['name']} ab us class mein {p['subject']} padhayenge.",
                "data": {"school_changed": True}}
    return {"say": "Okay." if not hi else "Theek hai."}
