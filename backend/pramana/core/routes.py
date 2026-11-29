"""HTTP API of the Intelligence Core, mounted under /api/core by `pramana.api`.

Student:  /students/{id}/state · /ledger · /journey · /engagement · /path/{target} · /remedial · /catch-up · /weekly ·
          /recovery-check · /revision · /mixed · /teachback
Teacher:  /classes/{id}/copilot · /lesson-plan · /parent-drafts · /revision-drafts · /pairs · /outcomes · /questions ·
          /calibration · /materials · /compile
Parent:   /parent/{pid}/weekly/{sid}
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import get_db
from . import (copilot, ledger, lesson_plan, materials, motivation, outcomes, parent, paths, peer, questions, recovery, revision, state, store,
               teachback)

router = APIRouter(prefix="/api/core", tags=["intelligence-core"])
db = get_db()
store.ensure(db)


def _g(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except KeyError as e:
        raise HTTPException(404, f"not found: {e}")
    except ValueError as e:
        raise HTTPException(400, str(e))


def _lang(student_id: str) -> str:
    s = db.one("SELECT language FROM students WHERE id=?", (student_id,))
    if not s:
        raise HTTPException(404, "student not found")
    return "en" if s["language"] == "en" else "hinglish"


# --------------------------------------------------------------------------- student intelligence

@router.get("/students/{sid}/state")
def get_state(sid: str):
    return _g(state.build, db, sid)


@router.get("/students/{sid}/ledger")
def get_ledger(sid: str, concept: str | None = None):
    _lang(sid)
    return {"standing": ledger.standing(db, sid), "entries": ledger.entries(db, sid, concept, 120)}


@router.get("/students/{sid}/journey")
def get_journey(sid: str, seen: bool = False):
    _lang(sid)
    j = motivation.journey(db, sid)
    if seen:
        motivation.mark_seen(db, sid)
    return j


@router.get("/students/{sid}/engagement")
def get_engagement(sid: str):
    _lang(sid)
    return motivation.engagement(db, sid)


@router.get("/students/{sid}/path/{target}")
def get_path(sid: str, target: str):
    _lang(sid)
    return _g(paths.personal, db, sid, target)


@router.get("/students/{sid}/remedial")
def get_remedial(sid: str, target: str | None = None):
    _lang(sid)
    return _g(recovery.remedial_path, db, sid, target)


@router.get("/students/{sid}/catch-up")
def get_catch_up(sid: str):
    _lang(sid)
    return recovery.catch_up(db, sid)


@router.get("/students/{sid}/weekly")
def get_weekly(sid: str):
    _lang(sid)
    return recovery.weekly(db, sid)


class IdxText(BaseModel):
    index: int
    text: str


@router.post("/students/{sid}/recovery-check")
def start_recovery(sid: str):
    return recovery.recovery_check(db, sid, lang=_lang(sid))


@router.post("/students/{sid}/recovery-check/answer")
def answer_recovery(sid: str, body: IdxText):
    return _g(recovery.answer_recovery, db, sid, body.index, body.text)


@router.get("/students/{sid}/revision")
def get_revision(sid: str):
    _lang(sid)
    return revision.plan(db, sid)


@router.post("/students/{sid}/mixed")
def start_mixed(sid: str):
    return revision.mixed(db, sid, lang=_lang(sid))


@router.post("/students/{sid}/mixed/answer")
def answer_mixed(sid: str, body: IdxText):
    return _g(revision.answer, db, sid, body.index, body.text)


class TeachBackIn(BaseModel):
    concept: str
    text: str
    listener_id: str | None = None


@router.post("/students/{sid}/teachback")
def do_teachback(sid: str, body: TeachBackIn):
    lang = _lang(sid)
    if body.listener_id:
        return _g(peer.teach_your_friend, db, sid, body.listener_id, body.concept, body.text, lang)
    return _g(teachback.evaluate, db, sid, body.concept, body.text, None, lang)


@router.get("/students/{sid}/teachback")
def teachback_history(sid: str):
    return teachback.history(db, sid)


# --------------------------------------------------------------------------- teacher

@router.get("/classes/{class_id}/copilot")
def get_copilot(class_id: str):
    return {"recommendations": copilot.recommendations(db, class_id), "participation": copilot.participation(db, class_id),
            "effectiveness": copilot.effectiveness(db, class_id), "weekly": copilot.weekly_report(db, class_id),
            "outcomes": outcomes.compute(db, class_id)}


class PlanIn(BaseModel):
    concept: str
    minutes: int = 40
    class_id: str | None = None
    resources: list[str] = []
    lang: str = "en"


@router.post("/lesson-plan")
def make_plan(body: PlanIn):
    return _g(lesson_plan.plan, db, body.concept, max(15, min(body.minutes, 120)), body.class_id, body.resources or None, body.lang)


@router.get("/classes/{class_id}/parent-drafts")
def get_parent_drafts(class_id: str, lang: str = "en"):
    return copilot.parent_drafts(db, class_id, lang)


class DraftsIn(BaseModel):
    drafts: list[dict]
    teacher_id: str | None = None


@router.post("/parent-drafts/send")
def send_parent_drafts(body: DraftsIn):
    """Sends only the drafts the teacher has reviewed and kept."""
    return copilot.send_drafts(db, body.drafts, body.teacher_id)


@router.post("/classes/{class_id}/revision-drafts")
def make_revision_drafts(class_id: str, teacher_id: str | None = None):
    return _g(copilot.revision_drafts, db, class_id, teacher_id)


@router.get("/classes/{class_id}/pairs/{concept}")
def get_pairs(class_id: str, concept: str):
    return _g(peer.pairs, db, class_id, concept)


@router.get("/outcomes")
def get_outcomes(class_id: str | None = None, cohort: str | None = None):
    return outcomes.compute(db, class_id, cohort)


class CohortIn(BaseModel):
    student_ids: list[str]
    cohort: str


@router.post("/cohorts")
def set_cohort(body: CohortIn):
    return {"tagged": outcomes.tag_cohort(db, body.student_ids, body.cohort)}


@router.get("/cohorts/compare")
def compare_cohorts(a: str = "pilot", b: str = "comparison"):
    return outcomes.compare(db, a, b)


@router.get("/questions/{concept}")
def get_questions(concept: str, lang: str = "en"):
    return _g(questions.ladder, concept, lang)


class GradeIn(BaseModel):
    item: dict
    response: str


@router.post("/questions/grade")
def grade_question(body: GradeIn):
    return questions.grade(body.item, body.response)


@router.get("/calibration")
def get_calibration(concept: str | None = None):
    return questions.calibration(db, concept)


@router.get("/materials/{concept}")
def get_materials(concept: str, lang: str = "en"):
    return _g(materials.pack, db, concept, lang)


@router.get("/explain/{concept}")
def explain_at_level(concept: str, grade: int = 7, lang: str = "en", context: str = "kitchen"):
    return _g(materials.at_level, concept, grade, lang, context)


@router.get("/compile/{concept}")
def compile_concept(concept: str, lang: str = "en"):
    return _g(paths.compile, concept, lang)


@router.get("/compile-source/{source_id}")
def compile_source(source_id: str):
    return paths.compile_source(db, source_id)


@router.post("/compile-source/{source_id}/approve")
def approve_source(source_id: str, teacher_id: str | None = None):
    return paths.approve_source(db, source_id, teacher_id)


# --------------------------------------------------------------------------- parent

@router.get("/parent/{pid}/weekly/{sid}")
def parent_weekly(pid: str, sid: str):
    from ..agent import users

    if not users.is_child(db, pid, sid):
        raise HTTPException(403, "you can only see your own child's learning")
    p = users.get(db, "parent", pid) or {}
    return parent.weekly(db, sid, "en" if p.get("language") == "en" else "hinglish")


# --------------------------------------------------------------------------- how Guru talks with this student

class StyleIn(BaseModel):
    mode: str | None = None          # "casual" | "formal" | None (automatic: follow how they talk)


@router.get("/students/{student_id}/style")
def talking_style(student_id: str):
    from ..guru import style as STY

    return STY.summary(STY.get(db, student_id))


@router.post("/students/{student_id}/style")
def set_talking_style(student_id: str, body: StyleIn):
    from ..guru import style as STY

    return STY.summary(STY.set_override(db, student_id, body.mode))
