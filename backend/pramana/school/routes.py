"""HTTP routes for the school layer, mounted under /api/school by `pramana.api`."""
from __future__ import annotations

import json
import re
import threading
import time
import uuid

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from .. import config
from ..db import get_db
from . import assign, insight, store
from ..uploads import CONTENT, LIMITS, VIDEO, read_limited, safe_suffix
from .. import auth
from ..keys import missing as _missing

router = APIRouter(prefix="/api/school", tags=["school"])
db = get_db()
store.ensure(db)


def _g(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except KeyError as e:
        raise HTTPException(404, f"not found: {e}")
    except ValueError as e:
        raise HTTPException(400, str(e))


# --------------------------------------------------------------------------- classes, rosters, teachers, parents

class ClassIn(BaseModel):
    grade: str
    subject: str
    section: str = ""
    session: str = ""
    teacher_id: str | None = None


class RosterIn(BaseModel):
    text: str
    teacher_id: str | None = None
    enrol_now: bool = True


class EnrolIn(BaseModel):
    student_ids: list[str]


class TeacherAssignIn(BaseModel):
    teacher_name: str
    subject: str


class ParentLinkIn(BaseModel):
    student_id: str
    parent_name: str
    relation: str = "parent"


@router.get("/classes")
def classes(teacher_id: str | None = None):
    return store.list_classes(db, teacher_id)


@router.post("/classes")
def create_class(body: ClassIn):
    return store.create_class(db, body.grade, body.subject, body.section, body.session, body.teacher_id)


@router.get("/classes/{class_id}")
def class_detail(class_id: str):
    c = _g(store.get_class, db, class_id)
    c["attendance_today"] = store.attendance_day(db, class_id)
    c["assignments"] = assign.for_class(db, class_id)
    c["content"] = store.content_for_class(db, class_id)
    c["exams"] = store.upcoming_exams(db, class_id=class_id)
    c["analytics"] = assign.class_analytics(db, class_id)
    c["trend"] = insight.class_trend(db, class_id)
    c["roster_insight"] = [{**s, "summary": insight.summary(db, s["id"])["text"], "risk": insight.risk(db, s["id"])["level"],
                            "attendance": store.attendance_summary(db, s["id"], 30)["rate"]} for s in c["students"]]
    return c


@router.post("/classes/{class_id}/roster")
def roster(class_id: str, body: RosterIn):
    """Bulk onboarding from a pasted list or CSV: creates students (reusing names), enrols them, links parents."""
    rows = store.parse_roster(body.text)
    if not rows:
        raise HTTPException(400, "no names found; put one student per line, e.g. '12, Aarav Sharma, Suresh Sharma'")
    if body.enrol_now:
        return _g(store.onboard, db, class_id, rows)
    if body.teacher_id:                       # keep as a draft for the voice command "enrol them"
        db.set_kv(f"school:roster:{body.teacher_id}", rows)
        db.set_kv(f"school:current_class:{body.teacher_id}", class_id)
    return {"draft": rows}


@router.post("/classes/{class_id}/enrol")
def enrol(class_id: str, body: EnrolIn):
    return {"students": _g(store.enroll, db, class_id, body.student_ids)}


@router.post("/classes/{class_id}/teachers")
def add_teacher(class_id: str, body: TeacherAssignIn):
    t = store.teacher_by_name(db, body.teacher_name)
    _g(store.assign_teacher, db, class_id, t["id"], body.subject)
    return store.get_class(db, class_id)


@router.post("/parents/link")
def link_parent(body: ParentLinkIn):
    if not db.one("SELECT 1 FROM students WHERE id=?", (body.student_id,)):
        raise HTTPException(404, "student not found")
    return store.link_parent(db, body.student_id, body.parent_name, body.relation)


# --------------------------------------------------------------------------- attendance

class AttendanceIn(BaseModel):
    statuses: dict[str, str]
    day: str | None = None
    teacher_id: str | None = None


@router.get("/classes/{class_id}/attendance")
def attendance(class_id: str, day: str | None = None):
    return store.attendance_day(db, class_id, day)


@router.post("/classes/{class_id}/attendance")
def mark_attendance(class_id: str, body: AttendanceIn):
    return store.mark_attendance(db, class_id, body.statuses, body.day, body.teacher_id)


# --------------------------------------------------------------------------- content

CONTENT_KINDS = ("notes", "textbook", "slides", "video", "audio", "homework", "worksheet", "question_bank")


def _start_ingest(spec: dict, content_id: int) -> str:
    from ..ingest import pipeline

    job_id = uuid.uuid4().hex[:10]
    db.x("INSERT INTO jobs(id, kind, status, progress, message, created_at) VALUES(?,?,?,?,?,?)",
         (job_id, "school-content", "running", 0, "queued", time.time()))

    def work():
        lines: list[str] = []

        def log(m: str):
            lines.append(m)
            db.x("UPDATE jobs SET message=?, log=? WHERE id=?", (m, json.dumps(lines[-200:]), job_id))
        try:
            pipeline.ingest_source(db, spec, log)
            try:
                pipeline.enrich_all(db, log)          # concept extraction needs a model key; citable units do not
            except Exception as e:
                log(f"enrichment skipped: {e}")
            concepts = [r["concept_id"] for r in db.q(
                "SELECT uc.concept_id, SUM(uc.score) AS s FROM unit_concepts uc JOIN units u ON u.id=uc.unit_id WHERE u.source_id=? "
                "GROUP BY uc.concept_id ORDER BY s DESC LIMIT 10", (spec["id"],))]
            old = store.get_content(db, content_id)["concept_ids"]
            db.x("UPDATE school_content SET status='ready', concept_ids=? WHERE id=?", (json.dumps(sorted(set(old) | set(concepts))), content_id))
            db.x("UPDATE jobs SET status='done', progress=1 WHERE id=?", (job_id,))
            from ..api import refresh_index
            refresh_index()                            # the textbook tutor sees the new material without a restart
        except Exception as e:
            log(f"FAILED: {type(e).__name__}: {e}")
            db.x("UPDATE school_content SET status='failed' WHERE id=?", (content_id,))
            db.x("UPDATE jobs SET status='failed' WHERE id=?", (job_id,))
    threading.Thread(target=work, daemon=True).start()
    return job_id


@router.post("/classes/{class_id}/content")
async def upload_content(class_id: str, kind: str = Form(...), title: str = Form(""), chapter: str = Form(""),
                         concept_ids: str = Form(""), url: str = Form(""), body: str = Form(""), teacher_id: str = Form(""),
                         file: UploadFile | None = File(None)):
    """Notes, textbooks, slides, lecture videos (file or YouTube), audio lessons, homework and worksheets.
    PDFs and videos are processed into citable units and concepts so the tutor teaches from them."""
    _g(store.get_class, db, class_id)
    if kind not in CONTENT_KINDS:
        raise HTTPException(400, f"kind must be one of {', '.join(CONTENT_KINDS)}")
    cids = [c for c in concept_ids.split(",") if c.strip()]
    title = title or (file.filename if file else url) or kind
    sid, path = None, None
    if file is not None:
        suffix = safe_suffix(file.filename, CONTENT)      # allow-list: never .html/.svg/.js, never a path separator
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or kind
        dest = config.RAW / f"school-{slug}-{uuid.uuid4().hex[:4]}.{suffix}"
        dest.write_bytes(await read_limited(file, LIMITS["video" if suffix in VIDEO else "document"]))
        path = str(dest)
        if suffix == "pdf" and kind in ("notes", "textbook", "slides", "homework", "worksheet", "question_bank"):
            sid = f"school-{slug}-{uuid.uuid4().hex[:4]}"
            spec = {"id": sid, "kind": "slides" if kind == "slides" else "textbook", "title": title, "path": path}
        elif kind == "video" and suffix in ("mp4", "mkv", "webm", "mov"):
            sid = f"school-{slug}-{uuid.uuid4().hex[:4]}"
            spec = {"id": sid, "kind": "video", "title": title, "path": path}
    elif kind == "video" and url:
        from ..ingest.parse import youtube_id

        vid = youtube_id(url)
        if not vid:
            raise HTTPException(400, "could not read a YouTube video id from that URL")
        sid = f"school-yt-{vid}"
        spec = {"id": sid, "kind": "video", "title": title, "youtube": vid}
    item = store.add_content(db, class_id, kind, title, chapter=chapter, source_id=sid, file_path=path, url=url or None,
                             concept_ids=cids, body=body, status="processing" if sid else "ready", teacher_id=teacher_id or None)
    if sid:
        item["job_id"] = _start_ingest(spec, item["id"])
        if any(c.startswith("m-") for c in cids):
            from ..guru import grounding as GG
            GG.attach_source(db, sid, [c for c in cids if c.startswith("m-")])     # Guru quotes this chapter when teaching
    return item


@router.get("/content/{content_id}")
def content(content_id: int, student_id: str | None = None):
    c = _g(store.get_content, db, content_id)
    if student_id:
        store.log_activity(db, student_id, "content_open", str(content_id))
    if c["source_id"]:
        from ..service import unit_view

        c["unit_list"] = [unit_view(db, r["id"], False) for r in db.q(
            "SELECT id FROM units WHERE source_id=? AND kind!='figure' ORDER BY order_idx LIMIT 400", (c["source_id"],))]
    if c["file_path"]:
        from pathlib import Path

        f = Path(c["file_path"])
        c["file_url"] = f"/files/raw/{f.name}" if f.parent.resolve() == config.RAW.resolve() else None
    return c


class ExplainIn(BaseModel):
    student_id: str
    text: str
    question: str = "Explain this simply."


@router.post("/content/{content_id}/explain")
def explain_passage(content_id: int, body: ExplainIn, request: Request):
    """'Explain the third paragraph': a grounded explanation of one passage of the teacher's material."""
    auth.require_student(request, getattr(body, "student_id", None))
    from .. import llm

    c = _g(store.get_content, db, content_id)
    store.log_activity(db, body.student_id, "content_explain", str(content_id))
    st = db.one("SELECT language FROM students WHERE id=?", (body.student_id,)) or {}
    lang = "Hinglish (Hindi in Roman script)" if st.get("language") in ("hi", "hinglish") else "simple English"
    if not llm.available("generator"):
        return {"say": body.text, "grounded": True, "no_key": True,
                "note": _missing("Explaining this material", "GEMINI_API_KEY (or ANTHROPIC_API_KEY)") + " The passage is read aloud instead."}
    out = llm.ask("generator", "You are a patient school teacher. Explain ONLY using the passage given, which comes from the teacher's "
                  "own material. If the passage does not contain the answer, say so. Keep it short and spoken-friendly.",
                  json.dumps({"material": c["title"], "passage": body.text[:4000], "student_request": body.question,
                              "reply_language": lang}, ensure_ascii=False), llm.obj(say=llm.STR), max_tokens=700)
    return {"say": out["say"], "grounded": True}


# --------------------------------------------------------------------------- assignments

class AssignmentIn(BaseModel):
    title: str
    kind: str = "homework"
    concept_ids: list[str] = []
    n: int = 10
    due: float | None = None
    instructions: str = ""
    content_id: int | None = None
    difficulty: int = 2
    subjective: list[dict] = []
    teacher_id: str | None = None


class EditIn(BaseModel):
    remove: list[int] = []
    add_subjective: list[dict] = []
    title: str | None = None
    due: float | None = None
    instructions: str | None = None
    edits: dict = {}


class AnswerIn(BaseModel):
    student_id: str
    idx: int
    response: str


class SubmitIn(BaseModel):
    student_id: str
    answers: dict = {}


class ReviewIn(BaseModel):
    scores: dict
    feedback: str = ""


@router.post("/classes/{class_id}/assignments")
def create_assignment(class_id: str, body: AssignmentIn):
    return _g(assign.create, db, class_id, body.title, kind=body.kind, concept_ids=body.concept_ids, n=max(1, min(body.n, 30)),
              due=body.due, instructions=body.instructions, content_id=body.content_id, difficulty=max(1, min(body.difficulty, 3)),
              subjective=body.subjective, teacher_id=body.teacher_id)


@router.get("/assignments/{aid}")
def get_assignment(aid: int):
    a = _g(assign.get, db, aid)
    a["submissions"] = assign.submissions(db, aid)
    return a


@router.patch("/assignments/{aid}")
def edit_assignment(aid: int, body: EditIn):
    return _g(assign.edit, db, aid, remove=body.remove, add_subjective=body.add_subjective, title=body.title, due=body.due,
              instructions=body.instructions, edits=body.edits)


@router.post("/assignments/{aid}/publish")
def publish(aid: int):
    return _g(assign.publish, db, aid)


@router.get("/assignments/{aid}/student/{student_id}")
def student_view(aid: int, student_id: str):
    return _g(assign.submission, db, aid, student_id)


@router.post("/assignments/{aid}/answer")
def answer(aid: int, body: AnswerIn, request: Request):
    auth.require_student(request, body.student_id)
    return _g(assign.save_answer, db, aid, body.student_id, body.idx, body.response)


@router.post("/assignments/{aid}/submit")
def submit(aid: int, body: SubmitIn, request: Request):
    auth.require_student(request, body.student_id)
    return _g(assign.submit, db, aid, body.student_id, body.answers)


@router.post("/assignments/{aid}/review/{student_id}")
def review(aid: int, student_id: str, body: ReviewIn):
    return _g(assign.review, db, aid, student_id, body.scores, body.feedback)


@router.get("/assignments/{aid}/explain/{student_id}/{idx}")
def explain_item(aid: int, student_id: str, idx: int, option: int | None = None):
    st = db.one("SELECT language FROM students WHERE id=?", (student_id,)) or {}
    return {"say": _g(assign.explain, db, aid, student_id, idx, option, "en" if st.get("language") == "en" else "hinglish")}


@router.get("/assignments/{aid}/harder/{idx}")
def harder(aid: int, idx: int):
    return _g(assign.harder, db, aid, idx)


# --------------------------------------------------------------------------- exams, notes

class ExamIn(BaseModel):
    title: str
    day: str
    concept_ids: list[str] = []


class NoteIn(BaseModel):
    text: str
    teacher_id: str | None = None
    kind: str = "feedback"
    share_with_parent: bool = True


@router.post("/classes/{class_id}/exams")
def add_exam(class_id: str, body: ExamIn):
    _g(store.get_class, db, class_id)
    return store.add_exam(db, class_id, body.title, body.day, body.concept_ids)


@router.post("/students/{student_id}/notes")
def add_note(student_id: str, body: NoteIn):
    return store.add_note(db, student_id, body.text, body.teacher_id, body.kind, body.share_with_parent)


# --------------------------------------------------------------------------- intelligence

class InterventionIn(BaseModel):
    student_id: str
    action: str                   # review | dismiss | notify
    teacher_id: str | None = None
    note: str = ""


@router.get("/interventions")
def interventions(class_id: str | None = None, include_reviewed: bool = False):
    return insight.interventions(db, class_id, include_reviewed)


@router.post("/interventions/{key}")
def review_intervention(key: str, body: InterventionIn):
    return _g(insight.review_intervention, db, key, body.student_id, body.action, body.teacher_id, body.note)


@router.get("/students/{student_id}/today")
def today(student_id: str):
    st = db.one("SELECT language FROM students WHERE id=?", (student_id,))
    if not st:
        raise HTTPException(404, "student not found")
    lang = "en" if st["language"] == "en" else "hinglish"
    return {**insight.today_plan(db, student_id, lang), "homework": assign.for_student(db, student_id),
            "content": store.content_for_student(db, student_id), "exams": store.upcoming_exams(db, student_id),
            "classes": store.classes_of_student(db, student_id), "notes": store.notes_for(db, student_id)}


@router.get("/students/{student_id}/profile")
def profile(student_id: str):
    """For the teacher: the explanation of how the student is learning, with the evidence."""
    return {**_g(insight.summary, db, student_id), "risk": insight.risk(db, student_id), "study_time": insight.study_time(db, student_id),
            "attendance": store.attendance_summary(db, student_id), "homework": assign.for_student(db, student_id)}


@router.get("/students/{student_id}/parent-view")
def parent_view(student_id: str, parent_id: str):
    """What a parent sees about school. Only for a parent linked to this student."""
    from ..agent import users

    if not users.is_child(db, parent_id, student_id):
        raise HTTPException(403, "you can only see your own child's records")
    return insight.student_school_snapshot(db, student_id)
