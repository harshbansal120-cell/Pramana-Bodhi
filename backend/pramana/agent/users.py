"""Three kinds of user: student, teacher, parent.

Students keep living in the shared `students` table (mastery, events and Guru memory are keyed by it).
Teachers and parents are rows in `users`; a parent sees only the children linked in `guardianships`.

There is no login yet (the app never had one): a person picks who they are on the welcome screen.
Every parent-facing read still goes through `children_of` so a parent can only hear about their own child.
"""
from __future__ import annotations

import time
import uuid

from ..db import DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, name TEXT, role TEXT, language TEXT, created_at REAL, meta TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS guardianships(parent_id TEXT, student_id TEXT, relation TEXT DEFAULT 'parent',
  PRIMARY KEY(parent_id, student_id));
CREATE TABLE IF NOT EXISTS agent_turns(
  id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, user_id TEXT, ts REAL, speaker TEXT, text TEXT, meta TEXT DEFAULT '{}');
CREATE INDEX IF NOT EXISTS agent_turns_user ON agent_turns(role, user_id, id);
"""

ROLES = ("student", "teacher", "parent")


def ensure(db: DB) -> None:
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()


def create(db: DB, name: str, role: str, language: str = "en", children: list[str] | None = None) -> dict:
    ensure(db)
    if role not in ("teacher", "parent"):
        raise ValueError("create students through /api/students")
    uid = f"{role[0]}-{uuid.uuid4().hex[:8]}"
    db.x("INSERT INTO users(id, name, role, language, created_at) VALUES(?,?,?,?,?)",
         (uid, name.strip(), role, language, time.time()))
    if role == "parent":
        set_children(db, uid, children or [])
    return get(db, role, uid)


def get(db: DB, role: str, user_id: str) -> dict | None:
    ensure(db)
    if role == "student":
        s = db.one("SELECT * FROM students WHERE id=?", (user_id,))
        return {**s, "role": "student"} if s else None
    u = db.one("SELECT * FROM users WHERE id=? AND role=?", (user_id, role))
    if u and role == "parent":
        u["children"] = children_of(db, user_id)
    return u


def list_users(db: DB, role: str) -> list[dict]:
    ensure(db)
    if role == "student":
        return [{**s, "role": "student"} for s in db.q("SELECT * FROM students ORDER BY created_at")]
    rows = db.q("SELECT * FROM users WHERE role=? ORDER BY created_at", (role,))
    for r in rows:
        if role == "parent":
            r["children"] = children_of(db, r["id"])
    return rows


def update(db: DB, role: str, user_id: str, name: str | None = None, language: str | None = None) -> dict:
    ensure(db)
    if role == "student":
        if name:
            db.x("UPDATE students SET name=? WHERE id=?", (name, user_id))
        if language:
            db.x("UPDATE students SET language=? WHERE id=?", (language, user_id))
    else:
        if name:
            db.x("UPDATE users SET name=? WHERE id=?", (name, user_id))
        if language:
            db.x("UPDATE users SET language=? WHERE id=?", (language, user_id))
    return get(db, role, user_id)


def set_children(db: DB, parent_id: str, student_ids: list[str]) -> None:
    ensure(db)
    db.x("DELETE FROM guardianships WHERE parent_id=?", (parent_id,))
    for sid in student_ids:
        if db.one("SELECT 1 FROM students WHERE id=?", (sid,)):
            db.x("INSERT OR IGNORE INTO guardianships(parent_id, student_id) VALUES(?,?)", (parent_id, sid))


def children_of(db: DB, parent_id: str) -> list[dict]:
    ensure(db)
    return db.q("SELECT s.id, s.name, s.language FROM guardianships g JOIN students s ON s.id=g.student_id "
                "WHERE g.parent_id=? ORDER BY s.name", (parent_id,))


def is_child(db: DB, parent_id: str, student_id: str) -> bool:
    return any(c["id"] == student_id for c in children_of(db, parent_id))


def log(db: DB, role: str, user_id: str, speaker: str, text: str, meta: str = "{}") -> None:
    ensure(db)
    db.x("INSERT INTO agent_turns(role, user_id, ts, speaker, text, meta) VALUES(?,?,?,?,?,?)",
         (role, user_id, time.time(), speaker, text, meta))


def history(db: DB, role: str, user_id: str, n: int = 8) -> list[dict]:
    """Recent conversation, oldest first. Students' lesson turns live in guru_turns."""
    ensure(db)
    if role == "student":
        from ..guru import memory

        memory.ensure(db)
        rows = db.q("SELECT role AS speaker, text FROM guru_turns WHERE student_id=? ORDER BY id DESC LIMIT ?", (user_id, n))
    else:
        rows = db.q("SELECT speaker, text FROM agent_turns WHERE role=? AND user_id=? ORDER BY id DESC LIMIT ?", (role, user_id, n))
    return rows[::-1]
