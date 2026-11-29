"""Homework, quizzes and worksheets: build, review, publish, submit, grade, explain, analyse.

Item types
    numeric      a Guru maths item (Class 7-9): parameters + an answer key computed by code; a wrong answer is matched
                 against the misconception library, so grading also feeds the diagnosis engine
    bank         a verified question from the course question bank (mcq, numeric or short answer)
    subjective   a written answer with the teacher's model answer; a model may suggest a score, the teacher decides

Flow: draft (teacher reviews: remove, edit, add) -> published (students see it) -> submissions -> grading. Objective items
are graded at once; subjective ones wait in 'needs_review' until the teacher confirms a score.
"""
from __future__ import annotations

import json
import random
import time
from fractions import Fraction as F

from .. import llm
from ..db import DB
from ..guru import attempts, curriculum, memory, misconceptions as M, problems as P
from ..guru.diagnosis import classify
from ..guru.spoken import fmt
from ..service import load_graph, load_model, save_updates, today
from . import store

KINDS = ("homework", "quiz", "worksheet")


def _concept_name(db: DB, cid: str) -> str:
    if cid in curriculum.BY_ID:
        return curriculum.BY_ID[cid]["name"]
    r = db.one("SELECT name FROM concepts WHERE id=?", (cid,))
    return r["name"] if r else cid


def _bank_item(db: DB, qid: int) -> dict:
    row = db.one("SELECT * FROM questions WHERE id=?", (qid,))
    p = json.loads(row["payload"])
    return {"type": "bank", "qtype": row["qtype"], "question_id": qid, "concept": row["concept_id"], "text": row["stem"],
            "options": [o["text"] for o in p.get("options", [])] if row["qtype"] == "mcq" else [], "difficulty": row["difficulty"]}


def build_items(db: DB, concept_ids: list[str], n: int, difficulty: int = 2, seed: int | None = None, lang: str = "en",
                source_id: str | None = None) -> list[dict]:
    """n items spread over the concepts: computed maths items first, then verified bank questions, then generation."""
    rng = random.Random(seed)
    concept_ids = list(dict.fromkeys(concept_ids))
    if source_id and not concept_ids:
        concept_ids = [r["concept_id"] for r in db.q(
            "SELECT uc.concept_id, SUM(uc.score) AS s FROM unit_concepts uc JOIN units u ON u.id=uc.unit_id WHERE u.source_id=? "
            "GROUP BY uc.concept_id ORDER BY s DESC LIMIT 8", (source_id,))]
    if not concept_ids:
        return []
    items, avoid, used_q = [], [], set()
    for i in range(n * 3):
        if len(items) >= n:
            break
        cid = concept_ids[i % len(concept_ids)]
        if cid in curriculum.BY_ID:
            pr = P.make(cid, difficulty + (1 if i >= n * 0.7 else 0), "neutral", lang, rng, avoid=avoid)
            avoid.append(pr.params)
            items.append({"type": "numeric", "concept": cid, "text": pr.text, "problem": pr.to_dict(), "answer": fmt(pr.key),
                          "solution": P.solution(pr, lang), "difficulty": pr.difficulty,
                          "catches": [M.BY_ID[k].name for k in pr.bugs if k in M.BY_ID]})
            continue
        q = db.one("SELECT id FROM questions WHERE concept_id=? AND status='verified' AND id NOT IN (%s) ORDER BY ABS(difficulty-?) LIMIT 1"
                   % (",".join(str(x) for x in used_q) or "0"), (cid, difficulty))
        if not q and llm.available("generator"):
            from ..assess import generate as G

            _, rows = load_graph(db)
            if cid in rows:
                try:
                    qid = G.make_question(db, rows[cid], rng.choice(["mcq", "numeric", "short"]), difficulty)
                    q = {"id": qid} if qid else None
                except Exception:
                    q = None
        if q:
            used_q.add(q["id"])
            items.append(_bank_item(db, q["id"]))
    return items


