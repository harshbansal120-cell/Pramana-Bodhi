"""Simulated students who talk to the real lesson engine.

A simulated student holds a set of buggy rules (possibly none), makes arithmetic slips, and is
heard through a noisy speech recogniser that confuses "fifteen" with "fifty". It answers every
question Guru asks through `session.turn`, so the evaluation exercises the same code paths as a
real lesson. Ground truth (which rules the student really holds) is known, which is what makes
the diagnosis measurable.

Used by `eval/guru_benchmark.py` and by the demo-class seeder in the Teacher Studio.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from fractions import Fraction as F

from ..db import DB
from . import misconceptions as M
from . import session as S
from .problems import Problem
from .spoken import CONFUSABLE, EN_TENS, EN_UNITS, HI_NUMBERS

_EN = {v: k for k, v in EN_UNITS.items()} | {v: k for k, v in EN_TENS.items() if k != "fourty"}
_HI = {v: k for k, v in HI_NUMBERS.items()}


def words_en(n: int) -> str:
    if n < 20:
        return _EN[n]
    if n < 100:
        return _EN[n - n % 10] + ("" if n % 10 == 0 else " " + _EN[n % 10])
    if n < 1000:
        rest = n % 100
        return _EN[n // 100] + " hundred" + ("" if rest == 0 else " and " + words_en(rest))
    return str(n)


def say_number(v: F, style: str, rng: random.Random) -> str:
    """Render a value the way a student might say it: digits, English words or Hinglish."""
    def whole(n: int) -> str:
        if n < 0:
            return "minus " + whole(-n)
        if style == "en" and n < 1000:
            return words_en(n)
        if style == "hinglish" and n in _HI and n < 100:
            return _HI[n]
        return str(n)
    if v.denominator == 1:
        return whole(v.numerator)
    if style == "hinglish":
        return f"{whole(v.numerator)} bata {whole(v.denominator)}"
    if style == "en":
        return f"{whole(v.numerator)} by {whole(v.denominator)}"
    return f"{v.numerator}/{v.denominator}"


@dataclass
class SimStudent:
    id: str
    name: str
    bugs: list[str]                     # true misconceptions
    slip: float = 0.08                  # chance of an arithmetic slip on an item
    asr_noise: float = 0.10             # chance the recogniser turns 15 into 50 etc., when such a confusion exists
    bug_use: float = 0.9                # chance of applying a held rule when it applies
    learn_rate: float = 0.5             # remediation multiplies bug_use by this
    style: str = "digits"
    lang: str = "en"
    rng: random.Random = field(default_factory=random.Random)
    used_bug: list[tuple[str, int]] = field(default_factory=list)   # (bug, turn) each time a held rule was applied

    def answer(self, pr: Problem, turn: int) -> tuple[str, float | None, list[str] | None]:
        rng = self.rng
        held = [b for b in self.bugs if b in pr.bugs and F(pr.bugs[b]) != pr.key]
        if held and rng.random() < self.bug_use:
            b = rng.choice(held)
            value = F(pr.bugs[b])
            self.used_bug.append((b, turn))
        elif rng.random() < self.slip:
            k = pr.key
            value = k + 1 if k.denominator == 1 else F(k.numerator + 1, k.denominator)
        else:
            value = pr.key
        text = say_number(value, self.style, rng)
        # the recogniser
        conf, alts = 0.92, None
        heard = value
        if value.denominator == 1 and rng.random() < self.asr_noise:
            for a, b in CONFUSABLE:
                if value in (a, b):
                    heard = F(b if value == a else a)
                    conf, alts = 0.62, [say_number(value, "digits", rng)]
                    break
        if heard != value:
            text = say_number(heard, self.style, rng)
        if rng.random() < 0.15:
            text = "I think it's " + text
        return text, conf, alts

    def remediated(self, mid: str) -> None:
        if mid in self.bugs:
            self.bug_use *= self.learn_rate


def converse(db: DB, st: SimStudent, concept: str, max_turns: int = 24, observer=None) -> list[dict]:
    """Run one lesson. Returns the reply log. `observer(problem, text, phase)` sees every attempt (for baselines)."""
    replies = [S.start(db, st.id, concept=concept, lang=st.lang)]
    for turn in range(max_turns):
        r = replies[-1]
        lesson = S.Lesson(db, st.id)
        phase = lesson.s.get("phase")
        if phase == "done":
            break
        if phase == "conflict":
            pend = lesson.s.get("pending") or {}
            ok = st.rng.random() < 0.75
            ans = F(pend.get("answer", "0"))
            text = ("no" if ans == 0 else say_number(ans, "digits", st.rng)) if ok else "I'm not sure"
            replies.append(S.turn(db, st.id, text))
            continue
        if phase == "confirm":
            # the student repeats what they meant (the true value) clearly
            replies.append(S.turn(db, st.id, getattr(st, "_last_meant", None) or "the first one"))
            continue
        if phase == "explain":
            replies.append(S.turn(db, st.id, "I just worked it out"))
            continue
        pr = lesson.problem
        if pr is None:
            break
        if r.get("move") and r["move"].get("action") == "remediate":
            st.remediated(r["move"]["misconception"])
        text, conf, alts = st.answer(pr, turn)
        st._last_meant = alts[0] if alts else text
        if observer:
            observer(pr, text, phase)
        replies.append(S.turn(db, st.id, text, conf, alts))
    return replies
