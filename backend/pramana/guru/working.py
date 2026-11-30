"""Cross-modal understanding: check the student's WORKING, not only the final answer.

Working can arrive as typed steps, a drawing on the canvas, or a photograph of handwritten work.
Images are transcribed into lines by a vision-language model (when one is configured); the lines
are then checked by exact arithmetic here, never by the model:

    * every line "A = B = C" must have equal sides (with exact fractions);
    * a line with x must have the same solution as the original equation (a step that changes the
      solution broke the equation, e.g. moving a term without changing its sign);
    * a step whose value equals a known buggy rule's output for this problem is tagged with that
      misconception and fed to the diagnosis engine as reasoning evidence;
    * a right final answer reached through a wrong step is flagged: errors that cancel out.

Optional narration ("speak while writing") is read for stated steps, exactly like a spoken answer.
"""
from __future__ import annotations

import re
from fractions import Fraction as F
from pathlib import Path

from ..db import DB
from ..service import load_model, save_updates, today
from . import attempts, curriculum, memory, misconceptions as M, problems as P
from .diagnosis import Evidence, classify
from .spoken import fmt, read
from ..keys import missing as _missing


class ParseError(ValueError):
    pass


# --------------------------------------------------------------------------- a tiny exact parser for linear expressions

Lin = tuple[F, F]          # coefficient of x, constant


def _normalise(s: str) -> str:
    s = s.replace("×", "*").replace("·", "*").replace("÷", "/").replace("−", "-").replace("–", "-").replace(":", "/")
    s = re.sub(r"(?<=\d)\s+[xX]\s+(?=\d)", "*", s)            # "3 x 4" is a product, "3x" is 3 times x
    s = re.sub(r"\bof\b", "*", s, flags=re.I)
    s = re.sub(r"(?i)\b(answer|ans|so|therefore|hence|jawab)\b", "", s)
    s = s.replace("₹", "").replace("Rs.", "").replace("rs", "")
    return s.strip().rstrip(".")


def _tokens(s: str) -> list[str]:
    toks = re.findall(r"\d+(?:\.\d+)?|[xX]|[+\-*/()%]", s)
    if "".join(toks) != re.sub(r"\s+", "", s):
        raise ParseError(f"cannot read '{s}'")
    return toks


class _Parser:
    def __init__(self, toks: list[str]):
        self.t, self.i = toks, 0

    def peek(self) -> str | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self) -> str:
        tok = self.peek()
        if tok is None:
            raise ParseError("unexpected end")
        self.i += 1
        return tok

    def expr(self) -> Lin:
        a = self.term()
        while self.peek() in ("+", "-"):
            op = self.take()
            b = self.term()
            a = (a[0] + b[0], a[1] + b[1]) if op == "+" else (a[0] - b[0], a[1] - b[1])
        return a

    def term(self) -> Lin:
        a = self.factor()
        while True:
            nxt = self.peek()
            if nxt in ("*", "/"):
                op = self.take()
                b = self.factor()
                a = _mul(a, b) if op == "*" else _div(a, b)
            elif nxt is not None and (nxt in ("(", "x", "X") or re.match(r"\d", nxt)):
                a = _mul(a, self.factor())              # implicit product: 3x, 2(x + 1)
            else:
                return a

    def factor(self) -> Lin:
        tok = self.take()
        if tok == "-":
            v = self.factor()
            return (-v[0], -v[1])
        if tok == "+":
            return self.factor()
        if tok == "(":
            v = self.expr()
            if self.take() != ")":
                raise ParseError("missing )")
            return self._percent(v)
        if tok in ("x", "X"):
            return (F(1), F(0))
        if re.match(r"\d", tok):
            return self._percent((F(0), F(tok)))
        raise ParseError(f"unexpected '{tok}'")

    def _percent(self, v: Lin) -> Lin:
        if self.peek() == "%":
            self.take()
            return (v[0] / 100, v[1] / 100)
        return v


def _mul(a: Lin, b: Lin) -> Lin:
    if a[0] and b[0]:
        raise ParseError("not linear")
    return (a[0] * b[1] + b[0] * a[1], a[1] * b[1])


def _div(a: Lin, b: Lin) -> Lin:
    if b[0] or b[1] == 0:
        raise ParseError("division by x or by zero")
    return (a[0] / b[1], a[1] / b[1])


def parse(s: str) -> Lin:
    p = _Parser(_tokens(_normalise(s)))
    v = p.expr()
    if p.peek() is not None:
        raise ParseError(f"unexpected '{p.peek()}'")
    return v