def create(db: DB, class_id: str, title: str, *, kind: str = "homework", concept_ids: list[str] | None = None, n: int = 10,
           due: float | None = None, instructions: str = "", content_id: int | None = None, difficulty: int = 2,
           subjective: list[dict] | None = None, teacher_id: str | None = None, seed: int | None = None) -> dict:
    store.ensure(db)
    store.get_class(db, class_id)
    source_id = store.get_content(db, content_id)["source_id"] if content_id else None
    cids = concept_ids or (store.get_content(db, content_id)["concept_ids"] if content_id else [])
    items = build_items(db, cids, n, difficulty, seed, source_id=source_id)
    for s in subjective or []:
        items.append({"type": "subjective", "text": s["prompt"], "model_answer": s.get("model_answer", ""), "marks": s.get("marks", 1),
                      "concept": s.get("concept")})
    concept_ids = sorted({it.get("concept") for it in items if it.get("concept")} | set(cids))
    aid = db.x("INSERT INTO school_assignments(class_id, title, kind, instructions, due, items, status, content_id, concept_ids, "
               "created_at, created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (class_id, title, kind if kind in KINDS else "homework", instructions, due, json.dumps(items, ensure_ascii=False), "draft",
                content_id, json.dumps(concept_ids), time.time(), teacher_id))
    return get(db, aid)


def get(db: DB, assignment_id: int, reveal: bool = True) -> dict:
    store.ensure(db)
    a = db.one("SELECT a.*, c.name AS class_name FROM school_assignments a JOIN school_classes c ON c.id=a.class_id WHERE a.id=?",
               (assignment_id,))
    if not a:
        raise KeyError(assignment_id)
    a["items"] = json.loads(a["items"])
    a["concept_ids"] = json.loads(a["concept_ids"] or "[]")
    a["concepts"] = [_concept_name(db, c) for c in a["concept_ids"]]
    if not reveal:
        a["items"] = [public_item(it) for it in a["items"]]
    return a


def public_item(it: dict) -> dict:
    return {k: v for k, v in it.items() if k in ("type", "qtype", "text", "options", "concept", "difficulty", "marks")}


def edit(db: DB, assignment_id: int, *, remove: list[int] | None = None, add_subjective: list[dict] | None = None,
         title: str | None = None, due: float | None = None, instructions: str | None = None, edits: dict | None = None) -> dict:
    """Teacher review of a draft (or a published assignment before anyone submits)."""
    a = get(db, assignment_id)
    items = [it for i, it in enumerate(a["items"]) if i not in set(remove or [])]
    for idx, text in (edits or {}).items():
        i = int(idx)
        if 0 <= i < len(items) and items[i]["type"] == "subjective":
            items[i]["text"] = text
    for s in add_subjective or []:
        items.append({"type": "subjective", "text": s["prompt"], "model_answer": s.get("model_answer", ""), "marks": s.get("marks", 1)})
    db.x("UPDATE school_assignments SET items=?, title=COALESCE(?, title), due=COALESCE(?, due), instructions=COALESCE(?, instructions) "
         "WHERE id=?", (json.dumps(items, ensure_ascii=False), title, due, instructions, assignment_id))
    return get(db, assignment_id)


def publish(db: DB, assignment_id: int) -> dict:
    a = get(db, assignment_id)
    if not a["items"]:
        raise ValueError("an assignment needs at least one question")
    db.x("UPDATE school_assignments SET status='published', published_at=? WHERE id=?", (time.time(), assignment_id))
    return get(db, assignment_id)


def for_class(db: DB, class_id: str) -> list[dict]:
    store.ensure(db)
    out = []
    n = len(store.roster(db, class_id))
    for r in db.q("SELECT id FROM school_assignments WHERE class_id=? ORDER BY created_at DESC", (class_id,)):
        a = get(db, r["id"])
        subs = db.q("SELECT status, score FROM school_submissions WHERE assignment_id=?", (a["id"],))
        done = [s for s in subs if s["status"] in ("submitted", "graded", "needs_review")]
        scored = [s["score"] for s in done if s["score"] is not None]
        a.update(n_items=len(a["items"]), enrolled=n, submitted=len(done), needs_review=sum(1 for s in subs if s["status"] == "needs_review"),
                 mean_score=round(sum(scored) / len(scored), 3) if scored else None)
        del a["items"]
        out.append(a)
    return out


def for_student(db: DB, student_id: str) -> list[dict]:
    store.ensure(db)
    out = []
    now = time.time()
    for c in store.classes_of_student(db, student_id):
        for r in db.q("SELECT id FROM school_assignments WHERE class_id=? AND status='published' ORDER BY COALESCE(due, 9e12)", (c["id"],)):
            a = get(db, r["id"], reveal=False)
            s = db.one("SELECT status, score, submitted_at FROM school_submissions WHERE assignment_id=? AND student_id=?", (a["id"], student_id))
            st = s["status"] if s else "not_started"
            overdue = bool(a["due"] and a["due"] < now and st in ("not_started", "in_progress"))
            out.append({"id": a["id"], "title": a["title"], "kind": a["kind"], "class_name": a["class_name"], "due": a["due"],
                        "n_items": len(a["items"]), "concepts": a["concepts"], "status": st, "score": s["score"] if s else None,
                        "overdue": overdue})
    return out


