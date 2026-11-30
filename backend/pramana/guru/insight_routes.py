"""HTTP routes for the learning-insight features, mounted under /api/guru by `pramana.api`.

Student-owned:  /students/{id}/dna, /twin, /twin/why/{concept}, /radar, /radar/check, /transfer, /mistakes,
                /debate, /working, /experiments, /language, /lab (everything the Mind Lab page shows at once)
Teacher:        /teacher/simulate
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from ..db import get_db
from ..llm import LLMError, LLMUnavailable
from . import (curriculum, debate, dna, experiments, interventions, lingua, memory, mistakes, problems as P, radar, session as S,
               simulator, transfer, twin, working)
from ..uploads import LIMITS, read_limited

router = APIRouter(prefix="/api/guru", tags=["guru-insight"])
db = get_db()
memory.ensure(db)


def _g(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except KeyError as e:
        raise HTTPException(404, f"not found: {e}")


def _lang(student_id: str) -> str:
    st = db.one("SELECT language FROM students WHERE id=?", (student_id,))
    if not st:
        raise HTTPException(404, "student not found")
    return "en" if st["language"] == "en" else "hinglish"


# --------------------------------------------------------------------------- overview for the Mind Lab page

@router.get("/students/{student_id}/lab")
def lab(student_id: str):
    _lang(student_id)
    return {"dna": dna.compute(db, student_id), "twin": twin.build(db, student_id), "radar": radar.scan(db, student_id),
            "transfer": transfer.scores(db, student_id), "mistakes": mistakes.history(db, student_id),
            "interventions": interventions.history(db, student_id, 12), "debates": debate.skill_summary(db, student_id),
            "experiments": experiments.history(db, student_id), "claims": debate.claims(),
            "languages": lingua.LANGS, "experiment_types": {k: v["label"] for k, v in experiments.TYPES.items()},
            "session": {k: (db.get_kv(S._key(student_id)) or {}).get(k) for k in ("concept", "display_lang", "terms", "lang_trail")}}


@router.get("/students/{student_id}/dna")
def get_dna(student_id: str):
    return _g(dna.compute, db, student_id)


@router.get("/students/{student_id}/twin")
def get_twin(student_id: str):
    _lang(student_id)
    return twin.build(db, student_id)


@router.get("/students/{student_id}/twin/why/{concept}")
def get_why(student_id: str, concept: str):
    _lang(student_id)
    return _g(twin.why, db, student_id, concept)


# --------------------------------------------------------------------------- forgetting radar

class CheckIn(BaseModel):
    concept: str | None = None


class AnswerIn(BaseModel):
    text: str
    confidence: float | None = None          # 0..1, the student's own rating; None = read hedges from the answer


@router.get("/students/{student_id}/radar")
def get_radar(student_id: str):
    _lang(student_id)
    return radar.scan(db, student_id)


@router.post("/students/{student_id}/radar/check")
def radar_check(student_id: str, body: CheckIn):
    return _g(radar.start_check, db, student_id, body.concept, _lang(student_id))


@router.post("/students/{student_id}/radar/answer")
def radar_answer(student_id: str, body: AnswerIn):
    return _g(radar.answer_check, db, student_id, body.text, body.confidence)


# --------------------------------------------------------------------------- transfer

class TransferIn(BaseModel):
    concept: str
    n: int = 3


class TransferAnswerIn(AnswerIn):
    index: int


@router.get("/students/{student_id}/transfer")
def get_transfer(student_id: str):
    _lang(student_id)
    return transfer.scores(db, student_id)


@router.post("/students/{student_id}/transfer/start")
def transfer_start(student_id: str, body: TransferIn):
    return _g(transfer.start, db, student_id, body.concept, max(1, min(body.n, 5)), _lang(student_id))


@router.post("/students/{student_id}/transfer/answer")
def transfer_answer(student_id: str, body: TransferAnswerIn):
    return _g(transfer.answer, db, student_id, body.index, body.text, body.confidence)


# --------------------------------------------------------------------------- explain my mistake

@router.get("/students/{student_id}/mistakes")
def get_mistakes(student_id: str):
    return mistakes.history(db, student_id, _lang(student_id))


@router.post("/students/{student_id}/mistakes/{misconception_id}/retry")
def retry_mistake(student_id: str, misconception_id: str):
    return _g(S.retry_misconception, db, student_id, misconception_id)


# --------------------------------------------------------------------------- debate

class DebateStartIn(BaseModel):
    claim: str | None = None


class TextIn(BaseModel):
    text: str


@router.post("/students/{student_id}/debate/start")
def debate_start(student_id: str, body: DebateStartIn):
    return _g(debate.start, db, student_id, body.claim, _lang(student_id))


@router.post("/students/{student_id}/debate/turn")
def debate_turn(student_id: str, body: TextIn):
    if not body.text.strip():
        raise HTTPException(400, "empty turn")
    return _g(debate.turn, db, student_id, body.text)


# --------------------------------------------------------------------------- working (typed, drawn or photographed)

class WorkingIn(BaseModel):
    lines: list[str]
    narration: str = ""
    final: str | None = None
    use_lesson_problem: bool = True
    record: bool = True


def _lesson_problem(student_id: str) -> P.Problem | None:
    st = db.get_kv(S._key(student_id)) or {}
    return P.Problem.from_dict(st["problem"]) if st.get("problem") else None


def _store_working(student_id: str, res: dict, pr: P.Problem | None) -> dict:
    db.set_kv(f"guru:working:{student_id}", res)
    res["problem"] = {"text": pr.text, "concept": pr.concept} if pr else None
    return res


@router.post("/students/{student_id}/working")
def check_working(student_id: str, body: WorkingIn):
    lang = _lang(student_id)
    pr = _lesson_problem(student_id) if body.use_lesson_problem else None
    res = working.check(body.lines, pr, body.narration, body.final)
    if pr and body.record and res["final"] is not None:
        res["recorded"] = working.record(db, student_id, pr, res, lang)
    return _store_working(student_id, res, pr)


@router.post("/students/{student_id}/working/image")
async def check_working_image(student_id: str, file: UploadFile = File(...), narration: str = Form(""),
                              use_lesson_problem: bool = Form(True)):
    lang = _lang(student_id)
    data = await read_limited(file, LIMITS["image"])
    if len(data) > 8_000_000:
        raise HTTPException(413, "image too large (8 MB max)")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ("work" + (Path(file.filename or "x.png").suffix or ".png"))
        path.write_bytes(data)
        try:
            tr = working.transcribe(path)
        except LLMUnavailable:
            raise HTTPException(503, "Reading handwriting needs a vision model key (ANTHROPIC_API_KEY or GEMINI_API_KEY). "
                                     "You can type your steps instead.")
        except LLMError as e:
            raise HTTPException(502, str(e))
        except Exception as e:
            raise HTTPException(400, f"could not read that image: {e}")
    pr = _lesson_problem(student_id) if use_lesson_problem else None
    res = working.check(tr["lines"], pr, narration, tr.get("final_answer"))
    res["transcription"] = tr
    if pr and res["final"] is not None:
        res["recorded"] = working.record(db, student_id, pr, res, lang)
    return _store_working(student_id, res, pr)


@router.get("/students/{student_id}/working/step/{index}")
def working_step(student_id: str, index: int):
    res = db.get_kv(f"guru:working:{student_id}")
    if not res:
        raise HTTPException(404, "no working checked yet")
    return {"index": index, "say": _g(working.explain_step, res, index, _lang(student_id)), "step": res["steps"][index]}


# --------------------------------------------------------------------------- experiments

class ExperimentIn(BaseModel):
    type: str | None = None
    concept: str | None = None


class InteractionIn(BaseModel):
    moves: list[dict] = []
    final: dict = {}


@router.post("/students/{student_id}/experiments")
def experiment_create(student_id: str, body: ExperimentIn):
    return _g(experiments.create, db, student_id, body.type, body.concept, _lang(student_id))


@router.post("/students/{student_id}/experiments/{exp_id}/result")
def experiment_result(student_id: str, exp_id: str, body: InteractionIn):
    return _g(experiments.submit, db, student_id, exp_id, body.model_dump())


# --------------------------------------------------------------------------- language

class LanguageIn(BaseModel):
    display: str
    terms: str | None = None                 # "en" keeps maths terms in English; "native" uses the language's own terms


@router.post("/students/{student_id}/language")
def set_language(student_id: str, body: LanguageIn):
    if body.display not in lingua.LANGS:
        raise HTTPException(400, f"language must be one of {', '.join(lingua.LANGS)}")
    return _g(S.set_language, db, student_id, body.display, body.terms)


@router.get("/glossary")
def glossary(lang: str = "hi", concept: str | None = None):
    text = curriculum.BY_ID[concept]["name"] + " " + curriculum.BY_ID[concept]["summary"] if concept in curriculum.BY_ID else ""
    terms = lingua.terms_in(text) if text else list(lingua.GLOSSARY)
    return [{"en": t, "native": lingua.GLOSSARY[t].get(lang, t), "hinglish": lingua.GLOSSARY[t]["hinglish"]} for t in terms]


# --------------------------------------------------------------------------- teacher: intervention simulator

class SimulateIn(BaseModel):
    concept: str
    minutes: int = 20
    scope: str = "class"
    student_ids: list[str] | None = None


@router.post("/teacher/simulate")
def teacher_simulate(body: SimulateIn):
    return _g(simulator.simulate, db, body.concept, max(5, min(body.minutes, 120)), body.scope, body.student_ids)


@router.get("/teacher/students/{student_id}/insight")
def teacher_student_insight(student_id: str):
    """What a teacher may see: Learning DNA and the cognitive twin (the mistake history stays private to the student)."""
    return {"dna": _g(dna.compute, db, student_id), "twin": twin.build(db, student_id), "transfer": transfer.scores(db, student_id)}
