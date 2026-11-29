"""Classroom records: classes, rosters, teachers per subject, parent links, attendance, content, exams and notes.

Every table sits in the same SQLite file as the rest of Pramana and refers to the existing `students` and `users`
rows, so the teacher, student and parent experiences all read one set of records.
"""
from __future__ import annotations

import json
import re
import time
import uuid

from ..agent import users
from ..db import DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS school_classes(
  id TEXT PRIMARY KEY, name TEXT, grade TEXT, subject TEXT, section TEXT, session TEXT, created_at REAL, created_by TEXT);
CREATE TABLE IF NOT EXISTS school_class_teachers(
  class_id TEXT, teacher_id TEXT, subject TEXT, PRIMARY KEY(class_id, teacher_id, subject));
CREATE TABLE IF NOT EXISTS school_enrolments(
  class_id TEXT, student_id TEXT, roll_no TEXT, joined_at REAL, PRIMARY KEY(class_id, student_id));
CREATE TABLE IF NOT EXISTS school_attendance(
  class_id TEXT, student_id TEXT, day TEXT, status TEXT, marked_by TEXT, ts REAL, PRIMARY KEY(class_id, student_id, day));
CREATE TABLE IF NOT EXISTS school_content(
  id INTEGER PRIMARY KEY AUTOINCREMENT, class_id TEXT, kind TEXT, title TEXT, chapter TEXT, source_id TEXT, file_path TEXT,
  url TEXT, concept_ids TEXT DEFAULT '[]', body TEXT DEFAULT '', status TEXT DEFAULT 'ready', published INTEGER DEFAULT 1,
  created_at REAL, created_by TEXT);
CREATE TABLE IF NOT EXISTS school_assignments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, class_id TEXT, title TEXT, kind TEXT, instructions TEXT DEFAULT '', due REAL,
  items TEXT DEFAULT '[]', status TEXT DEFAULT 'draft', content_id INTEGER, concept_ids TEXT DEFAULT '[]',
  created_at REAL, created_by TEXT, published_at REAL);
CREATE TABLE IF NOT EXISTS school_submissions(
  assignment_id INTEGER, student_id TEXT, answers TEXT DEFAULT '{}', results TEXT DEFAULT '{}', score REAL,
  status TEXT DEFAULT 'in_progress', feedback TEXT DEFAULT '', started_at REAL, submitted_at REAL, graded_at REAL,
  PRIMARY KEY(assignment_id, student_id));
CREATE TABLE IF NOT EXISTS school_exams(
  id INTEGER PRIMARY KEY AUTOINCREMENT, class_id TEXT, title TEXT, day TEXT, concept_ids TEXT DEFAULT '[]', created_at REAL);