# --------------------------------------------------------------------------- doing and grading

def _grade_item(db: DB, student_id: str, it: dict, response: str, lang: str) -> dict:
    response = (response or "").strip()
    if it["type"] == "numeric":
        pr = P.Problem.from_dict(it["problem"])
        ev = classify(pr, response)
        ok = ev.kind == "correct"
        if ev.kind not in ("no_number", "speech", "unclear_audio"):
            diag = memory.load_diagnoser(db, student_id)
            diag.update(pr, ev, response)
            memory.save_diagnoser(db, student_id, diag)
            attempts.record(db, student_id, pr, ev, "homework", response, lang)
        why = None
        if ev.matches:
            m = M.BY_ID[ev.matches[0]]
            why = f"Your answer matches the rule '{m.belief}' ({m.name.lower()}). " + M.remedy(m, pr.params, lang)
        return {"score": 1.0 if ok else 0.0, "correct": ok, "evidence": ev.kind, "misconceptions": ev.matches,
                "answer": it["answer"], "solution": it["solution"], "why": why, "concept": it["concept"], "qtype": "numeric"}
    if it["type"] == "bank":
        from ..assess import verify as V

        row = db.one("SELECT * FROM questions WHERE id=?", (it["question_id"],))
        q = json.loads(row["payload"])
        q.setdefault("type", row["qtype"])
        q.setdefault("stem", row["stem"])
        if row["qtype"] == "mcq" and response and not response.isdigit():
            letters = "abcdefgh"
            r0 = response.strip().lower()[:1]
            response = str(letters.index(r0)) if r0 in letters else response
        try:
            g = V.grade(q, response, [], "English")
        except Exception as e:            # a short answer needs the verifier model; without it the teacher reviews
            return {"score": None, "correct": None, "evidence": "needs_review", "note": f"Waiting for teacher review ({type(e).__name__}).",
                    "concept": it["concept"], "qtype": row["qtype"]}
        correct_text = (next(o["text"] for o in q["options"] if o["correct"]) if row["qtype"] == "mcq" else
                        f"{q['numeric_answer']:g}" if row["qtype"] == "numeric" else q.get("answer_text"))
        return {"score": g["score"], "correct": g["score"] >= 0.99, "evidence": "graded", "note": g["note"], "misconceptions":
                [g["misconception"]] if g.get("misconception") else [], "answer": correct_text, "solution": q.get("solution"),
                "concept": it["concept"], "qtype": row["qtype"]}
    # subjective
    suggestion = None
    if response and llm.available("verifier"):
        try:
            suggestion = llm.ask("verifier", "You suggest a score for a school student's written answer. Compare it with the teacher's "
                                 "model answer. Be fair to answers in Hindi or Hinglish. The teacher makes the final decision.",
                                 json.dumps({"question": it["text"], "model_answer": it.get("model_answer"), "student_answer": response,
                                             "marks": it.get("marks", 1)}, ensure_ascii=False),
                                 llm.obj(score=llm.NUM, feedback=llm.STR), max_tokens=600)
        except Exception:
            suggestion = None
    return {"score": None, "correct": None, "evidence": "needs_review", "suggested": suggestion, "concept": it.get("concept"),
            "qtype": "subjective", "marks": it.get("marks", 1)}


def save_answer(db: DB, assignment_id: int, student_id: str, idx: int, response: str) -> dict:
    a = get(db, assignment_id)
    if a["status"] != "published":
        raise ValueError("this assignment is not open")
    s = db.one("SELECT * FROM school_submissions WHERE assignment_id=? AND student_id=?", (assignment_id, student_id))
    answers = json.loads(s["answers"]) if s else {}
    if s and s["status"] in ("submitted", "graded", "needs_review"):
        raise ValueError("already submitted")
    answers[str(idx)] = response
    db.x("INSERT OR REPLACE INTO school_submissions(assignment_id, student_id, answers, results, status, started_at) VALUES(?,?,?,?,?,?)",
         (assignment_id, student_id, json.dumps(answers, ensure_ascii=False), s["results"] if s else "{}", "in_progress",
          s["started_at"] if s else time.time()))
    store.log_activity(db, student_id, "homework_answer", str(assignment_id))
    return {"saved": True, "answers": answers}


