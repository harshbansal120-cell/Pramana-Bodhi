"""HTTP routes for the Parent Learning & Engagement Portal (mounted by `pramana.api`).

Every child route checks that the parent is linked to that child; a parent never sees another family's records.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..agent import messages as MSG, users
from ..db import get_db
from . import family as F

router = APIRouter(prefix="/api/family", tags=["parent-portal"])
db = get_db()
F.ensure(db)


def _lang(parent_id: str, lang: str | None) -> str:
    if lang:
        return lang
    p = users.get(db, "parent", parent_id) or {}
    return p.get("language") or "en"


def _own(parent_id: str, student_id: str) -> None:
    if not users.get(db, "parent", parent_id):
        raise HTTPException(404, "parent not found")
    if not users.is_child(db, parent_id, student_id):
        raise HTTPException(403, "you can only see your own child's records")


def _speakable(lang: str) -> str:
    """Portal text comes in English or Hinglish; other languages are translated on top (briefing)."""
    return "en" if lang == "en" else "hinglish"


@router.get("/{parent_id}/status")
def status(parent_id: str):
    if not users.get(db, "parent", parent_id):
        raise HTTPException(404, "parent not found")
    return F.link_status(db, parent_id)


class LinkIn(BaseModel):
    child_name: str = ""
    code: str | None = None
    relation: str = "parent"


@router.post("/{parent_id}/link")
def link(parent_id: str, body: LinkIn):
    if not users.get(db, "parent", parent_id):
        raise HTTPException(404, "parent not found")
    return F.request_link(db, parent_id, body.child_name, body.code, body.relation)


VIEWS = {"overview": F.overview, "journey": F.journey, "attendance": F.attendance, "homework": F.homework,
         "home-learning": F.home_learning, "achievements": F.achievements, "compare-tests": F.compare_tests}


@router.get("/{parent_id}/child/{student_id}/{view}")
def child_view(parent_id: str, student_id: str, view: str, lang: str | None = None):
    _own(parent_id, student_id)
    if view == "briefing":                       # in the parent's own language (translated where needed)
        return F.briefing(db, student_id, _lang(parent_id, lang))
    if view == "briefings":
        return F.past_briefings(db, student_id)
    if view == "communication":
        return F.communication(db, parent_id, student_id, _speakable(_lang(parent_id, lang)))
    if view == "why":
        return {"say": F.why_struggling(db, student_id, _speakable(_lang(parent_id, lang)))}
    if view == "absence":
        return {"say": F.absence_info(db, student_id, _speakable(_lang(parent_id, lang)))}
    fn = VIEWS.get(view)
    if not fn:
        raise HTTPException(404, "unknown view")
    if fn is F.overview:
        return F.overview(db, student_id, _speakable(_lang(parent_id, lang)), parent_id=parent_id)
    return fn(db, student_id, _speakable(_lang(parent_id, lang)))


class MessageIn(BaseModel):
    text: str
    kind: str | None = None          # e.g. "meeting", "absence", "concern"


@router.post("/{parent_id}/child/{student_id}/message")
def message(parent_id: str, student_id: str, body: MessageIn):
    """Typed messages from the Communication screen (the person pressing Send is the confirmation)."""
    _own(parent_id, student_id)
    if not body.text.strip():
        raise HTTPException(400, "message is empty")
    return MSG.send(db, student_id=student_id, parent_id=parent_id, direction="to_teacher", text=body.text.strip(),
                    kind=body.kind, lang=_lang(parent_id, None))


class PhoneIn(BaseModel):
    phone: str


@router.post("/{parent_id}/phone")
def set_phone(parent_id: str, body: PhoneIn):
    """Register the parent's phone so Basic Phone Mode recognises them when they call."""
    if not users.get(db, "parent", parent_id):
        raise HTTPException(404, "parent not found")
    F.set_phone(db, parent_id, body.phone)
    return {"ok": True}


# ---- teacher side: approving link requests

@router.get("/link-requests")
def link_requests():
    return F.pending_requests(db)


class DecideIn(BaseModel):
    approve: bool
    student_id: str | None = None
    teacher_id: str | None = None


@router.post("/link-requests/{request_id}")
def decide(request_id: int, body: DecideIn):
    try:
        return F.decide_request(db, request_id, body.approve, body.teacher_id, body.student_id)
    except KeyError:
        raise HTTPException(404, "request not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