# --------------------------------------------------------------------------- checking steps

def _solve(lhs: Lin, rhs: Lin) -> F | None | str:
    a, b = lhs[0] - rhs[0], rhs[1] - lhs[1]
    if a == 0:
        return "all" if b == 0 else None
    return b / a


def check_line(line: str, solution: F | None) -> dict:
    """One line of working. Returns its parts, whether it holds, and the values it states."""
    raw = line.strip()
    out = {"line": raw, "ok": None, "values": [], "solution": None, "issue": None}
    if not raw:
        return out
    parts = [p for p in re.split(r"=|⇒|=>|→", raw) if p.strip()]
    try:
        vals = [parse(p) for p in parts]
    except ParseError as e:
        out.update(ok=None, issue=f"Could not read this line ({e}).")
        return out
    has_x = any(v[0] for v in vals)
    out["values"] = [fmt(v[1]) for v in vals if not v[0]]
    if not has_x:
        consts = [v[1] for v in vals]
        bad = next((i for i in range(1, len(consts)) if consts[i] != consts[i - 1]), None)
        if bad is None:
            out["ok"] = True
        else:
            out.update(ok=False, issue=f"{parts[bad - 1].strip()} is {fmt(consts[bad - 1])}, not {fmt(consts[bad])}.")
        return out
    sols = [_solve(vals[i], vals[i + 1]) for i in range(len(vals) - 1)]
    out["solution"] = [fmt(s) if isinstance(s, F) else s for s in sols]
    if solution is None:
        out["ok"] = all(s is not None for s in sols)
        return out
    wrong = [s for s in sols if s != solution and s != "all"]
    if not wrong:
        out["ok"] = True
    else:
        s = wrong[0]
        out.update(ok=False, issue=(f"This step changes the equation: it would make x = {fmt(s)}, but the original equation has x = {fmt(solution)}."
                                    if isinstance(s, F) else "This step has no solution, so something changed the equation."))
    return out


def _problem_solution(pr: P.Problem | None, lines: list[str]) -> F | None:
    if pr and pr.kind in ("lin-eq", "word"):
        return pr.key
    if lines and "=" in lines[0]:
        try:
            parts = [parse(p) for p in lines[0].split("=") if p.strip()]
            if len(parts) == 2 and (parts[0][0] or parts[1][0]):
                s = _solve(parts[0], parts[1])
                return s if isinstance(s, F) else None
        except ParseError:
            return None
    return None


def check(lines: list[str], pr: P.Problem | None = None, narration: str = "", final: str | None = None) -> dict:
    lines = [ln for ln in (x.strip() for x in lines) if ln]
    sol = _problem_solution(pr, lines)
    steps = [check_line(ln, sol) for ln in lines]
    key = pr.key if pr else None
    bugs = {k: F(v) for k, v in (pr.bugs if pr else {}).items() if F(v) != key}
    for s in steps:
        tags = []
        for v in s["values"]:
            fv = F(v)
            tags += [mid for mid, b in bugs.items() if b == fv and fv != key]
        s["misconceptions"] = [{"id": m, "name": M.BY_ID[m].name} for m in sorted(set(tags))]
    # the final answer: explicit, else the last value on the last readable line, else the last x = value
    final_v = None
    if final:
        r = read(final)
        final_v = r.answer
    if final_v is None:
        for s in reversed(steps):
            if s["solution"]:
                if isinstance(s["solution"][-1], str) and s["solution"][-1] != "all":
                    final_v = F(s["solution"][-1])
                    break
            elif s["values"]:
                final_v = F(s["values"][-1])
                break
    narr = classify(pr, narration) if (pr and narration.strip()) else None
    narr_tags = sorted(set(narr.reasoning)) if narr else []
    bad = [i for i, s in enumerate(steps) if s["ok"] is False]
    final_ok = (final_v == key) if (key is not None and final_v is not None) else None
    if final_ok and bad:
        verdict = "right_answer_wrong_working"
        summary = (f"Your final answer {fmt(final_v)} is right, but step {bad[0] + 1} is not true. "
                   f"The mistakes cancelled out, so the method would fail on another problem.")
    elif final_ok:
        verdict = "correct"
        summary = "Every step holds and the final answer is right."
    elif bad:
        verdict = "wrong_step"
        summary = f"Step {bad[0] + 1} is where it goes wrong: {steps[bad[0]]['issue']}"
    elif final_ok is False:
        verdict = "wrong_answer"
        summary = f"The steps hold, but the final answer {fmt(final_v)} does not answer the question (it should be {fmt(key)})."
    else:
        verdict = "checked"
        summary = "Every readable step holds." if not any(s["ok"] is None and s["line"] for s in steps) else "Some lines could not be read."
    misc = sorted({m["id"] for s in steps for m in s["misconceptions"]} | set(narr_tags))
    if misc:
        summary += " " + "; ".join(f"A step matches the rule '{M.BY_ID[m].belief}'" for m in misc[:2]) + "."
    return {"steps": steps, "final": fmt(final_v) if final_v is not None else None, "final_correct": final_ok, "verdict": verdict,
            "summary": summary, "misconceptions": [{"id": m, "name": M.BY_ID[m].name, "belief": M.BY_ID[m].belief} for m in misc],
            "narration_steps": [f"{fmt(a)} {op} {fmt(b)}" for a, op, b in read(narration).operations] if narration else []}


