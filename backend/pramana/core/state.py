"""The unified student state, read by every part of Pramana (lesson, Today, Mind Lab, teacher, parent, voice brain).

    mastery   per concept, with the ledger standing (demonstrated / difficulty / suspected / not assessed)
    gaps      never understood · forgetting · prerequisites missing for what comes next · repeated mistakes ·
              improving unusually fast
    next      the next step: a prerequisite to repair first, a fading concept to revise, or the next concept
"""
from __future__ import annotations

import time

from ..db import DB
from ..guru import curriculum, memory, radar
from ..service import load_model, today
from . import ledger


def _gains(db: DB, student_id: str, days: int = 7) -> dict[str, float]:
    """Mastery change per concept over the last `days` (first p_before to latest p_after)."""
    since = time.time() - days * 86400
    rows = db.q("SELECT concept_id, p_before, p_after, ts FROM events WHERE student_id=? AND ts>=? ORDER BY ts", (student_id, since))
    first, last = {}, {}
    for r in rows:
        first.setdefault(r["concept_id"], r["p_before"])
        last[r["concept_id"]] = r["p_after"]
    return {c: (last[c] or 0) - (first[c] or 0) for c in last}


def gaps(db: DB, student_id: str) -> dict:
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    stand = {s["concept_id"]: s for s in ledger.standing(db, student_id)}
    rad = radar.scan(db, student_id)
    prof = memory.profile(db, student_id)
    tried = [c for c in g.ids if model.s[c].n > 0]
    never = [c for c in tried if model.p_now(c, t) < 0.5 and stand[c]["evidence"]["demonstrated"] < 2]
    forgetting = [r["concept_id"] for r in rad["items"] if r["status"] in ("due", "fading")]
    nxt = model.select([c for c in g.ids if c != "m-arith"], t)
    missing = [a for a in g.ancestors(nxt) if model.p_now(a, t) < 0.6]
    repeated = sorted({p["concept_id"] for p in prof if p["status"] in ("confirmed",) or (p["items"] >= 2 and p["status"] == "suspected")})
    gain = _gains(db, student_id)
    rapid = [c for c, d in sorted(gain.items(), key=lambda x: -x[1]) if d >= 0.3 and c in curriculum.BY_ID]
    name = lambda ids: [{"concept_id": c, "name": curriculum.BY_ID[c]["name"]} for c in ids if c in curriculum.BY_ID]   # noqa: E731
    return {"never_understood": name(never), "forgetting": name(forgetting),
            "missing_prerequisites": {"for": {"concept_id": nxt, "name": curriculum.BY_ID[nxt]["name"]}, "concepts": name(missing)},
            "repeated_mistakes": [{"concept_id": p["concept_id"], "name": p["concept"], "belief": p["belief"], "status": p["status"]}
                                  for p in prof if p["concept_id"] in repeated and p["status"] in ("confirmed", "suspected")],
            "rapid_improvement": [{"concept_id": c, "name": curriculum.BY_ID[c]["name"], "gain": round(gain[c], 2)} for c in rapid]}


def build(db: DB, student_id: str) -> dict:
    s = db.one("SELECT id, name, language FROM students WHERE id=?", (student_id,))
    if not s:
        raise KeyError(student_id)
    gp = gaps(db, student_id)
    stand = ledger.standing(db, student_id)
    if gp["missing_prerequisites"]["concepts"]:
        c = gp["missing_prerequisites"]["concepts"][0]
        nxt = {"kind": "repair", "concept_id": c["concept_id"], "name": c["name"],
               "why": f"it is needed for {gp['missing_prerequisites']['for']['name'].lower()}"}
    elif gp["forgetting"]:
        c = gp["forgetting"][0]
        nxt = {"kind": "revise", "concept_id": c["concept_id"], "name": c["name"], "why": "it is starting to fade"}
    else:
        c = gp["missing_prerequisites"]["for"]
        nxt = {"kind": "learn", "concept_id": c["concept_id"], "name": c["name"], "why": "you are ready for it"}
    return {"student": s, "mastery": stand, "gaps": gp, "next": nxt}


def brief(db: DB, student_id: str) -> dict:
    """A compact version for the voice brain's snapshot."""
    st = build(db, student_id)
    return {"next_step": st["next"], "never_understood": [x["name"] for x in st["gaps"]["never_understood"]][:3],
            "forgetting": [x["name"] for x in st["gaps"]["forgetting"]][:3],
            "improving_fast": [x["name"] for x in st["gaps"]["rapid_improvement"]][:3],
            "demonstrated": [m["name"] for m in st["mastery"] if m["standing"] == "demonstrated"][:5]}