CREATE TABLE IF NOT EXISTS school_notes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, teacher_id TEXT, text TEXT, kind TEXT DEFAULT 'feedback',
  ts REAL, shared_with_parent INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS school_interventions(
  key TEXT PRIMARY KEY, student_id TEXT, status TEXT, note TEXT DEFAULT '', reviewed_by TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS school_activity(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, ts REAL, kind TEXT, ref TEXT);
CREATE INDEX IF NOT EXISTS school_activity_student ON school_activity(student_id, ts);
"""

SUBJECTS = {"maths": ["math", "maths", "mathematics", "ganit", "गणित"], "science": ["science", "vigyan", "विज्ञान"],
            "english": ["english", "अंग्रेज़ी", "angrezi"], "hindi": ["hindi", "हिंदी"],
            "social science": ["social science", "social studies", "sst", "samajik"], "computer": ["computer", "it"],
            "physics": ["physics"], "chemistry": ["chemistry"], "biology": ["biology"]}
STATUSES = ("present", "absent", "late", "excused")


def ensure(db: DB) -> None:
    users.ensure(db)
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()


def today_str(t: float | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(t or time.time()))


def subject_of(text: str) -> str | None:
    low = text.lower()
    for s, words in SUBJECTS.items():
        if any(re.search(rf"\b{re.escape(w)}\b", low) for w in words):
            return s
    return None


# --------------------------------------------------------------------------- classes

def create_class(db: DB, grade: str, subject: str, section: str = "", session: str = "", teacher_id: str | None = None,
                 name: str | None = None) -> dict:
    ensure(db)
    grade, subject = str(grade).strip(), (subject or "general").strip().lower()
    section = (section or "").strip().upper()
    name = name or f"Class {grade} {subject.title()}" + (f" {section}" if section else "")
    cid = f"c-{uuid.uuid4().hex[:8]}"
    db.x("INSERT INTO school_classes(id, name, grade, subject, section, session, created_at, created_by) VALUES(?,?,?,?,?,?,?,?)",
         (cid, name, grade, subject, section, session or time.strftime("%Y-%y"), time.time(), teacher_id))
    if teacher_id:
        assign_teacher(db, cid, teacher_id, subject)
    return get_class(db, cid)


def get_class(db: DB, class_id: str) -> dict:
    ensure(db)
    c = db.one("SELECT * FROM school_classes WHERE id=?", (class_id,))
    if not c:
        raise KeyError(class_id)
    c["students"] = roster(db, class_id)
    c["teachers"] = db.q("SELECT t.teacher_id, t.subject, u.name FROM school_class_teachers t LEFT JOIN users u ON u.id=t.teacher_id "
                         "WHERE t.class_id=?", (class_id,))
    return c


def list_classes(db: DB, teacher_id: str | None = None) -> list[dict]:
    ensure(db)
    rows = db.q("SELECT c.*, (SELECT COUNT(*) FROM school_enrolments e WHERE e.class_id=c.id) AS n_students FROM school_classes c "
                "ORDER BY c.created_at DESC")
    if teacher_id:
        mine = {r["class_id"] for r in db.q("SELECT class_id FROM school_class_teachers WHERE teacher_id=?", (teacher_id,))}
        rows = [r for r in rows if r["id"] in mine or r["created_by"] == teacher_id] or rows
    return rows


def find_class(db: DB, text: str, teacher_id: str | None = None) -> dict | None:
    """'class 8 maths' / 'section B' -> the best matching class (or None)."""
    rows = list_classes(db, teacher_id)
    if not rows:
        return None
    low = text.lower()
    g = re.search(r"(?:class|kaksha|grade)\s*(\d{1,2})|\b(\d{1,2})(?:st|nd|rd|th)\b", low)
    grade = (g.group(1) or g.group(2)) if g else None
    subj = subject_of(text)
    sec = re.search(r"section\s*([a-z])\b", low)

    def score(c: dict) -> int:
        return (3 if grade and c["grade"] == grade else 0) + (2 if subj and c["subject"] == subj else 0) + \
               (2 if sec and c["section"].lower() == sec.group(1) else 0) + (1 if c["name"].lower() in low else 0)
    best = max(rows, key=score)
    return best if score(best) > 0 else None


def assign_teacher(db: DB, class_id: str, teacher_id: str, subject: str) -> None:
    ensure(db)
    db.x("INSERT OR IGNORE INTO school_class_teachers(class_id, teacher_id, subject) VALUES(?,?,?)", (class_id, teacher_id, subject.lower()))


def teacher_by_name(db: DB, name: str, create: bool = True) -> dict | None:
    ensure(db)
    low = name.strip().lower()
    for t in users.list_users(db, "teacher"):
        if t["name"].lower() == low or t["name"].lower().split()[0] == low.split()[0]:
            return t
    return users.create(db, name.strip().title(), "teacher", "en") if create else None


# --------------------------------------------------------------------------- rosters

def roster(db: DB, class_id: str) -> list[dict]:
    return db.q("SELECT s.id, s.name, s.language, e.roll_no FROM school_enrolments e JOIN students s ON s.id=e.student_id "
                "WHERE e.class_id=? ORDER BY CAST(e.roll_no AS INTEGER), s.name", (class_id,))


def classes_of_student(db: DB, student_id: str) -> list[dict]:
    ensure(db)
    return db.q("SELECT c.* FROM school_enrolments e JOIN school_classes c ON c.id=e.class_id WHERE e.student_id=?", (student_id,))


def enroll(db: DB, class_id: str, student_ids: list[str]) -> int:
    get_class(db, class_id)
    n = 0
    for i, sid in enumerate(student_ids):
        if db.one("SELECT 1 FROM students WHERE id=?", (sid,)):
            n += db.x("INSERT OR IGNORE INTO school_enrolments(class_id, student_id, roll_no, joined_at) VALUES(?,?,?,?)",
                      (class_id, sid, "", time.time())) and 1
    return len(roster(db, class_id))


def parse_roster(text: str) -> list[dict]:
    """Pasted or CSV roster -> rows. Accepts 'name', 'roll, name', 'name, parent', 'name, roll, parent name, language'."""
    rows = []
    for line in text.splitlines():
        parts = [p.strip() for p in re.split(r"[,\t;|]", line) if p.strip()]
        if not parts or parts[0].lower() in ("name", "student", "roll", "roll no", "s.no"):
            continue
        row = {"name": None, "roll_no": "", "parent": None, "language": None}
        for p in parts:
            if re.fullmatch(r"\d{1,4}", p) and not row["roll_no"]:
                row["roll_no"] = p
            elif p.lower() in ("en", "english", "hi", "hindi", "hinglish"):
                row["language"] = {"english": "en", "hindi": "hinglish", "hi": "hinglish"}.get(p.lower(), p.lower())
            elif row["name"] is None:
                row["name"] = p
            elif row["parent"] is None:
                row["parent"] = p
        if row["name"]:
            rows.append(row)
    return rows


def onboard(db: DB, class_id: str, rows: list[dict], default_language: str = "hinglish") -> dict:
    """Bulk onboarding: create students (reusing an existing record with the same name), enrol them, link parents."""
    ensure(db)
    get_class(db, class_id)
    created, reused, parents = 0, 0, 0
    for r in rows:
        name = r["name"].strip()
        s = db.one("SELECT id FROM students WHERE lower(name)=lower(?)", (name,))
        if s:
            sid = s["id"]
            reused += 1
        else:
            sid = f"s-{uuid.uuid4().hex[:8]}"
            db.x("INSERT INTO students(id, name, level, language, created_at) VALUES(?,?,?,?,?)",
                 (sid, name, "beginner", r.get("language") or default_language, time.time()))
            created += 1
        db.x("INSERT OR REPLACE INTO school_enrolments(class_id, student_id, roll_no, joined_at) VALUES(?,?,?,?)",
             (class_id, sid, r.get("roll_no") or "", time.time()))
        if r.get("parent"):
            link_parent(db, sid, r["parent"])
            parents += 1
    return {"created": created, "existing": reused, "parents_linked": parents, "class": get_class(db, class_id)}


def link_parent(db: DB, student_id: str, parent_name: str, relation: str = "parent") -> dict:
    """Create (or reuse) a parent account and link it to the student. A parent only ever sees linked children."""
    ensure(db)
    p = next((u for u in users.list_users(db, "parent") if u["name"].lower() == parent_name.strip().lower()), None)
    if not p:
        p = users.create(db, parent_name.strip().title(), "parent", "hinglish")
    db.x("INSERT OR IGNORE INTO guardianships(parent_id, student_id, relation) VALUES(?,?,?)", (p["id"], student_id, relation))
    return users.get(db, "parent", p["id"])


# --------------------------------------------------------------------------- attendance

def mark_attendance(db: DB, class_id: str, statuses: dict[str, str], day: str | None = None, teacher_id: str | None = None) -> dict:
    ensure(db)
    day = day or today_str()
    for sid, st in statuses.items():
        st = st if st in STATUSES else "present"
        db.x("INSERT OR REPLACE INTO school_attendance(class_id, student_id, day, status, marked_by, ts) VALUES(?,?,?,?,?,?)",
             (class_id, sid, day, st, teacher_id, time.time()))
    return attendance_day(db, class_id, day)


def attendance_day(db: DB, class_id: str, day: str | None = None) -> dict:
    day = day or today_str()
    marks = {r["student_id"]: r["status"] for r in db.q("SELECT student_id, status FROM school_attendance WHERE class_id=? AND day=?",
                                                         (class_id, day))}
    rows = [{**s, "status": marks.get(s["id"])} for s in roster(db, class_id)]
    return {"class_id": class_id, "day": day, "rows": rows,
            "counts": {st: sum(1 for r in rows if r["status"] == st) for st in (*STATUSES, None)}}


def attendance_summary(db: DB, student_id: str, days: int = 30) -> dict:
    ensure(db)
    since = today_str(time.time() - days * 86400)
    rows = db.q("SELECT day, status FROM school_attendance WHERE student_id=? AND day>=? ORDER BY day DESC", (student_id, since))
    n = len(rows)
    present = sum(1 for r in rows if r["status"] in ("present", "late"))
    return {"days_marked": n, "present": present, "absent": sum(1 for r in rows if r["status"] == "absent"),
            "rate": round(present / n, 3) if n else None, "recent": rows[:10]}


# --------------------------------------------------------------------------- content, exams, notes

def add_content(db: DB, class_id: str | None, kind: str, title: str, *, chapter: str = "", source_id: str | None = None,
                file_path: str | None = None, url: str | None = None, concept_ids: list[str] | None = None, body: str = "",
                status: str = "ready", teacher_id: str | None = None) -> dict:
    ensure(db)
    cid = db.x("INSERT INTO school_content(class_id, kind, title, chapter, source_id, file_path, url, concept_ids, body, status, "
               "created_at, created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (class_id, kind, title, chapter, source_id, file_path, url, json.dumps(concept_ids or []), body, status, time.time(), teacher_id))
    return get_content(db, cid)


def get_content(db: DB, content_id: int) -> dict:
    c = db.one("SELECT * FROM school_content WHERE id=?", (content_id,))
    if not c:
        raise KeyError(content_id)
    c["concept_ids"] = json.loads(c["concept_ids"] or "[]")
    if c["source_id"]:
        c["units"] = db.one("SELECT COUNT(*) AS n FROM units WHERE source_id=?", (c["source_id"],))["n"]
    return c


def content_for_class(db: DB, class_id: str) -> list[dict]:
    ensure(db)
    return [get_content(db, r["id"]) for r in db.q("SELECT id FROM school_content WHERE class_id=? ORDER BY created_at DESC", (class_id,))]


def content_for_student(db: DB, student_id: str) -> list[dict]:
    out = []
    for c in classes_of_student(db, student_id):
        for item in content_for_class(db, c["id"]):
            if item["published"]:
                out.append({**item, "class_name": c["name"]})
    return out


def add_exam(db: DB, class_id: str, title: str, day: str, concept_ids: list[str] | None = None) -> dict:
    ensure(db)
    eid = db.x("INSERT INTO school_exams(class_id, title, day, concept_ids, created_at) VALUES(?,?,?,?,?)",
               (class_id, title, day, json.dumps(concept_ids or []), time.time()))
    return db.one("SELECT * FROM school_exams WHERE id=?", (eid,))


def upcoming_exams(db: DB, student_id: str | None = None, class_id: str | None = None) -> list[dict]:
    ensure(db)
    ids = [class_id] if class_id else [c["id"] for c in classes_of_student(db, student_id)] if student_id else None
    rows = db.q("SELECT e.*, c.name AS class_name FROM school_exams e JOIN school_classes c ON c.id=e.class_id WHERE e.day>=? ORDER BY e.day",
                (today_str(),))
    return [r for r in rows if ids is None or r["class_id"] in ids]


def add_note(db: DB, student_id: str, text: str, teacher_id: str | None = None, kind: str = "feedback", share: bool = True) -> dict:
    ensure(db)
    nid = db.x("INSERT INTO school_notes(student_id, teacher_id, text, kind, ts, shared_with_parent) VALUES(?,?,?,?,?,?)",
               (student_id, teacher_id, text, kind, time.time(), int(share)))
    return db.one("SELECT * FROM school_notes WHERE id=?", (nid,))


def notes_for(db: DB, student_id: str, parent_view: bool = False) -> list[dict]:
    ensure(db)
    sql = "SELECT n.*, u.name AS teacher FROM school_notes n LEFT JOIN users u ON u.id=n.teacher_id WHERE n.student_id=?"
    if parent_view:
        sql += " AND n.shared_with_parent=1"
    return db.q(sql + " ORDER BY n.ts DESC LIMIT 20", (student_id,))


def log_activity(db: DB, student_id: str, kind: str, ref: str = "") -> None:
    ensure(db)
    db.x("INSERT INTO school_activity(student_id, ts, kind, ref) VALUES(?,?,?,?)", (student_id, time.time(), kind, ref))
