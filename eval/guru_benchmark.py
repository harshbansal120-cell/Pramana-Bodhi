"""Pramāṇa Bodhi (Guru) benchmark: can the tutor tell a misconception from a slip or a misheard number?

Two parts, both offline and deterministic (no API key, no network):

1. Spoken-answer reading. A fixed set of utterances in English, Hindi-in-Latin-script, Hinglish
   and code-mixed speech, including hedged and self-correcting answers, with the value a teacher
   would take as the answer.

2. Diagnosis through full lessons. Simulated students with KNOWN buggy rules (or none) take real
   Guru lessons through `session.turn`. They make arithmetic slips and are heard through a
   recogniser that turns "fifteen" into "fifty". We compare
       guru   : hypothesis -> discriminating follow-up -> confirm (the product)
       naive  : label a misconception the first time an answer matches a buggy rule
   on the same answers. Ground truth makes precision, recall and the false-diagnosis rate exact.

    python eval/guru_benchmark.py            # writes eval/results/guru_benchmark.json and .png
"""
from __future__ import annotations

import json
import random
import statistics
import sys
import tempfile
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pramana.db import DB  # noqa: E402
from pramana.guru import memory, misconceptions as M, simulate as SM  # noqa: E402
from pramana.guru.diagnosis import naive_label  # noqa: E402
from pramana.guru.spoken import read  # noqa: E402

OUT = ROOT / "eval" / "results"

# (utterance, expected answer, language tag, phenomenon)
UTTERANCES = [
    ("50", "50", "en", "plain"), ("fifty rupees", "50", "en", "plain"), ("it's 3/4", "3/4", "en", "plain"),
    ("three fourths", "3/4", "en", "fraction words"), ("three by four", "3/4", "en", "fraction words"),
    ("two hundred and fifty", "250", "en", "compound"), ("x equals seven", "7", "en", "equation"),
    ("x = 12", "12", "en", "equation"), ("one and a half", "3/2", "en", "mixed number"),
    ("I think it's 25 because 25 divided by 200 is something like", "25", "en", "hedged + reasoning"),
    ("the answer is 5/6 because 3 plus 2 is 5", "5/6", "en", "reasoning after answer"),
    ("maybe 40", "40", "en", "hedged"), ("I don't know", None, "en", "don't know"),
    ("two point five", "5/2", "en", "decimal words"), ("12.5 percent", "25/2", "en", "decimal"),
    ("pachaas", "50", "hinglish", "Hindi number"), ("pachaas hoga", "50", "hinglish", "answer cue after"),
    ("jawab chalis hai", "40", "hinglish", "answer cue before"), ("teen bata chaar", "3/4", "hinglish", "Hindi fraction"),
    ("do bata paanch", "2/5", "hinglish", "Hindi fraction, 'do'"), ("dedh sau", "150", "hinglish", "dedh"),
    ("saadhe teen", "7/2", "hinglish", "saadhe"), ("aadha", "1/2", "hinglish", "aadha"),
    ("mujhe lagta hai 60 aayega", "60", "hinglish", "hedged Hinglish"), ("x ki value 9 hai", "9", "hinglish", "equation"),
    ("pata nahi", None, "hinglish", "don't know"), ("२५", "25", "hi", "Devanagari digits"),
    ("पचास", "50", "hi", "Devanagari word"), ("तीन बटा चार", "3/4", "hi", "Devanagari fraction"),
    ("200 ka 25% matlab 50", "50", "code-mixed", "restates question"), ("first I did 200 divided by 4 so 50", "50", "code-mixed", "reasoning first"),
    ("teen by chaar", "3/4", "code-mixed", "mixed fraction"), ("seven by twelve", "7/12", "en", "fraction words"),
    ("x is 4 because 12 minus 3 is 9 hmm", "4", "en", "reasoning after answer"),
]


def reading_benchmark() -> dict:
    rows, by_lang = [], {}
    for text, expected, lang, kind in UTTERANCES:
        got = read(text).answer
        ok = (got is None and expected is None) or (got is not None and expected is not None and got == F(expected))
        rows.append({"utterance": text, "expected": expected, "got": None if got is None else str(got), "ok": ok,
                     "language": lang, "phenomenon": kind})
        b = by_lang.setdefault(lang, [0, 0])
        b[0] += ok
        b[1] += 1
    return {"n": len(rows), "accuracy": round(sum(r["ok"] for r in rows) / len(rows), 3),
            "by_language": {k: {"correct": v[0], "n": v[1], "accuracy": round(v[0] / v[1], 3)} for k, v in by_lang.items()},
            "failures": [r for r in rows if not r["ok"]], "rows": rows}