def submit(db: DB, assignment_id: int, student_id: str, answers: dict | None = None) -> dict:
    """Grade every item, update the learner model, and record the submission."""
    a = get(db, assignment_id)
    s = db.one("SELECT * FROM school_submissions WHERE assignment_id=? AND student_id=?", (assignment_id, student_id))
    if s and s["status"] in ("submitted", "graded", "needs_review"):
        return submission(db, assignment_id, student_id)
    merged = {**(json.loads(s["answers"]) if s else {}), **{str(k): v for k, v in (answers or {}).items()}}
    st_row = db.one("SELECT language FROM students WHERE id=?", (student_id,)) or {}
    lang = "en" if st_row.get("language") == "en" else "hinglish"
    results = {}
    graph, _ = load_graph(db)
    by_concept: dict[str, list[float]] = {}
    for i, it in enumerate(a["items"]):
        r = _grade_item(db, student_id, it, merged.get(str(i), ""), lang)
        results[str(i)] = r
        if r["score"] is not None and it.get("concept") and it["type"] == "bank":
            by_concept.setdefault(it["concept"], []).append(r["score"])
    # bank items update the course learner model (Guru items already did through the attempt log and diagnosis)
    if by_concept:
        model = load_model(db, student_id, graph)
        for cid, scores in by_concept.items():
            if cid in model.s:
                ups = model.observe(cid, sum(scores) / len(scores), "short", 2, today(), weight=0.8)
                save_updates(db, student_id, model, ups, "homework", sum(scores) / len(scores), f"a{assignment_id}")
    gmodel = load_model(db, student_id, curriculum.graph())
    for it, r in zip(a["items"], results.values()):
        if it["type"] == "numeric" and r["score"] is not None:
            ups = gmodel.observe(it["concept"], r["score"], "numeric", it.get("difficulty", 2), today(), weight=0.8)
            save_updates(db, student_id, gmodel, ups, "homework", r["score"], f"a{assignment_id}")
    pending = any(r["score"] is None for r in results.values())
    status = "needs_review" if pending else "graded"
    db.x("INSERT OR REPLACE INTO school_submissions(assignment_id, student_id, answers, results, score, status, started_at, submitted_at, "
         "graded_at) VALUES(?,?,?,?,?,?,?,?,?)",
         (assignment_id, student_id, json.dumps(merged, ensure_ascii=False), json.dumps(results, ensure_ascii=False),
          _score(results), status, s["started_at"] if s else time.time(), time.time(), None if pending else time.time()))
    store.log_activity(db, student_id, "homework_submit", str(assignment_id))
    return submission(db, assignment_id, student_id)


def _score(results: dict) -> float | None:
    vals = [r["score"] for r in results.values() if r["score"] is not None]
    return round(sum(vals) / len(vals), 3) if vals else None


def submission(db: DB, assignment_id: int, student_id: str) -> dict:
    a = get(db, assignment_id, reveal=False)
    s = db.one("SELECT * FROM school_submissions WHERE assignment_id=? AND student_id=?", (assignment_id, student_id))
    done = bool(s and s["status"] in ("submitted", "graded", "needs_review"))
    return {"assignment": a, "status": s["status"] if s else "not_started", "answers": json.loads(s["answers"]) if s else {},
            "results": json.loads(s["results"]) if (s and done) else {}, "score": s["score"] if s else None,
            "feedback": s["feedback"] if s else ""}


def review(db: DB, assignment_id: int, student_id: str, scores: dict, feedback: str = "") -> dict:
    """The teacher's decision on subjective answers (score 0..1 per item index)."""
    s = db.one("SELECT * FROM school_submissions WHERE assignment_id=? AND student_id=?", (assignment_id, student_id))
    if not s:
        raise KeyError("submission")
    results = json.loads(s["results"])
    for idx, sc in scores.items():
        if str(idx) in results:
            results[str(idx)].update(score=max(0.0, min(1.0, float(sc))), evidence="teacher_reviewed", correct=float(sc) >= 0.99)
    pending = any(r["score"] is None for r in results.values())
    db.x("UPDATE school_submissions SET results=?, score=?, status=?, feedback=?, graded_at=? WHERE assignment_id=? AND student_id=?",
         (json.dumps(results, ensure_ascii=False), _score(results), "needs_review" if pending else "graded", feedback,
          None if pending else time.time(), assignment_id, student_id))
    return submission(db, assignment_id, student_id)


def submissions(db: DB, assignment_id: int) -> list[dict]:
    a = get(db, assignment_id)
    subs = {r["student_id"]: r for r in db.q("SELECT * FROM school_submissions WHERE assignment_id=?", (assignment_id,))}
    out = []
    for st in store.roster(db, a["class_id"]):
        s = subs.get(st["id"])
        out.append({"student_id": st["id"], "name": st["name"], "status": s["status"] if s else "not_started",
                    "score": s["score"] if s else None, "submitted_at": s["submitted_at"] if s else None,
                    "answers": json.loads(s["answers"]) if s else {}, "results": json.loads(s["results"]) if s else {}})
    return out


