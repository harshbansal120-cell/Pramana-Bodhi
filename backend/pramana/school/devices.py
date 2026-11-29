"""Shared Device Mode: one tablet, many students, separate learning records.

A device is registered to a class. Students on it switch by voice ("Main Diya hoon", "ab Kabir ki baari") or a tap;
each switch closes the previous student's session and opens the next one's. Identity and learning state belong to the
student, never to the device: the device only remembers who used it and when.
"""
from __future__ import annotations

import re
import time
import uuid

from ..agent import tools, users
from ..db import DB
from . import store

SCHEMA = """
CREATE TABLE IF NOT EXISTS school_devices(
  id TEXT PRIMARY KEY, name TEXT, class_id TEXT, mode TEXT DEFAULT 'shared', created_at REAL, last_seen REAL);
CREATE TABLE IF NOT EXISTS school_device_sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT, student_id TEXT, started_at REAL, ended_at REAL);
"""

SWITCH_RE = re.compile(r"(main|mai|i am|i'm|this is|mera naam|my name is)\s+(\w+)|(\w+)\s+(ki|ka|ke)\s+(baari|turn)|"
                       r"(switch to|now it'?s|ab)\s+(\w+)|next student|agla (student|bachcha)|(\w+)'?s turn", re.I)


def ensure(db: DB) -> None:
    store.ensure(db)
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()


def register(db: DB, name: str, class_id: str | None, mode: str = "shared") -> dict:
    ensure(db)
    did = f"d-{uuid.uuid4().hex[:8]}"
    db.x("INSERT INTO school_devices(id, name, class_id, mode, created_at, last_seen) VALUES(?,?,?,?,?,?)",
         (did, name or "Shared tablet", class_id, mode, time.time(), time.time()))
    return get(db, did)


def get(db: DB, device_id: str) -> dict:
    ensure(db)
    d = db.one("SELECT * FROM school_devices WHERE id=?", (device_id,))
    if not d:
        raise KeyError(device_id)
    d["roster"] = store.roster(db, d["class_id"]) if d["class_id"] else db.q("SELECT id, name, language FROM students ORDER BY name LIMIT 60")
    d["class_name"] = store.get_class(db, d["class_id"])["name"] if d["class_id"] else None
    cur = db.one("SELECT * FROM school_device_sessions WHERE device_id=? AND ended_at IS NULL ORDER BY id DESC LIMIT 1", (device_id,))
    d["current_student"] = cur["student_id"] if cur else None
    d["recent"] = db.q("SELECT s.student_id, st.name, s.started_at, s.ended_at FROM school_device_sessions s JOIN students st ON st.id=s.student_id "
                       "WHERE s.device_id=? ORDER BY s.id DESC LIMIT 15", (device_id,))
    return d


def switch(db: DB, device_id: str, student_id: str | None = None, name: str | None = None, text: str | None = None) -> dict:
    """Close the current student's session on this device and open the next one's. Returns the student profile."""
    d = get(db, device_id)
    pool = d["roster"]
    st = None
    if student_id:
        st = next((s for s in pool if s["id"] == student_id), None) or db.one("SELECT id, name FROM students WHERE id=?", (student_id,))
    elif name:
        st = tools.find_student(db, name, pool)
    elif text:
        if re.search(r"next student|agla (student|bachcha)", text, re.I) and pool:
            ids = [s["id"] for s in pool]
            i = ids.index(d["current_student"]) + 1 if d["current_student"] in ids else 0
            st = pool[i % len(pool)]
        else:
            m = SWITCH_RE.search(text)
            cand = next((g for g in (m.groups() if m else ()) if g and g.lower() not in
                         ("main", "mai", "i", "am", "this", "is", "ki", "ka", "ke", "baari", "turn", "ab", "switch", "to", "now", "mera", "naam", "my", "name")), None)
            st = tools.find_student(db, cand or text, pool)
    if not st:
        raise KeyError(name or text or student_id or "student")
    now = time.time()
    db.x("UPDATE school_device_sessions SET ended_at=? WHERE device_id=? AND ended_at IS NULL", (now, device_id))
    db.x("INSERT INTO school_device_sessions(device_id, student_id, started_at) VALUES(?,?,?)", (device_id, st["id"], now))
    db.x("UPDATE school_devices SET last_seen=? WHERE id=?", (now, device_id))
    return users.get(db, "student", st["id"])
