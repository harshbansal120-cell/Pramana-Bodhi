"""Offline Mode: lessons, practice and quizzes that keep working without internet, synced when it returns.

A *lesson pack* is downloaded once while online: for each concept, the designed explanation (steps with pictures),
and a bank of checked problems with their keys, hints, worked solutions and, for every known wrong answer, the
misconception it signals and the explanation to give. The browser keeps the pack and checks answers itself.

Every answer given offline is queued on the device and sent to `sync` later; the server replays it through the same
diagnosis and learner model as an online answer, exactly once per answer (by its id). Full generative AI is not
available offline: explanations are the designed ones, and open questions wait for connectivity.
"""
from __future__ import annotations

import random
import time

from ..db import DB
from ..guru import attempts, curriculum, memory, misconceptions as M, problems as P, teach
from ..guru.diagnosis import classify
from ..guru.spoken import fmt
from ..service import load_model, save_updates, today
from . import store

SCHEMA = "CREATE TABLE IF NOT EXISTS school_offline_synced(id TEXT PRIMARY KEY, student_id TEXT, ts REAL);"
PACK_VERSION = 1


def ensure(db: DB) -> None:
    store.ensure(db)
    with db._lock:
        db._conn.executescript(SCHEMA)
        db._conn.commit()


def _problem_entry(pr: P.Problem, lang: str) -> dict:
    bugs = {}
    for mid, v in pr.bugs.items():
        if mid in M.BY_ID and v != pr.answer:
            bugs[v] = {"misconception": mid, "name": M.BY_ID[mid].name, "remedy": M.remedy(M.BY_ID[mid], pr.params, lang)}
    return {"problem": pr.to_dict(), "text": pr.text, "key": pr.answer, "key_text": fmt(pr.key), "bugs": bugs,
            "hint": P.hint(pr, lang), "solution": P.solution(pr, lang), "difficulty": pr.difficulty}


def pack(db: DB, student_id: str | None = None, class_id: str | None = None, concepts: list[str] | None = None,
         per_concept: int = 12, lang: str | None = None, seed: int | None = None) -> dict:
    ensure(db)
    rng = random.Random(seed)
    if student_id:
        st = db.one("SELECT id, name, language FROM students WHERE id=?", (student_id,))
        if not st:
            raise KeyError(student_id)
        lang = lang or ("en" if st["language"] == "en" else "hinglish")
    lang = lang or "hinglish"
    ids = [c for c in (concepts or [c["id"] for c in curriculum.CONCEPTS]) if c in curriculum.BY_ID and c != "m-arith"]
    out = []
    for cid in ids:
        probs, avoid = [], []
        for i in range(per_concept):
            pr = P.make(cid, 1 + i * 3 // per_concept, "neutral", lang, rng, avoid=avoid)
            avoid.append(pr.params)
            probs.append(_problem_entry(pr, lang))
        out.append({"id": cid, "name": curriculum.BY_ID[cid]["name"], "topic": curriculum.BY_ID[cid]["topic"],
                    "summary": curriculum.BY_ID[cid]["summary"], "card": teach.designed(cid, lang, "kitchen", seed=seed),
                    "problems": probs})
    roster = store.roster(db, class_id) if class_id else ([{"id": student_id, "name": st["name"]}] if student_id else [])
    content = []
    for c in (store.content_for_class(db, class_id) if class_id else store.content_for_student(db, student_id) if student_id else [])[:10]:
        if c.get("source_id"):
            units = db.q("SELECT text FROM units WHERE source_id=? AND kind!='figure' ORDER BY order_idx LIMIT 60", (c["source_id"],))
            content.append({"id": c["id"], "title": c["title"], "kind": c["kind"], "text": [u["text"] for u in units]})
    return {"version": PACK_VERSION, "generated_at": time.time(), "lang": lang, "student_id": student_id, "class_id": class_id,
            "roster": roster, "concepts": out, "content": content}


def sync(db: DB, responses: list[dict]) -> dict:
    """Replay answers given offline: [{id, student_id, problem, answer, ts}]. Idempotent by response id."""
    ensure(db)
    done, skipped, failed = 0, 0, 0
    for r in responses:
        rid = str(r.get("id") or "")
        if not rid or db.one("SELECT 1 FROM school_offline_synced WHERE id=?", (rid,)):
            skipped += 1
            continue
        sid = r.get("student_id")
        try:
            if not db.one("SELECT 1 FROM students WHERE id=?", (sid,)):
                raise KeyError(sid)
            pr = P.Problem.from_dict(r["problem"])
            ev = classify(pr, str(r.get("answer", "")))
            if ev.kind not in ("no_number", "speech", "unclear_audio"):
                diag = memory.load_diagnoser(db, sid)
                diag.update(pr, ev, str(r.get("answer", "")))
                memory.save_diagnoser(db, sid, diag)
                attempts.record(db, sid, pr, ev, "offline", str(r.get("answer", "")))
                model = load_model(db, sid, curriculum.graph())
                sc = 1.0 if ev.kind == "correct" else 0.0
                ups = model.observe(pr.concept, sc, "numeric", pr.difficulty, today(), weight=0.9)
                save_updates(db, sid, model, ups, "offline", sc, str(r.get("answer", "")))
            db.x("INSERT INTO school_offline_synced(id, student_id, ts) VALUES(?,?,?)", (rid, sid, r.get("ts") or time.time()))
            done += 1
        except Exception:
            failed += 1
    return {"synced": done, "already_synced": skipped, "failed": failed}