# --------------------------------------------------------------------------- voice-friendly help on one item

def explain(db: DB, assignment_id: int, student_id: str, idx: int, option: int | None = None, lang: str = "en") -> str:
    """'Why is option B incorrect?' / 'Why is my answer wrong?' for one item."""
    a = get(db, assignment_id)
    it = a["items"][idx]
    sub = submission(db, assignment_id, student_id)
    res = sub["results"].get(str(idx))
    if it["type"] == "bank" and it.get("qtype") == "mcq":
        q = json.loads(db.one("SELECT payload FROM questions WHERE id=?", (it["question_id"],))["payload"])
        if option is None and sub["answers"].get(str(idx), "").isdigit():
            option = int(sub["answers"][str(idx)])
        if option is not None and 0 <= option < len(q["options"]):
            o = q["options"][option]
            letter = "ABCDEFGH"[option]
            if o["correct"]:
                return f"Option {letter} is correct. {q.get('solution', '')}"
            why = o.get("misconception") or "it does not match what the material says"
            return f"Option {letter} is incorrect because {why}. {q.get('solution', '')}"
    if not res:
        return "Submit your answers first, then I can explain each one." if lang == "en" else "Pehle jawab submit karo, phir main har ek samjhaungi."
    if res.get("correct"):
        return "Your answer is correct. " + (res.get("solution") or "")
    return (res.get("why") or "") + (" " if res.get("why") else "") + f"The correct answer is {res.get('answer')}. {res.get('solution') or ''}".strip()


def harder(db: DB, assignment_id: int, idx: int, lang: str = "en", seed: int | None = None) -> dict:
    """'Give me another question, but make it harder' (practice only, not graded into the assignment)."""
    it = get(db, assignment_id)["items"][idx]
    cid = it.get("concept")
    if cid in curriculum.BY_ID:
        pr = P.make(cid, min(3, it.get("difficulty", 2) + 1), "neutral", lang, random.Random(seed))
        return {"text": pr.text, "answer": fmt(pr.key), "solution": P.solution(pr, lang), "concept": cid, "difficulty": pr.difficulty}
    q = db.one("SELECT id FROM questions WHERE concept_id=? AND status='verified' AND difficulty>? ORDER BY difficulty LIMIT 1",
               (cid, it.get("difficulty", 2)))
    if not q:
        raise KeyError("no harder question for this concept yet")
    return _bank_item(db, q["id"])


# --------------------------------------------------------------------------- analytics

def class_analytics(db: DB, class_id: str) -> dict:
    """Completion, quiz performance and the concepts most often got wrong across the class's assignments."""
    rows = for_class(db, class_id)
    published = [a for a in rows if a["status"] == "published"]
    wrong: dict[str, list[int]] = {}
    misc: dict[str, int] = {}
    for a in published:
        full = get(db, a["id"])
        for s in db.q("SELECT results FROM school_submissions WHERE assignment_id=? AND status IN ('graded','needs_review','submitted')", (a["id"],)):
            for idx, r in json.loads(s["results"]).items():
                c = r.get("concept") or full["items"][int(idx)].get("concept")
                if c and r.get("score") is not None:
                    wrong.setdefault(c, [0, 0])
                    wrong[c][1] += 1
                    wrong[c][0] += int(r["score"] < 0.5)
                for m in r.get("misconceptions") or []:
                    if m:
                        misc[m] = misc.get(m, 0) + 1
    hard = sorted(({"concept_id": c, "name": _concept_name(db, c), "wrong": w, "answered": n, "rate": round(w / n, 3)}
                   for c, (w, n) in wrong.items() if n), key=lambda x: -x["rate"])
    total_slots = sum(a["enrolled"] for a in published)
    return {"assignments": len(published), "completion": round(sum(a["submitted"] for a in published) / total_slots, 3) if total_slots else None,
            "mean_score": round(sum(a["mean_score"] for a in published if a["mean_score"] is not None) /
                                max(1, sum(1 for a in published if a["mean_score"] is not None)), 3) if published else None,
            "frequently_misunderstood": hard[:6],
            "misconceptions": sorted(({"id": k, "name": M.BY_ID[k].name if k in M.BY_ID else k, "count": v} for k, v in misc.items()),
                                     key=lambda x: -x["count"])[:6]}
