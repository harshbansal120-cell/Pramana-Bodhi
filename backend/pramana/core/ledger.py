"""Learning evidence ledger: every claim about a student traced to what they actually did.

Each concept gets one of four standings, and every entry carries its date and the observation behind it:

    demonstrated     strong evidence: right answers on different items, a correct explanation, transfer to a new setting
    difficulty       demonstrated difficulty: wrong answers, a confirmed misconception
    suspected        a hypothesis the system has NOT verified (one matching answer, a misconception being checked)
    not assessed     nothing recorded yet

Reports, the parent assistant and the teacher's views quote this ledger, so Pramana never claims more than it has seen.
"""
from __future__ import annotations

import json
import time

from ..db import DB
from ..guru import attempts, curriculum, memory, misconceptions as M
from ..service import load_model, today
from . import store

SOURCE_WORDS = {"lesson": "in a lesson", "homework": "in homework", "transfer": "in an unfamiliar setting", "radar": "in a memory check",
                "classroom": "in class", "group": "in group practice", "offline": "offline", "ivr": "on a phone call",
                "working": "in written working", "debate": "while defending an answer", "assessment": "in a test"}


def _day(ts: float) -> str:
    return time.strftime("%d %b", time.localtime(ts))


def entries(db: DB, student_id: str, concept: str | None = None, limit: int = 200) -> list[dict]:
    store.ensure(db)
    memory.ensure(db)
    out = []
    for r in attempts.rows(db, student_id, concept):
        where = SOURCE_WORDS.get(r["source"], r["source"])
        q = (r["question"] or "")[:90]
        if r["correct"]:
            strength = "strong" if not r["hedged"] else "moderate"
            obs = f"Correctly answered {where}: “{q}”" + (" (said it was a guess)" if r["hedged"] else "")
            kind = "demonstrated"
        elif r["matches"]:
            m = M.BY_ID.get(r["matches"][0])
            obs = f"Answered {r['heard'] or r['response']} {where} to “{q}”, which follows the rule: {m.belief if m else r['matches'][0]}"
            kind, strength = "difficulty", "moderate"
        elif r["evidence"] == "slip":
            obs = f"Arithmetic slip {where} on “{q}” (method looked right)"
            kind, strength = "difficulty", "weak"
        elif r["evidence"] == "dont_know":
            obs = f"Said they did not know {where}: “{q}”"
            kind, strength = "difficulty", "weak"
        else:
            obs = f"Answered {r['heard'] or r['response']} {where} to “{q}” (wrong, reason not yet known)"
            kind, strength = "difficulty", "weak"
        out.append({"ts": r["ts"], "date": _day(r["ts"]), "concept_id": r["concept_id"], "kind": kind, "strength": strength,
                    "observation": obs, "source": r["source"]})
    for h in db.q("SELECT * FROM guru_hypotheses WHERE student_id=?" + (" AND concept_id=?" if concept else ""),
                  (student_id, concept) if concept else (student_id,)):
        m = M.BY_ID.get(h["misconception_id"])
        if not m or (h["status"] == "open" and h["posterior"] <= 0.13):
            continue
        d = json.loads(h["data"])
        if h["status"] in ("suspected", "open"):
            kind, strength = "suspected", "hypothesis"
            obs = f"Possible issue: may believe “{m.belief}” ({len(d.get('items_matched', []))} matching item(s); being checked with follow-up questions)"
        elif h["status"] == "confirmed":
            kind, strength = "difficulty", "strong"
            obs = f"Confirmed misconception: “{m.belief}” (matched on {len(d.get('items_matched', []))} different items)"
        elif h["status"] == "resolved":
            kind, strength = "demonstrated", "strong"
            obs = f"Corrected the misconception “{m.belief}”: now answers the discriminating questions correctly"
        else:
            kind, strength = "demonstrated", "moderate"
            obs = f"Ruled out “{m.belief}”: an earlier answer was a one-off"
        out.append({"ts": h["last_seen"] or h["first_seen"] or 0, "date": _day(h["last_seen"] or h["first_seen"] or 0), "concept_id": h["concept_id"],
                    "kind": kind, "strength": strength, "observation": obs, "source": "diagnosis"})
    for t in db.q("SELECT * FROM core_teachback WHERE student_id=?" + (" AND concept_id=?" if concept else ""), (student_id, concept) if concept else (student_id,)):
        good = t["score"] >= 0.6
        out.append({"ts": t["ts"], "date": _day(t["ts"]), "concept_id": t["concept_id"], "kind": "demonstrated" if good else "difficulty",
                    "strength": "strong" if good else "moderate", "source": "teachback",
                    "observation": ("Explained the idea in their own words" if good else "Could not yet explain the idea in their own words")
                    + f" (covered {len(json.loads(t['ideas_hit']))} of {len(json.loads(t['ideas_hit'])) + len(json.loads(t['ideas_missing']))} key ideas)"})
    for e in db.q("SELECT * FROM guru_experiments WHERE student_id=?" + (" AND concept_id=?" if concept else ""), (student_id, concept) if concept else (student_id,)) \
            if db.one("SELECT name FROM sqlite_master WHERE name='guru_experiments'") else []:
        if e["concept_id"]:
            out.append({"ts": e["ts"], "date": _day(e["ts"]), "concept_id": e["concept_id"], "kind": "demonstrated" if e["success"] else "difficulty",
                        "strength": "moderate" if e["success"] else "weak", "source": "experiment",
                        "observation": f"{'Solved' if e['success'] else 'Did not yet solve'} a hands-on {e['exp_type'].replace('_', ' ')} task ({e['strategy'].replace('_', ' ')})"})
    out.sort(key=lambda x: -x["ts"])
    return out[:limit]


def standing(db: DB, student_id: str) -> list[dict]:
    """Per concept: demonstrated / difficulty / suspected / not assessed, with the evidence counts behind it."""
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    ent = entries(db, student_id, limit=2000)
    out = []
    for c in g.ids:
        mine = [e for e in ent if e["concept_id"] == c]
        strong = [e for e in mine if e["kind"] == "demonstrated" and e["strength"] in ("strong", "moderate")]
        diff = [e for e in mine if e["kind"] == "difficulty"]
        sus = [e for e in mine if e["kind"] == "suspected"]
        confirmed = any("Confirmed misconception" in e["observation"] for e in diff)
        p = model.p_now(c, t)
        recent = sorted(mine, key=lambda e: -e["ts"])[:4]
        recent_wrong = sum(1 for e in recent if e["kind"] == "difficulty")
        if not mine:
            label = "not assessed"
        elif confirmed or (recent_wrong >= 2 and p < 0.6):
            label = "difficulty"
        elif len(strong) >= 2 and p >= 0.7 and not sus:
            label = "demonstrated"
        else:
            label = "suspected" if sus else ("difficulty" if recent_wrong and p < 0.5 else "partly demonstrated")
        out.append({"concept_id": c, "name": curriculum.BY_ID[c]["name"], "topic": curriculum.BY_ID[c]["topic"], "standing": label,
                    "mastery": round(p, 3), "evidence": {"demonstrated": len(strong), "difficulty": len(diff), "suspected": len(sus)},
                    "latest": recent[0]["observation"] if recent else None})
    return out
