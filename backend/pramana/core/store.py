"""Tables owned by the Intelligence Core (same SQLite file as everything else)."""
from __future__ import annotations

from ..db import DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS core_teachback(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, concept_id TEXT, ts REAL, text TEXT, score REAL,
  ideas_hit TEXT DEFAULT '[]', ideas_missing TEXT DEFAULT '[]', misconceptions TEXT DEFAULT '[]', listener_id TEXT,
  feedback TEXT DEFAULT '', source TEXT DEFAULT 'rubric');
CREATE TABLE IF NOT EXISTS core_milestones(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, ts REAL, kind TEXT, concept_id TEXT, text TEXT, seen INTEGER DEFAULT 0,
  UNIQUE(student_id, kind, concept_id));
CREATE TABLE IF NOT EXISTS core_lessons(
  id INTEGER PRIMARY KEY AUTOINCREMENT, class_id TEXT, owner TEXT, concept_id TEXT, started REAL, ended REAL, rounds INTEGER,
  participants TEXT DEFAULT '[]', correct INTEGER, answers INTEGER, misconceptions TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS core_cohorts(student_id TEXT PRIMARY KEY, cohort TEXT, since REAL);
CREATE TABLE IF NOT EXISTS core_confidence(
  id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, concept_id TEXT, ts REAL, stated TEXT, correct INTEGER);
"""


def ensure(db: DB) -> None:
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()
