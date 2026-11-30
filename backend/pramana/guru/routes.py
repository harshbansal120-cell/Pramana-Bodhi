"""HTTP routes for Guru (the voice tutor of Pramāṇa Bodhi), mounted under /api/guru by `pramana.api`."""
from __future__ import annotations

import logging
import random
import re
import threading
import time
import uuid

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from .. import config
from ..db import get_db
from . import contexts, curriculum, grounding, memory, misconceptions as M, session as S, simulate as SM, teacher as TS
from ..uploads import LIMITS, read_limited
from .. import auth

router = APIRouter(prefix="/api/guru", tags=["guru"])
db = get_db()
memory.ensure(db)


def _guard(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except KeyError as e:
        raise HTTPException(404, f"not found: {e}")


class StartIn(BaseModel):
    student_id: str
    text: str | None = None
    concept: str | None = None
    lang: str | None = None
    context: str | None = None


class TurnIn(BaseModel):
    student_id: str
    text: str
    asr_confidence: float | None = None       # from the browser recogniser; None for typed input
    alternatives: list[str] | None = None     # the recogniser's other hypotheses


@router.get("/curriculum")
def get_curriculum():
    g = curriculum.graph()
    return {"concepts": curriculum.CONCEPTS, "edges": [{"from": p, "to": c} for c, ps in g.prereqs.items() for p in ps],
            "misconceptions": [{"id": m.id, "concept": m.concept, "category": m.category, "name": m.name, "belief": m.belief,
                                "activity": m.activity} for m in M.LIBRARY],
            "contexts": {k: v["label"] for k, v in contexts.CONTEXTS.items()}}


@router.post("/start")
def start(body: StartIn, request: Request):
    auth.require_student(request, body.student_id)
    return _guard(S.start, db, body.student_id, body.text, body.concept, body.lang, body.context)


@router.post("/turn")
def turn(body: TurnIn, request: Request):
    auth.require_student(request, body.student_id)
    if not body.text.strip():
        raise HTTPException(400, "empty turn")
    return _guard(S.turn, db, body.student_id, body.text, body.asr_confidence, body.alternatives)


@router.get("/students/{student_id}/state")
def state(student_id: str):
    return _guard(S.state, db, student_id)


@router.post("/students/{student_id}/reset")
def reset(student_id: str):
    db.set_kv(S._key(student_id), None)
    return {"ok": True}


# --------------------------------------------------------------------------- teacher

class AskIn(BaseModel):
    question: str


class PracticeIn(BaseModel):
    concept: str
    group: str = "on-track"
    n: int = 5
    context: str = "neutral"
    lang: str = "en"
    misconception: str | None = None


@router.get("/teacher/overview")
def overview():
    return TS.overview(db)


@router.get("/teacher/students/{student_id}")
def teacher_student(student_id: str):
    return _guard(TS.student_detail, db, student_id)


@router.post("/teacher/ask")
def teacher_ask(body: AskIn):
    return TS.ask(db, body.question)


@router.post("/teacher/practice")
def teacher_practice(body: PracticeIn):
    if body.concept not in curriculum.BY_ID:
        raise HTTPException(404, "unknown concept")
    return TS.practice_set(db, body.concept, body.group, max(1, min(body.n, 12)), body.context, body.lang, body.misconception)


@router.get("/teacher/oral/{concept}")
def teacher_oral(concept: str, lang: str = "en"):
    if concept not in curriculum.BY_ID:
        raise HTTPException(404, "unknown concept")
    return TS.oral_assessment(concept, 4, lang)


@router.get("/teacher/sources")
def teacher_sources():
    ids = grounding.guru_sources(db)
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    return db.q(f"SELECT s.id, s.title, s.kind, (SELECT COUNT(*) FROM units u WHERE u.source_id=s.id) AS units "
                f"FROM sources s WHERE s.id IN ({marks})", ids)


@router.post("/teacher/upload")
async def teacher_upload(title: str = Form(""), concept_ids: str = Form(""), file: UploadFile = File(...)):
    """Upload a chapter PDF (e.g. NCERT). It is parsed into citable page units; no model call is needed."""
    from ..ingest import pipeline

    if (file.filename or "").lower().rsplit(".", 1)[-1] != "pdf":
        raise HTTPException(400, "upload a PDF chapter")
    sid = re.sub(r"[^a-z0-9]+", "-", (title or file.filename or "chapter").lower()).strip("-")[:40] or "chapter"
    sid = f"guru-{sid}-{uuid.uuid4().hex[:4]}"
    dest = config.RAW / f"{sid}.pdf"
    dest.write_bytes(await read_limited(file, LIMITS["document"]))
    logs: list[str] = []
    pipeline.ingest_source(db, {"id": sid, "kind": "textbook", "title": title or file.filename, "path": str(dest)}, logs.append)
    grounding.attach_source(db, sid, [c for c in concept_ids.split(",") if c in curriculum.BY_ID])

    def embed():                                   # best effort: the lexical search works without it
        try:
            from ..api import refresh_index
            from ..embed import embed_missing_units

            embed_missing_units(db)
            refresh_index()                        # the textbook tutor sees the new pages without a restart
        except Exception as e:
            logging.getLogger("pramana").warning("embedding the upload failed: %s", e)
    threading.Thread(target=embed, daemon=True).start()
    units = db.one("SELECT COUNT(*) AS n FROM units WHERE source_id=?", (sid,))["n"]
    return {"source_id": sid, "units": units, "log": logs}


# --------------------------------------------------------------------------- demo class (simulated)

FIRST = ("Aarav Ananya Vihaan Diya Arjun Saanvi Reyansh Aadhya Ishaan Kavya Kabir Myra Rohan Anika Aditya Pari Vivaan "
         "Ira Sai Riya Krishna Navya Dhruv Sara Ayaan Meera Atharv Tara Arnav Zoya Laksh Nisha Yash Pooja Om Sneha "
         "Dev Asha Harsh Fatima Rahul Gurpreet").split()

# The demo story: fraction multiplication is the most common difficulty, and many of those students also struggle with division.
DEMO_MIX = [(["mul-cross"], 10), (["mul-keep-den", "div-no-flip"], 8), (["div-flip-first"], 4), (["pct-reverse-division"], 5),
            (["add-across"], 4), (["eq-no-sign-change"], 3), ([], 8)]


def _seed_demo(job: str, n: int) -> None:
    """Background thread: any failure is recorded on the job (the UI stops waiting and shows why)."""
    try:
        _seed_demo_work(job, n)
    except Exception as e:
        logging.getLogger("pramana").exception("demo class failed")
        cur = db.get_kv(f"guru:job:{job}") or {}
        db.set_kv(f"guru:job:{job}", {**cur, "status": "failed", "error": f"{type(e).__name__}: {str(e)[:200]}"})


def _seed_demo_work(job: str, n: int) -> None:
    rng = random.Random(2026)
    specs = [b for b, k in DEMO_MIX for _ in range(k)][:n]
    while len(specs) < n:
        specs.append([])
    old = db.get_kv("guru:demo_students", []) or []
    ids = []
    for i, bugs in enumerate(specs):
        sid = f"demo{i:02d}"
        if sid in old:
            for table in memory.STUDENT_TABLES:
                db.x(f"DELETE FROM {table} WHERE student_id=?", (sid,))
            db.x("DELETE FROM mastery WHERE student_id=?", (sid,))
            db.x("DELETE FROM events WHERE student_id=?", (sid,))
            db.x("DELETE FROM students WHERE id=?", (sid,))
        lang = rng.choice(["en", "en", "hinglish"])
        db.x("INSERT INTO students(id, name, level, language, created_at) VALUES(?,?,?,?,?)",
             (sid, f"{FIRST[i % len(FIRST)]} (demo)", "intermediate", lang, time.time()))
        ids.append(sid)
        db.set_kv("guru:demo_students", sorted(set(old) | set(ids)))
        concepts = sorted({M.BY_ID[b].concept for b in bugs}) or [rng.choice(["m-frac-mul", "m-pct", "m-frac-add"])]
        concepts += [c for c in ("m-frac-mul", "m-frac-div") if c not in concepts][:1]
        st = SM.SimStudent(sid, sid, bugs, style=rng.choice(["digits", "en", "hinglish"]), lang=lang, rng=random.Random(i),
                           learn_rate=0.6)
        for c in concepts:
            db.set_kv(S._key(sid), None)
            SM.converse(db, st, c, 9)
        db.set_kv(f"guru:job:{job}", {"status": "running", "done": i + 1, "total": n})
    db.set_kv(f"guru:job:{job}", {"status": "done", "done": n, "total": n})


@router.post("/teacher/demo-class")
def demo_class(n: int = 42):
    """Fill the studio with a class of SIMULATED students (clearly flagged as demo data)."""
    job = uuid.uuid4().hex[:8]
    db.set_kv(f"guru:job:{job}", {"status": "running", "done": 0, "total": n})
    threading.Thread(target=_seed_demo, args=(job, max(5, min(n, 60))), daemon=True).start()
    return {"job_id": job}


@router.get("/teacher/jobs/{job}")
def demo_job(job: str):
    return db.get_kv(f"guru:job:{job}") or {"status": "unknown"}


@router.delete("/teacher/demo-class")
def remove_demo():
    ids = db.get_kv("guru:demo_students", []) or []
    for sid in ids:
        for table, col in tuple((t, "student_id") for t in memory.STUDENT_TABLES) + (
                ("mastery", "student_id"), ("events", "student_id"), ("students", "id")):
            db.x(f"DELETE FROM {table} WHERE {col}=?", (sid,))
        db.set_kv(S._key(sid), None)
    db.set_kv("guru:demo_students", [])
    return {"removed": len(ids)}

