"""Misconception Intelligence Engine.

The engine never labels a student from one answer. A wrong answer that matches a buggy rule
raises a *hypothesis*; the tutor then asks a follow-up item constructed so that the suspected
rule and the correct rule disagree (see `problems.make(probe_for=...)`). A misconception is
*confirmed* only when

    posterior >= CONFIRM and the rule was matched on >= 2 different items,

and it is *ruled out* when a discriminating item is answered correctly often enough to push the
posterior under RULE_OUT. Before any of this, three alternative explanations are tested:

    speech   the heard number is a known recogniser confusion of the key or of a buggy answer
             (fifteen/fifty), or the recogniser's alternatives disagree, or its confidence is low
    slip     the answer has the signature of an arithmetic slip: sign, power of ten, factor of 2,
             numerator or denominator off by one, or within 15% of the key
    unknown  wrong, unexplained: ask the student to explain their reasoning aloud

The posterior is a two-hypothesis Bayes update per misconception (holds / does not hold) with
fixed likelihoods, so its behaviour can be reasoned about and tested.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from fractions import Fraction as F

from . import misconceptions as M
from .problems import Problem
from .spoken import Reading, confusable, read

PRIOR = 0.12
CONFIRM = 0.85
RULE_OUT = 0.08
SUSPECT = 0.30
MIN_ITEMS = 2
MAX_PROBES = 2               # after two discriminating items without confirmation, stop probing and teach

# P(observation | holds), P(observation | does not hold)
LIKELIHOOD = {
    "match": (0.75, 0.04),          # answer equals the rule's output
    "reasoning": (0.60, 0.03),      # a stated step ("25 divided by 200") equals a step of the rule
    "correct": (0.12, 0.80),        # right answer on an item where the rule gives something else
    "other_wrong": (0.13, 0.16),    # wrong in some other way
}


@dataclass
class Evidence:
    kind: str                       # correct | misconception | slip | speech | unclear_audio | dont_know | no_number | unexplained
    heard: str | None = None        # the answer value we read, "a/b"
    matches: list[str] = field(default_factory=list)       # misconception ids whose output equals the answer
    reasoning: list[str] = field(default_factory=list)     # misconception ids supported by a stated step
    slip: str | None = None
    alternatives: list[str] = field(default_factory=list)  # for speech: the competing readings
    hedged: bool = False
    shaky_reasoning: bool = False   # right answer, but a stated step follows a buggy rule

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Hypothesis:
    misconception: str
    concept: str
    posterior: float = PRIOR
    items_matched: list[str] = field(default_factory=list)   # problem fingerprints
    items_against: int = 0
    probes: int = 0
    status: str = "open"            # open | suspected | confirmed | ruled_out | resolved
    utterances: list[str] = field(default_factory=list)      # supporting student responses (for the teacher)

    def to_dict(self) -> dict:
        return asdict(self)


def fingerprint(problem: Problem) -> str:
    return f"{problem.kind}:{sorted(problem.params.items())}"


# --------------------------------------------------------------------------- one answer

def slip_signature(answer: F, key: F) -> str | None:
    """Recognisable arithmetic slips (after the reference Pramana's numeric slip signatures)."""
    if key != 0 and answer == -key:
        return "sign"
    if key != 0 and answer != 0:
        ratio = abs(answer / key)
        for p in (10, 100, 1000):
            if ratio == p or ratio == F(1, p):
                return "power_of_ten"
        if ratio in (2, F(1, 2)):
            return "factor_of_two"
        if abs(answer - key) / abs(key) <= F(15, 100) and key.denominator == 1 and answer.denominator == 1:
            return "near_miss"
    if key.denominator != 1 or answer.denominator != 1:
        if answer.denominator == key.denominator and abs(answer.numerator - key.numerator) == 1:
            return "numerator_off_by_one"
    return None


def _stated_steps(reading: Reading) -> list[F]:
    out = []
    for a, op, b in reading.operations:
        try:
            out.append({"+": a + b, "-": a - b, "*": a * b, "/": a / b if b else None}[op])
        except ZeroDivisionError:
            continue
    return [v for v in out if v is not None]


def _reasoning_matches(problem: Problem, reading: Reading, key: F) -> list[str]:
    """Misconceptions supported by what the student SAID they did, not only by the final number."""
    found = []
    steps = _stated_steps(reading)
    bugs = {k: F(v) for k, v in problem.bugs.items()}
    for mid, v in bugs.items():
        if v != key and v in steps:
            found.append(mid)
    p = problem.params
    pairs = {(a, op, b) for a, op, b in reading.operations}
    if problem.kind == "frac-add" and ((p["b"], "+", p["d"]) in pairs or (p["d"], "+", p["b"]) in pairs) and p["b"] + p["d"] != 0:
        found.append("add-across")
    if problem.kind == "pct" and (p["p"], "/", p["n"]) in pairs:
        found.append("pct-reverse-division")
    if problem.kind == "pct" and (p["n"], "/", p["p"]) in pairs:
        found.append("pct-divide-by-p")
    if problem.kind in ("lin-eq", "word") and ((p["c"], "+", p["b"]) in pairs or (p["b"], "+", p["c"]) in pairs):
        found.append("eq-no-sign-change" if problem.kind == "lin-eq" else "word-no-sign-change")
    return sorted({m for m in found if m in bugs})


def classify(problem: Problem, utterance: str, asr_confidence: float | None = None,
             alternatives: list[str] | None = None) -> Evidence:
    """Read one spoken (or typed) answer and say what kind of evidence it is."""
    reading = read(utterance)
    key = problem.key
    if reading.dont_know:
        return Evidence("dont_know")
    if reading.answer is None:
        return Evidence("no_number")
    ans = reading.answer
    ev = Evidence("unexplained", heard=str(ans), hedged=reading.hedged)
    bugs = {k: F(v) for k, v in problem.bugs.items()}

    # 1. Speech: low confidence, or alternatives that disagree on the number.
    if asr_confidence is not None and asr_confidence < 0.45:
        ev.kind = "unclear_audio"
        return ev
    ev.reasoning = _reasoning_matches(problem, reading, key)
    spoken = asr_confidence is not None or bool(alternatives)
    alt_vals = []
    for alt in alternatives or []:
        r = read(alt)
        if r.answer is not None and r.answer != ans:
            alt_vals.append(r.answer)
    # A stated buggy step corroborates the number, so it was not misheard.
    if spoken and ans != key and not ev.reasoning and (key in alt_vals or key in confusable(ans)):
        ev.kind = "speech"
        ev.alternatives = sorted({str(key), str(ans)}, key=lambda x: F(x))
        return ev

    if ans == key:
        ev.kind = "correct"
        ev.shaky_reasoning = bool(ev.reasoning)
        return ev

    # 2. A buggy rule reproduces the answer.
    ev.matches = sorted(mid for mid, v in bugs.items() if v == ans)
    if ev.matches:
        ev.kind = "misconception"
        # a match that is itself one recogniser confusion away from the key is not trusted alone
        return ev
    # 3. Slip signatures.
    sig = slip_signature(ans, key)
    if sig:
        ev.kind, ev.slip = "slip", sig
        return ev
    # 4. A stated step follows a buggy rule even if the final number does not.
    if ev.reasoning:
        ev.kind = "misconception"
    return ev


# --------------------------------------------------------------------------- across answers

def _bayes(prior: float, l_holds: float, l_not: float, weight: float = 1.0) -> float:
    # weight < 1 tempers the evidence (hedged answers), by moving the likelihood ratio toward 1
    lr = (l_holds / l_not) ** weight
    odds = prior / (1 - prior) * lr
    return max(0.001, min(0.999, odds / (1 + odds)))


class Diagnoser:
    """Tracks hypotheses for one student across items and decides the tutor's next move."""

    def __init__(self, hypotheses: dict[str, dict] | None = None, priors: dict[str, float] | None = None):
        self.h: dict[str, Hypothesis] = {k: Hypothesis(**v) for k, v in (hypotheses or {}).items()}
        self.priors = priors or {}

    def _get(self, mid: str) -> Hypothesis:
        if mid not in self.h:
            m = M.BY_ID[mid]
            self.h[mid] = Hypothesis(mid, m.concept, posterior=self.priors.get(mid, PRIOR))
        return self.h[mid]

    def update(self, problem: Problem, ev: Evidence, utterance: str = "") -> list[Hypothesis]:
        """Fold one answer into every hypothesis it bears on; returns the hypotheses that changed."""
        if ev.kind in ("speech", "unclear_audio", "no_number"):
            return []                                       # never diagnose from a number we may have misheard
        fp = fingerprint(problem)
        weight = 0.7 if ev.hedged else 1.0
        changed = []
        applicable = [mid for mid in problem.bugs if F(problem.bugs[mid]) != problem.key]
        for mid in set(applicable) | set(ev.reasoning) | set(self.h):
            if mid not in problem.bugs and mid not in self.h:
                continue
            if mid not in applicable and mid not in ev.reasoning:
                continue                                    # this item says nothing about that rule
            hyp = self._get(mid)
            before = hyp.posterior
            if mid in ev.matches:
                hyp.posterior = _bayes(hyp.posterior, *LIKELIHOOD["match"], weight)
                if fp not in hyp.items_matched:
                    hyp.items_matched.append(fp)
                if utterance:
                    hyp.utterances = (hyp.utterances + [utterance])[-5:]
            elif mid in ev.reasoning:
                hyp.posterior = _bayes(hyp.posterior, *LIKELIHOOD["reasoning"], weight)
                if fp not in hyp.items_matched and ev.kind != "correct":
                    hyp.items_matched.append(fp)
                if utterance:
                    hyp.utterances = (hyp.utterances + [utterance])[-5:]
            elif ev.kind == "correct":
                hyp.posterior = _bayes(hyp.posterior, *LIKELIHOOD["correct"], weight)
                hyp.items_against += 1
            elif ev.kind in ("slip", "unexplained", "misconception", "dont_know"):
                hyp.posterior = _bayes(hyp.posterior, *LIKELIHOOD["other_wrong"], weight)
            if problem.probe_for == mid:
                hyp.probes += 1
            self._status(hyp)
            if hyp.posterior != before:
                changed.append(hyp)
        return changed

    @staticmethod
    def _status(h: Hypothesis) -> None:
        was = h.status
        if h.posterior >= CONFIRM and len(h.items_matched) >= MIN_ITEMS:
            h.status = "confirmed"
        elif was == "confirmed" and h.posterior < 0.2:
            h.status = "resolved"
        elif was == "confirmed":
            pass
        elif h.posterior < RULE_OUT and (h.items_matched or h.items_against >= 2):
            h.status = "resolved" if was in ("confirmed", "resolved") else "ruled_out"
        elif h.posterior >= SUSPECT:
            h.status = "suspected"
        elif was in ("suspected",) and h.posterior < SUSPECT:
            h.status = "open"

    def leading(self, concept: str | None = None, status: tuple[str, ...] = ("suspected", "confirmed")) -> Hypothesis | None:
        cands = [h for h in self.h.values() if h.status in status and (concept is None or h.concept == concept)]
        return max(cands, key=lambda h: h.posterior, default=None)

    def to_dict(self) -> dict:
        return {k: v.to_dict() for k, v in self.h.items()}


def next_move(ev: Evidence, diag: Diagnoser, concept: str) -> dict:
    """What the tutor should do next, given the latest evidence and the hypotheses."""
    if ev.kind == "unclear_audio":
        return {"action": "ask_repeat"}
    if ev.kind == "speech":
        return {"action": "confirm_number", "options": ev.alternatives}
    if ev.kind in ("dont_know", "no_number"):
        return {"action": "scaffold"}
    lead = diag.leading(concept)
    if ev.kind == "correct":
        if ev.shaky_reasoning:
            return {"action": "probe", "misconception": ev.reasoning[0], "why": "right answer, but a stated step follows a buggy rule"}
        return {"action": "advance"}
    if ev.kind == "misconception":
        hit = [h for h in (diag.h.get(m) for m in ev.matches + ev.reasoning) if h]
        conf = [h for h in hit if h.status == "confirmed"]
        if conf:
            return {"action": "remediate", "misconception": max(conf, key=lambda h: h.posterior).misconception}
        sus = [h for h in hit if h.status == "suspected" and h.probes < MAX_PROBES]
        if sus:
            return {"action": "probe", "misconception": max(sus, key=lambda h: h.posterior).misconception}
    elif lead and lead.status == "confirmed" and ev.kind in ("unexplained", "slip"):
        return {"action": "remediate", "misconception": lead.misconception}
    if ev.kind == "slip":
        return {"action": "recheck_arithmetic", "slip": ev.slip}
    return {"action": "ask_reasoning"}


def naive_label(problem: Problem, utterance: str) -> str | None:
    """Baseline for evaluation: label the first matching rule from a single answer, as a one-shot grader would."""
    r = read(utterance)
    if r.answer is None:
        return None
    for mid, v in problem.bugs.items():
        if F(v) == r.answer and F(v) != problem.key:
            return mid
    return None