def population(seed: int, per_bug: int, clean: int) -> list[dict]:
    rng = random.Random(seed)
    pop = []
    styles = ["digits", "en", "hinglish"]
    for m in M.LIBRARY:
        for i in range(per_bug):
            pop.append({"bugs": [m.id], "concept": m.concept, "slip": 0.08, "asr": 0.10, "style": rng.choice(styles), "profile": "one misconception"})
    concepts = sorted({m.concept for m in M.LIBRARY})
    for i in range(clean):
        pop.append({"bugs": [], "concept": rng.choice(concepts), "slip": 0.08, "asr": 0.10, "style": rng.choice(styles), "profile": "no misconception"})
    for i in range(clean):
        pop.append({"bugs": [], "concept": rng.choice(concepts), "slip": 0.25, "asr": 0.35, "style": rng.choice(styles), "profile": "no misconception, noisy (slips + mishearing)"})
    return pop


def diagnosis_benchmark(seed: int = 7, per_bug: int = 6, clean: int = 40, turns: int = 22) -> dict:
    tmp = Path(tempfile.mkdtemp())
    db = DB(tmp / "bench.sqlite")
    memory.ensure(db)
    pop = population(seed, per_bug, clean)
    results = []
    for i, spec in enumerate(pop):
        sid = f"sim{i:03d}"
        db.x("INSERT INTO students(id, name, level, language, created_at) VALUES(?,?,?,?,0)", (sid, sid, "intermediate", "en"))
        st = SM.SimStudent(sid, sid, spec["bugs"], slip=spec["slip"], asr_noise=spec["asr"], style=spec["style"],
                           rng=random.Random(seed * 1000 + i))
        naive: set[str] = set()
        naive_turn: dict[str, int] = {}
        attempts = [0]

        def observe(problem, text, phase, naive=naive, naive_turn=naive_turn, attempts=attempts):
            attempts[0] += 1
            lab = naive_label(problem, text)
            if lab and lab not in naive:
                naive.add(lab)
                naive_turn[lab] = attempts[0]

        replies = SM.converse(db, st, spec["concept"], turns, observer=observe)
        prof = memory.profile(db, sid)
        confirmed = {p["misconception_id"] for p in prof if p["status"] in ("confirmed", "resolved")
                     and p["items"] >= 2}
        ever_confirmed_rows = db.q("SELECT data FROM guru_hypotheses WHERE student_id=?", (sid,))
        probes_ok = all(json.loads(r["data"])["probes"] >= 1 or len(json.loads(r["data"])["items_matched"]) >= 2
                        for r in ever_confirmed_rows if json.loads(r["data"])["status"] in ("confirmed", "resolved"))
        speech_checks = sum(1 for r in replies if r.get("move") and r["move"].get("action") == "confirm_number")
        turn_confirm = None
        for k, r in enumerate(replies):
            if any(h["status"] == "confirmed" and h["misconception"] in spec["bugs"] for h in r.get("hypotheses", [])):
                turn_confirm = k
                break
        results.append({**spec, "id": sid, "guru": sorted(confirmed), "naive": sorted(naive), "probes_ok": probes_ok,
                        "speech_checks": speech_checks, "turn_confirm": turn_confirm, "turns": len(replies),
                        "naive_turn": min(naive_turn.values()) if naive_turn else None})

    def score(policy: str) -> dict:
        tp = fp = fn = 0
        clean_flagged = clean_total = noisy_flagged = noisy_total = 0
        for r in results:
            truth, got = set(r["bugs"]), set(r[policy])
            tp += len(truth & got)
            fp += len(got - truth)
            fn += len(truth - got)
            if not truth:
                if "noisy" in r["profile"]:
                    noisy_total += 1
                    noisy_flagged += bool(got)
                else:
                    clean_total += 1
                    clean_flagged += bool(got)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        return {"precision": round(prec, 3), "recall": round(rec, 3),
                "f1": round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0.0,
                "false_positives": fp, "true_positives": tp, "missed": fn,
                "false_diagnosis_rate_clean": round(clean_flagged / max(1, clean_total), 3),
                "false_diagnosis_rate_noisy": round(noisy_flagged / max(1, noisy_total), 3)}

    by_bug = {}
    for m in M.LIBRARY:
        rs = [r for r in results if r["bugs"] == [m.id]]
        by_bug[m.id] = {"name": m.name, "concept": m.concept, "n": len(rs),
                        "guru_recall": round(sum(m.id in r["guru"] for r in rs) / max(1, len(rs)), 3),
                        "naive_recall": round(sum(m.id in r["naive"] for r in rs) / max(1, len(rs)), 3),
                        "guru_wrong_labels": sum(len(set(r["guru"]) - {m.id}) for r in rs),
                        "naive_wrong_labels": sum(len(set(r["naive"]) - {m.id}) for r in rs)}
    tc = [r["turn_confirm"] for r in results if r["turn_confirm"] is not None]
    return {
        "students": len(results), "turns_per_lesson": turns, "seed": seed,
        "profiles": {p: sum(r["profile"] == p for r in results) for p in sorted({r["profile"] for r in results})},
        "guru": score("guru"), "naive": score("naive"),
        "probe_before_confirm": round(sum(r["probes_ok"] for r in results) / len(results), 3),
        "median_turns_to_confirm": statistics.median(tc) if tc else None,
        "speech_confirmations_asked": sum(r["speech_checks"] for r in results),
        "by_misconception": by_bug,
        "students_detail": results,
    }