def explain_step(result: dict, index: int, lang: str = "en") -> str:
    """'Point to a step': what Guru sees in that one line."""
    if not (0 <= index < len(result["steps"])):
        raise KeyError("step")
    s = result["steps"][index]
    if s["ok"] is None:
        return s["issue"] or "I could not read this line. Try writing it as numbers and symbols, like 3/4 + 1/4 = 1."
    if s["ok"]:
        txt = f"Step {index + 1} holds: {s['line']}."
        if s["misconceptions"]:
            txt += f" But its value matches the rule '{M.BY_ID[s['misconceptions'][0]['id']].belief}', which does not work in general."
        return txt
    return f"Step {index + 1}: {s['issue']}"


# --------------------------------------------------------------------------- images

def transcribe(image_path: Path) -> dict:
    """Handwriting or a drawing -> lines of working, via the configured vision-language model."""
    from .. import llm
    from PIL import Image

    if not llm.available("generator"):
        raise llm.LLMUnavailable(_missing("Checking a photo of written working", "GEMINI_API_KEY (or ANTHROPIC_API_KEY)") + " Typing the steps works without a key.")
    png = image_path.with_suffix(".norm.png")
    with Image.open(image_path) as im:
        im = im.convert("RGB")
        im.thumbnail((1600, 1600))
        im.save(png, "PNG")
    out = llm.ask("generator",
                  "You transcribe a school student's handwritten or drawn maths working. Copy each line of working exactly as "
                  "written, including mistakes; never correct anything. Use plain symbols: + - * / = ( ) and x for the unknown. "
                  "Write fractions as a/b. Describe any diagram in one short line starting with 'diagram:'.",
                  "Transcribe the working in this image, one line per step, top to bottom.",
                  llm.obj(lines=llm.arr(llm.STR), final_answer=llm.nullable(llm.STR), diagram=llm.nullable(llm.STR)),
                  images=[png], max_tokens=1500)
    return {"lines": [ln for ln in out.get("lines", []) if ln and not ln.lower().startswith("diagram:")],
            "final_answer": out.get("final_answer"), "diagram": out.get("diagram")}


# --------------------------------------------------------------------------- feeding the learner model

def record(db: DB, student_id: str, pr: P.Problem, result: dict, lang: str = "en") -> dict:
    """Working on a lesson problem is evidence: diagnosis gets the stated steps, mastery gets the outcome."""
    memory.ensure(db)
    misc = [m["id"] for m in result["misconceptions"]]
    final = result["final"]
    correct = result["verdict"] == "correct"
    shaky = result["verdict"] == "right_answer_wrong_working"
    kind = "correct" if (correct or shaky) else ("misconception" if misc else "unexplained")
    ev = Evidence(kind, heard=str(F(final)) if final else None, matches=[m for m in misc if final and F(pr.bugs.get(m, "-1/7919")) == F(final)],
                  reasoning=misc, shaky_reasoning=shaky)
    diag = memory.load_diagnoser(db, student_id)
    diag.update(pr, ev, " | ".join(s["line"] for s in result["steps"]))
    memory.save_diagnoser(db, student_id, diag)
    model = load_model(db, student_id, curriculum.graph())
    sc = 1.0 if correct else 0.0
    ups = model.observe(pr.concept, sc, "numeric", pr.difficulty, today(), weight=0.7 if not shaky else 0.5)
    save_updates(db, student_id, model, ups, "guru_working", sc, final or "")
    if final:
        attempts.record(db, student_id, pr, ev, "working", " | ".join(s["line"] for s in result["steps"]), lang)
    return {"evidence": ev.kind, "shaky": shaky, "misconceptions": misc}