def figure(res: dict, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    g, n = res["diagnosis"]["guru"], res["diagnosis"]["naive"]
    fig, axes = plt.subplots(1, 3, figsize=(15, 5.4), gridspec_kw={"width_ratios": [1.25, 1.6, 1.15]})
    indigo, saffron, grey = "#3f3a9c", "#e08a1e", "#9a948b"
    ax = axes[0]
    labels = ["Precision", "Recall", "False diag.\nclean", "False diag.\nnoisy speech"]
    gv = [g["precision"], g["recall"], g["false_diagnosis_rate_clean"], g["false_diagnosis_rate_noisy"]]
    nv = [n["precision"], n["recall"], n["false_diagnosis_rate_clean"], n["false_diagnosis_rate_noisy"]]
    x = range(len(labels))
    b1 = ax.bar([i - 0.2 for i in x], gv, 0.38, color=indigo, label="Guru: probe, then confirm")
    b2 = ax.bar([i + 0.2 for i in x], nv, 0.38, color=saffron, label="Naive: label on first match")
    for bars in (b1, b2):
        for b in bars:
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.015, f"{b.get_height():.2f}", ha="center", fontsize=9)
    ax.set_xticks(list(x), labels, fontsize=9)
    ax.set_ylim(0, 1.38)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_title("A. Diagnosis quality", loc="left", fontweight="bold")
    ax.legend(frameon=False, fontsize=9, loc="upper center", ncol=1)
    ax.spines[["top", "right"]].set_visible(False)

    ax = axes[1]
    bb = res["diagnosis"]["by_misconception"]
    keys = sorted(bb, key=lambda k: (bb[k]["concept"], k))
    ys = range(len(keys))
    ax.barh([y + 0.2 for y in ys], [bb[k]["guru_recall"] for k in keys], 0.38, color=indigo, label="Guru recall")
    ax.barh([y - 0.2 for y in ys], [bb[k]["naive_wrong_labels"] / max(1, bb[k]["n"]) for k in keys], 0.38, color=saffron,
            label="Naive wrong labels per student")
    ax.set_yticks(list(ys), [k for k in keys], fontsize=8)
    ax.invert_yaxis()
    ax.set_title("B. Per misconception", loc="left", fontweight="bold", pad=38)
    ax.set_xlim(0, 1.05)
    ax.legend(frameon=False, fontsize=8, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2)
    ax.spines[["top", "right"]].set_visible(False)

    ax = axes[2]
    bl = res["reading"]["by_language"]
    langs = list(bl)
    vals = [bl[k]["accuracy"] for k in langs]
    bars = ax.bar(langs, vals, color=[indigo, "#6c66c9", saffron, grey][: len(langs)])
    for b, k in zip(bars, langs):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.02, f"{bl[k]['correct']}/{bl[k]['n']}", ha="center", fontsize=9)
    ax.set_ylim(0, 1.15)
    ax.set_title("C. Reading spoken answers", loc="left", fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle(f"Pramana Bodhi · Guru benchmark · {res['diagnosis']['students']} simulated students, "
                 f"{res['reading']['n']} utterances · synthetic data, not learner measurements", fontsize=11, color="#444")
    fig.tight_layout()
    fig.savefig(path, dpi=160)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    res = {"reading": reading_benchmark(), "diagnosis": diagnosis_benchmark()}
    slim = json.loads(json.dumps(res))
    (OUT / "guru_benchmark.json").write_text(json.dumps(slim, indent=1, ensure_ascii=False), encoding="utf-8")
    figure(res, OUT / "guru_benchmark.png")
    d = res["diagnosis"]
    print(f"reading accuracy {res['reading']['accuracy']} on {res['reading']['n']} utterances")
    for k in ("guru", "naive"):
        print(k, d[k])
    print("probe before confirm:", d["probe_before_confirm"], "| median turns to confirm:", d["median_turns_to_confirm"],
          "| speech confirmations asked:", d["speech_confirmations_asked"])


if __name__ == "__main__":
    main()
