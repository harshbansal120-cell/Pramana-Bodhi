"""The Socratic voice lesson.

One lesson is a small state machine stored per student. Each student turn is either a request
(repeat, simpler, "use a cricket example", hint, why, switch language, new topic, stop) or an
attempt at the open question. Attempts go through `diagnosis.classify`, update the hypotheses
and the learner model, and the next move is chosen by `diagnosis.next_move`:

    advance            right answer: praise, sometimes ask "how did you get it?", then the next item
    probe              suspected misconception: reflect the step back, ask a cognitive-conflict
                       question, then a discriminating item on which the rule and the truth differ
    remediate          confirmed: explain the rule on the student's own numbers, then a simpler re-check
    recheck_arithmetic slip: "your method looks right, check this step", same item again
    confirm_number     possible mishearing: "did you say fifteen or fifty?"
    ask_reasoning      unexplained wrong answer: "walk me through how you got it"
    scaffold           "I don't know": a hint, then the worked solution and an easier item

Phases: answer | explain | conflict | probe | recheck | confirm | revisit | done
"""
from __future__ import annotations

import random
import re
from fractions import Fraction as F

from .. import llm
from ..db import DB
from ..service import load_model, save_updates, today
from . import attempts, contexts, curriculum, interventions, lingua, memory, misconceptions as M, problems as P, radar, teach, transfer
from .diagnosis import Diagnoser, Evidence, classify, next_move
from .grounding import lanes, passage
from .spoken import fmt, read

CHECK_WEIGHT = {"correct": 1.0, "misconception": 1.0, "unexplained": 0.8, "slip": 0.35, "dont_know": 0.5}

T = {  # phrasebook: key -> (English, Hinglish)
    "hello": ("Namaste {name}! Let's learn {concept} together.", "Namaste {name}! Chalo saath mein {concept} seekhte hain."),
    "try": ("Try this one: ", "Yeh try karo: "),
    "correct": ("Correct! ", "Bilkul sahi! "),
    "correct_more": ("Well done, that's right. ", "Shabaash, sahi jawab. "),
    "how": ("How did you get that? Tell me your steps.", "Yeh kaise nikala? Apne steps batao."),
    "nice_reason": ("Good reasoning. ", "Badhiya soch. "),
    "ok_next": ("Okay. ", "Theek hai. "),
    "interesting": ("Interesting! ", "Dilchasp! "),
    "you_got": ("You said {heard}. ", "Aapne {heard} kaha. "),
    "walk": ("You said {heard}. Walk me through how you got it, step by step.", "Aapne {heard} kaha. Step by step batao, kaise nikala?"),
    "slip": ("Your method looks right. Check your arithmetic: {hint} Try once more.", "Tareeka sahi lag raha hai. Hisaab dobara dekho: {hint} Ek baar aur try karo."),
    "confirm": ("I want to be sure I heard you correctly. Did you say {a} or {b}?", "Main pakka karna chahta hoon. Aapne {a} kaha ya {b}?"),
    "repeat_audio": ("Sorry, I didn't catch that clearly. Could you say the number again?", "Maaf karna, theek se sunai nahi diya. Number phir se bolo?"),
    "hint": ("Hint: {hint}", "Hint: {hint}"),
    "solution": ("Here is how it works: {sol}", "Aise hota hai: {sol}"),
    "another": ("Let's try another example.", "Chalo ek aur udaharan karte hain."),
    "simpler": ("Let's make it simpler.", "Chalo isse aasaan banaate hain."),
    "context": ("Here it is with a {ctx} example.", "Yeh raha {ctx} wala udaharan."),
    "not_misc": ("Your mistake was not about {concept} itself; you {belief_short}. ", "Aapki galti {concept} na samajhne ki nahi thi; aapne {belief_short}. "),
    "fixed": ("You have fixed it. ", "Aapne ise theek kar liya. "),
    "improved": ("Your understanding has improved. ", "Aapki samajh behtar hui hai. "),
    "mastered": ("You have mastered {concept}! Next we can try {next}.", "Aapne {concept} seekh liya! Aage {next} try kar sakte hain."),
    "mastered_end": ("You have mastered {concept}!", "Aapne {concept} seekh liya!"),
    "revisit": ("Before we continue with {concept}, let's quickly revisit {prev}, which we practised earlier.",
                "{concept} se pehle, chalo jaldi se {prev} dohra lete hain, jo humne pehle practice kiya tha."),
    "revisit_ok": ("Good, {prev} is solid. Now back to {concept}.", "Accha, {prev} pakka hai. Ab wapas {concept} par."),
    "why": ("Good question. {why}", "Accha sawaal. {why}"),
    "bye": ("Great work today. I'll remember where we stopped.", "Aaj bahut accha kaam kiya. Main yaad rakhunga hum kahan ruke."),
    "still": ("This one is still tricky, and that is normal. I've let your teacher know so you can practise it together. ",
              "Yeh abhi bhi thoda mushkil hai, aur yeh normal hai. Maine aapke teacher ko bata diya hai taaki saath mein practice karein. "),
    "conflict_wrong": ("Let's look at it together. ", "Chalo saath mein dekhte hain. "),
    "dont_worry": ("No problem, let's work it out. ", "Koi baat nahi, saath mein nikaalte hain. "),
    "back_to": ("Now, back to our question: ", "Ab wapas apne sawaal par: "),
    "clarify": ("Sorry, I didn't quite get that. Could you say it again?", "Maaf karna, theek se samajh nahi aaya. Ek baar phir bolo?"),
    "progress": ("You have practised {n} topics. Your strongest is {best} at {bp}%, and {weak} needs the most work at {wp}%.",
                 "Aapne {n} topics practice kiye hain. Sabse pakka {best} hai, {bp}%, aur {weak} par sabse zyada mehnat chahiye, {wp}%."),
    "revisit_days": ("You learned {prev} {ago}. Before we start {concept}, let's check whether you still remember it.",
                     "Aapne {prev} {ago} seekha tha. {concept} shuru karne se pehle, dekhte hain ki abhi bhi yaad hai ya nahi."),
    "transfer": ("You've got the hang of {concept}. One more, in a completely different setting: ",
                 "{concept} aapko aa gaya. Ek aur, bilkul alag jagah par: "),
    "transfer_ok": ("It works in a new setting too, so this is real understanding. ", "Nayi jagah par bhi chal gaya, yeh asli samajh hai. "),
    "retry_mistake": ("{invite} ", "{invite} "),
    "your_turn": ("Your turn: ", "Ab tumhari baari: "),
    "how_sure": (" Before you answer: are you sure, somewhat sure, or guessing?", " Jawab se pehle batao: pakka, thoda pakka, ya tukka?"),
    "teachback": ("Before we move on: ", "Aage badhne se pehle: "),
    "teachback_ok": ("Wonderful, you really understand it. ", "Bahut badhiya, tumhe sach mein samajh aa gaya. "),
    "teachback_partly": ("Good effort. ", "Achhi koshish. "),
    "lang_switched": ("Switching language. We are still on {concept}: ", "Bhasha badal rahe hain. Hum abhi bhi {concept} par hain: "),
    "progress_none": ("We haven't practised anything yet. Tell me what you'd like to learn.",
                      "Abhi tak humne kuch practice nahi kiya. Batao kya seekhna hai?"),
}

# Fallback understanding only: with an LLM configured, `pramana.agent.brain` decides what a turn means and
# calls `Lesson.act` directly, so none of these word lists limit what a student can say.
INTENTS = [
    ("stop", ["stop", "bye", "band karo", "bas karo", "that's all", "khatam", "बंद करो", "बस करो", "खत्म"]),
    ("repeat", ["repeat", "say again", "say that again", "phir se bolo", "fir se bolo", "dobara bolo", "kya bola", "what did you say",
                "once more please", "फिर से", "दोबारा", "रिपीट", "क्या बोला"]),
    ("simpler", ["simpler", "simple", "easier", "easy one", "aasaan", "asaan", "samajh nahi aaya", "didn't understand", "did not understand",
                 "confused", "too hard", "आसान", "समझ नहीं", "मुश्किल"]),
    ("hint", ["hint", "clue", "help me", "madad", "help", "हिंट", "मदद"]),
    ("why", ["why", "kyun", "kyon", "kyu ", "how come", "क्यों", "क्यूं"]),
    ("lang_hi", ["in hindi", "hindi mein", "hinglish mein", "in hinglish", "हिंदी में"]),
    ("lang_en", ["in english", "english mein", "english please", "इंग्लिश में"]),
]
EXPLAIN_WORDS = ["example", "explain", "udaharan", "samjhao", "samjha", "using", "with a", "teach", "sikhao", "padhao", "batao",
                 "सिखाओ", "समझाओ", "समझा", "समझो", "पढ़ाओ", "बताओ", "सीखना", "सिखा", "उदाहरण", "seekhna", "sikhna"]


def _t(key: str, lang: str, **kw) -> str:
    en, hi = T[key]
    return (hi if lang in ("hi", "hinglish") else en).format(**kw)


def _name(cid: str) -> str:
    return curriculum.BY_ID[cid]["name"].lower()


def _key(student_id: str) -> str:
    return f"guru:session:{student_id}"


def _intent(text: str) -> tuple[str | None, str | None]:
    low = f" {text.lower().strip()} "
    reading = read(text)
    has_number = reading.answer is not None
    ctx = contexts.detect_context(low)
    if ctx and any(w in low for w in EXPLAIN_WORDS):
        return "context", ctx
    topic = curriculum.match_topic(low)
    if topic and any(w in low for w in EXPLAIN_WORDS + ["learn", "seekh", "padh", "सीख", "पढ़"]) and not has_number:
        return "topic", topic
    for name, words in INTENTS:
        if any(f" {w} " in low or (len(w) > 6 and w in low) for w in words):
            if has_number and name in ("hint", "why", "simpler", "repeat"):
                continue                     # "help... I got 50" is an answer
            return name, None
    return None, None


# --------------------------------------------------------------------------- number-lock

NUM = re.compile(r"\d+(?:\.\d+)?(?:/\d+)?")


def number_lock(original: str, rewritten: str) -> bool:
    """A rewording may change words but never numbers: the multiset of numbers must be identical."""
    return sorted(NUM.findall(original)) == sorted(NUM.findall(rewritten))


def _leaks(text: str, problem: P.Problem) -> bool:
    """True if an explanation states the open question's answer (and that number is not already in the question)."""
    key = fmt(problem.key).lstrip("-")
    return key in NUM.findall(text or "") and key not in NUM.findall(problem.text)


def polish(text: str, lang: str) -> str:
    """Optional LLM rewording for warmth; accepted only if it passes the number-lock check."""
    import os

    if os.getenv("PRAMANA_GURU_POLISH") != "1" or not llm.available("bulk"):
        return text
    try:
        out = llm.ask("bulk", "You are a warm maths teacher for Indian school children. Reword the message to sound natural "
                      "when spoken aloud. Keep every number, fraction and symbol exactly as written. Do not add facts.",
                      f"Language: {'Hinglish' if lang in ('hi', 'hinglish') else 'simple Indian English'}\n\nMessage:\n{text}",
                      llm.obj(text=llm.STR), max_tokens=600, cache=True)["text"]
    except Exception:
        return text
    return out if number_lock(text, out) else text


# --------------------------------------------------------------------------- the lesson

class Lesson:
    def __init__(self, db: DB, student_id: str):
        memory.ensure(db)
        self.db = db
        self.student = db.one("SELECT * FROM students WHERE id=?", (student_id,))
        if not self.student:
            raise KeyError(student_id)
        self.sid = student_id
        self.graph = curriculum.graph()
        self.model = load_model(db, student_id, self.graph)
        self.t = today()
        self.diag: Diagnoser = memory.load_diagnoser(db, student_id)
        self.s: dict = db.get_kv(_key(student_id)) or {}
        self.updates: list[dict] = []
        self.rng = random.Random(f"{student_id}:{self.s.get('turns', 0)}:{len(self.s.get('asked', []))}")

    # ---- helpers
    @property
    def lang(self) -> str:
        return self.s.get("lang") or (self.student.get("language") if self.student.get("language") in ("en", "hi", "hinglish") else "en")

    @property
    def display_lang(self) -> str:
        own = self.student.get("language")
        return self.s.get("display_lang") or (own if own in lingua.LANGS and own not in ("en", "hinglish", "hi") else None) or self.lang

    @property
    def problem(self) -> P.Problem | None:
        return P.Problem.from_dict(self.s["problem"]) if self.s.get("problem") else None

    def _set_problem(self, pr: P.Problem) -> None:
        self.s["problem"] = pr.to_dict()
        self.s["attempt"] = 0
        asked = self.s.setdefault("asked", [])
        asked.append(pr.params)
        self.s["asked"] = asked[-30:]

    def _new_problem(self, concept: str, difficulty: int | None = None, probe_for: str | None = None,
                     context: str | None = None) -> P.Problem:
        if difficulty is None:
            difficulty = self.model.pick_difficulty(concept, "numeric", self.t)
        ctx = context or self.s.get("context") or "neutral"
        try:
            pr = P.make(concept, difficulty, ctx, self.lang, self.rng, probe_for=probe_for, avoid=self.s.get("asked"))
        except RuntimeError:
            pr = P.make(concept, difficulty, ctx, self.lang, self.rng, avoid=self.s.get("asked"))
        self._set_problem(pr)
        return pr

    def _observe(self, concept: str, ev: Evidence, difficulty: int, weight_scale: float = 1.0, learn: bool = True) -> None:
        if ev.kind not in CHECK_WEIGHT:
            return
        score = 1.0 if ev.kind == "correct" else 0.0
        w = CHECK_WEIGHT[ev.kind] * weight_scale * (0.7 if ev.shaky_reasoning else 1.0)
        ups = self.model.observe(concept, score, "numeric", difficulty, self.t, weight=w, learn=learn)
        self.updates += _named(save_updates(self.db, self.sid, self.model, ups, f"guru_{ev.kind}", score, ev.heard or ""))

    def _mastery(self) -> list[dict]:
        return [{"concept_id": c, "name": curriculum.BY_ID[c]["name"], "topic": curriculum.BY_ID[c]["topic"],
                 "mastery": round(self.model.p_now(c, self.t), 3), "attempts": self.model.s[c].n,
                 "readiness": round(self.model.readiness(c, self.t), 3)} for c in self.graph.ids]

    def _reply(self, say: str, lane_list: list[dict] | None = None, ev: Evidence | None = None, move: dict | None = None,
               extra: dict | None = None) -> dict:
        say = polish(say, self.lang)
        source_say = say
        shown = self.display_lang
        tr = None
        if shown not in ("en", "hinglish"):
            tr = lingua.translate(say, shown, self.s.get("terms", "en"))
            say = tr["text"]
            if tr["translated"] and lane_list:
                lane_list = [dict(lane, text=lingua.translate(lane["text"], shown, self.s.get("terms", "en"))["text"]) for lane in lane_list]
        self.s["turns"] = self.s.get("turns", 0) + 1
        self.s["last_say"] = say
        self.db.set_kv(_key(self.sid), self.s)
        memory.save_diagnoser(self.db, self.sid, self.diag)
        pr = self.problem
        concept = self.s.get("concept")
        memory.log_turn(self.db, self.sid, "guru", say, concept, self.s.get("phase", ""),
                        {"move": move, "evidence": ev.to_dict() if ev else None})
        active = [h.to_dict() for h in self.diag.h.values() if h.status in ("suspected", "confirmed")
                  or (h.status in ("ruled_out", "resolved") and h.items_matched)]
        for h in active:
            m = M.BY_ID[h["misconception"]]
            h.update(name=m.name, belief=m.belief, category=m.category)
        return {
            "say": say, "lanes": lane_list or [{"lane": "question", "text": say, "label": ""}],
            "phase": self.s.get("phase"), "concept": concept, "concept_name": curriculum.BY_ID[concept]["name"] if concept else None,
            "lang": self.lang, "context": self.s.get("context", "neutral"),
            "problem": {"text": pr.text, "difficulty": pr.difficulty, "context": pr.context, "probe_for": pr.probe_for} if pr else None,
            "evidence": ev.to_dict() if ev else None, "move": move, "hypotheses": active,
            "mastery_updates": self.updates, "mastery": self._mastery(),
            "display_lang": shown, "tts_lang": lingua.TTS.get(shown if (tr is None or tr["translated"]) else self.lang, "en-IN"),
            "say_source": source_say if source_say != say else None, "translation": tr,
            "glossary": lingua.glossary_for(source_say, shown if shown != "en" else "hinglish"),
            "lang_trail": self.s.get("lang_trail", [])[-6:], "trial_result": self.s.pop("trial_result", None), **(extra or {}),
        }

    # ---- entry points
    def start(self, text: str | None = None, concept: str | None = None, lang: str | None = None, context: str | None = None) -> dict:
        if text:
            memory.log_turn(self.db, self.sid, "student", text, None, "start")
        if lang:
            self.s["lang"] = lang
        if text and re.search(r"[ऀ-ॿ]|samjhao|mujhe|sikhao|padhao|batao", text.lower()) and not lang:
            self.s["lang"] = "hinglish"
        concept = concept or (curriculum.match_topic(text) if text else None)
        if not concept:
            cands = [c for c in self.graph.ids if c != "m-arith"]
            concept = self.model.select(cands, self.t)
        self.s.update(concept=concept, context=context or (contexts.detect_context(text) if text else None) or self.s.get("context") or "neutral",
                      streak=0, asked=self.s.get("asked", []), return_to=None, pending=None)
        rv = memory.revisit_candidate(self.db, self.sid, concept, self.model, self.t)
        if rv and not self.s.get("revisited", {}).get(concept):
            self.s.setdefault("revisited", {})[concept] = True
            self.s["return_to"] = concept
            self.s["concept"] = rv["concept"]
            self.s["phase"] = "revisit"
            pr = self._new_problem(rv["concept"], 1, probe_for=rv.get("misconception"))
            since = rv.get("days_since")
            line = (_t("revisit_days", self.lang, concept=_name(concept), prev=_name(rv["concept"]), ago=radar.ago(since, self.lang))
                    if since is not None and since >= 1 and not rv.get("misconception") else
                    _t("revisit", self.lang, concept=_name(concept), prev=_name(rv["concept"])))
            say = _t("hello", self.lang, name=self.student["name"], concept=_name(concept)) + " " + line + " " + _t("try", self.lang) + pr.text
            return self._reply(say, lanes(None, None, say, self.lang), extra={"revisit": rv})
        return self._intro(greet=True)

    def _intro(self, greet: bool = False, simpler: bool = False) -> dict:
        concept = self.s["concept"]
        info = curriculum.BY_ID[concept]
        ctx = self.s.get("context", "neutral")
        book = passage(self.db, concept)
        analogy = contexts.analogy(concept, ctx, self.lang)
        explain = info["summary"] if self.lang == "en" and not analogy else None
        illustrative = " ".join(x for x in (analogy, explain) if x)
        card = self._card(concept)
        pr = self._new_problem(concept, 1 if simpler else None)
        self.s["phase"] = "answer"
        head = _t("hello", self.lang, name=self.student["name"], concept=_name(concept)) + " " if greet else ""
        question = _t("try", self.lang) + pr.text
        parts = [head]
        if book:
            parts.append(("From your textbook: " if self.lang == "en" else "Aapki kitaab kehti hai: ") + book["quote"])
        taught = teach.spoken_summary(card) if card else ""
        parts += [illustrative, taught, question]
        say = " ".join(p for p in parts if p).strip()
        lane_list = lanes(book, " ".join(x for x in (illustrative, taught) if x) or None, question, self.lang)
        return self._reply(say, lane_list, extra={"textbook": bool(book), "teach": card})

    def _card(self, concept: str) -> dict | None:
        """An explanation for this student: their best style, their setting, and any misconception they hold now."""
        try:
            open_m = self.diag.leading(concept)
            style = interventions.preferred(self.db, self.sid)
            return teach.creative(concept, self.lang, self.s.get("context") or "neutral",
                                  interventions.STYLES.get(style, {}).get("modality") if style else None,
                                  open_m.misconception if open_m else None, seed=self.s.get("turns", 0))
        except Exception:
            return None

    def explain(self, grade: int | None = None) -> dict:
        """'Phir se samjhao', 'I still don't get it': each time, a DIFFERENT approach (analogy -> picture -> worked example
        with guided practice -> hands-on experiment), and the next unseen question measures which one actually helped."""
        concept = self.s.get("concept")
        if not concept:
            return self._reply(_t("progress_none", self.lang))
        chain = self.s.setdefault("explain_chain", {})
        n = chain.get(concept, 0)
        chain[concept] = n + 1
        approach = ["analogy", "visual", "procedural"][n % 3]
        lang = self.lang
        if grade:
            from ..core import materials
            card = materials.at_level(concept, int(grade), lang, self.s.get("context") or "kitchen", seed=self.s.get("turns", 0))
        else:
            card = self._card(concept)
        extra = {"teach": card, "approach": approach}
        trigger = self.problem
        if approach == "analogy":
            ctx = [c for c in ("market", "cricket", "kitchen", "farm") if c != self.s.get("context")][n % 3]
            said = (contexts.analogy(concept, ctx, lang) or "") + " " + (teach.spoken_summary(card, 2) if card else "")
        elif approach == "visual":
            said = ("Dekho, tasveer se: " if lang != "en" else "Let me show you instead: ") + (teach.spoken_summary(card, 4) if card else "")
            demo = P.Problem.from_dict(card["demo"]) if card and card.get("demo") else None
            extra["visual"] = interventions.visual(demo) if demo else None
        else:
            demo = P.make(concept, 1, "neutral", lang, self.rng)
            said = ("Ek hal kiya hua udaharan: " if lang != "en" else "Here is a worked example: ") + demo.text + " " + P.solution(demo, lang)
        if n >= 2:                                         # words were not enough: an interactive experiment
            from . import experiments
            extra["experiment"] = experiments.create(self.db, self.sid, concept=concept, lang=lang)
        pr = self._new_problem(concept, 1)
        self.s["phase"] = "answer"
        if trigger:
            extra.update(self._trial({"analogy": "analogy", "visual": "visual", "procedural": "procedural"}[approach], trigger, pr))
        q = (" Ab saath mein: " if lang != "en" else " Now together: ") + pr.text if approach == "procedural" else " " + _t("your_turn", lang) + pr.text
        return self._reply(said.strip() + q, [{"lane": "illustrative", "text": said.strip(), "label": "Guru explains" if lang == "en" else "Guru samjhaate hain"},
                                               {"lane": "question", "text": q.strip(), "label": ""}],
                           move={"action": "explain", "approach": approach}, extra=extra)

    def teach_back(self) -> dict:
        """'Let me explain it': the student explains the current concept in their own words."""
        from ..core import teachback as TB
        concept = self.s.get("concept")
        if not concept or concept not in TB.IDEAS:
            return self._reply(_t("progress_none", self.lang))
        self.s["phase"] = "teachback"
        self.s["after_teachback"] = "stay"
        return self._reply(TB.prompt(concept, self.lang), move={"action": "teach_back"})

    def _on_teachback(self, text: str) -> dict:
        from ..core import teachback as TB
        concept = self.s["concept"]
        lang = self.lang
        r = TB.evaluate(self.db, self.sid, concept, text, lang=lang)
        head = (_t("teachback_ok", lang) if r["understands"] == "yes" else _t("teachback_partly", lang)) + r["feedback"] + " "
        stay = self.s.pop("after_teachback", None) == "stay"
        self.s["phase"] = "answer"
        if stay or r["understands"] == "not yet":
            pr = self._new_problem(concept, 2)
            q = _t("try", lang) + pr.text
            return self._reply(head + q, move={"action": "teach_back_result", "score": r["score"]}, extra={"teachback": r})
        reply = self._next_item(head, None, {"action": "teach_back_result", "score": r["score"]})
        reply["teachback"] = r
        return reply

    def turn(self, text: str, asr_confidence: float | None = None, alternatives: list[str] | None = None) -> dict:
        if not self.s.get("concept"):
            return self.start(text)
        memory.log_turn(self.db, self.sid, "student", text, self.s.get("concept"), self.s.get("phase", ""),
                        {"asr_confidence": asr_confidence, "alternatives": alternatives})
        intent, arg = _intent(text)
        if intent:
            return self._handle_intent(intent, arg, text)
        phase = self.s.get("phase", "answer")
        if phase == "done":
            return self.start(text)
        if phase == "conflict":
            return self._on_conflict(text)
        if phase == "confirm":
            return self._on_confirm(text)
        if phase == "explain":
            return self._on_explain(text)
        if phase == "teachback":
            return self._on_teachback(text)
        return self._on_attempt(text, asr_confidence, alternatives)

    # ---- structured entry point for the voice agent
    def act(self, action: str, args: dict | None, text: str, asr_confidence: float | None = None,
            alternatives: list[str] | None = None) -> dict:
        """Carry out one understood turn. `action` comes from `pramana.agent.brain` (an LLM, or the rules
        fallback), so the lesson no longer depends on fixed phrases. What is *checked* never moves to the
        model: answers still go through `classify`, keys are still computed, and an LLM explanation is
        refused if it would give away the open question's answer.
        """
        args = args or {}
        if args.get("language") and action in ("start_topic", "set_language"):
            self.s["lang"] = "en" if args["language"] == "en" else "hinglish"
        elif args.get("reply_language") and not self.s.get("concept"):
            self.s["lang"] = "en" if args["reply_language"] == "en" else "hinglish"
        meta = {"asr_confidence": asr_confidence, "alternatives": alternatives, "action": action}
        if action == "start_topic":
            memory.log_turn(self.db, self.sid, "student", text, self.s.get("concept"), self.s.get("phase", ""), meta)
            return self.start(None, concept=args.get("concept"), context=args.get("context"))
        if not self.s.get("concept") and action in ("answer", "simpler", "hint", "why", "example", "show_solution",
                                                     "dont_know", "set_language"):
            memory.log_turn(self.db, self.sid, "student", text, None, "start", meta)
            return self.start(None, concept=args.get("concept"), context=args.get("context"))
        memory.log_turn(self.db, self.sid, "student", text, self.s.get("concept"), self.s.get("phase", ""), meta)
        self.s["last_attempt_text"] = text
        pr = self.problem
        if action == "answer":
            phase = self.s.get("phase", "answer")
            if phase == "done" or not pr:
                return self.start(None, concept=args.get("concept"))
            answer_text = text
            if read(text).answer is None and args.get("answer_text") and read(args["answer_text"]).answer is not None:
                answer_text = args["answer_text"]          # e.g. Devanagari number words the reader does not know
                self.s["last_attempt_text"] = answer_text
            if phase == "conflict":
                return self._on_conflict(answer_text)
            if phase == "confirm":
                return self._on_confirm(answer_text)
            if phase == "explain":
                return self._on_explain(answer_text)
            if phase == "teachback":
                return self._on_teachback(text)
            return self._on_attempt(answer_text, asr_confidence, alternatives)
        if action in ("repeat", "simpler", "hint", "why", "stop") and self.s.get("concept"):
            return self._handle_intent(action, None, text)
        if action == "example":
            ctx = args.get("context")
            if ctx not in contexts.CONTEXTS or ctx == "neutral":
                ctx = next(c for c in ("cricket", "market", "kitchen", "farm") if c != self.s.get("context"))
            return self._handle_intent("context", ctx, text)
        if action == "set_language":
            if args.get("language") in lingua.LANGS and args["language"] not in ("en", "hinglish"):
                return self.set_language(args["language"], args.get("terms"))
            return self._handle_intent("lang_en" if self.lang == "en" else "lang_hi", None, text)
        if action == "show_solution" and pr:
            return self._show_and_move_on(Evidence("dont_know"), {"action": "show_solution", "why": "the student asked for the solution"})
        if action == "dont_know" and pr:
            return self._on_attempt("I don't know", None, None, forced=True)
        if action == "progress":
            return self._progress()
        if action == "explain":
            return self.explain(args.get("grade"))
        if action == "teach_back":
            return self.teach_back()
        if action == "doubt":
            return self._aside(args.get("say") or "", kind="doubt")
        return self._aside(args.get("say") or "", kind=action, navigate=args.get("view"))

    def set_language(self, display: str, terms: str | None = None) -> dict:
        """Switch language mid-lesson. Concept, open problem, key and diagnosis stay exactly as they were."""
        if display not in lingua.LANGS:
            raise KeyError(display)
        self.s["display_lang"] = display
        self.s["lang"] = lingua.engine_lang(display)
        if terms in ("en", "native"):
            self.s["terms"] = terms
        pr = self.problem
        trail = self.s.setdefault("lang_trail", [])
        trail.append({"lang": display, "turn": self.s.get("turns", 0), "concept": self.s.get("concept"),
                      "problem_kept": bool(pr), "terms": self.s.get("terms", "en")})
        self.s["lang_trail"] = trail[-12:]
        if pr and self.s.get("concept"):
            kept = pr.answer
            self.s["problem"] = P.retell(pr, pr.context, self.lang).to_dict()
            say = _t("lang_switched", self.lang, concept=_name(self.s["concept"])) + self.problem.text
            return self._reply(say, move={"action": "set_language"},
                               extra={"preserved": {"concept": self.s["concept"], "answer_unchanged": self.problem.answer == kept,
                                                    "phase": self.s.get("phase")}})
        if self.s.get("concept"):
            return self._intro()
        return self._reply(_t("progress_none", self.lang), move={"action": "set_language"})

    def retry_misconception(self, mid: str, invite: str) -> dict:
        """'Three weeks ago you believed ... Let's see how you solve it now': a discriminating item for that rule."""
        m = M.BY_ID[mid]
        self.s.update(concept=m.concept, streak=0, return_to=None, pending=None, phase="probe")
        self.s["context"] = self.s.get("context") or "neutral"
        pr = self._new_problem(m.concept, 2, probe_for=mid)
        say = _t("retry_mistake", self.lang, invite=invite) + _t("try", self.lang) + pr.text
        return self._reply(say, move={"action": "retry_mistake", "misconception": mid})

    def _open_question(self) -> str:
        pr = self.problem
        if not pr or self.s.get("phase") == "done":
            return ""
        if self.s.get("phase") in ("conflict", "confirm", "explain"):
            return self.s.get("last_say") or pr.text
        return _t("back_to", self.lang) + pr.text

    def _aside(self, say: str, kind: str, navigate: str | None = None) -> dict:
        """A doubt, a bit of conversation or a clarifying question, then back to the open question."""
        lang = self.lang
        pr = self.problem
        if kind == "doubt" and pr and _leaks(say, pr):
            say = _t("hint", lang, hint=P.hint(pr, lang))     # never hand over the answer to the open question
        if not say:
            say = {"clarify": _t("clarify", lang), "stop": _t("bye", lang)}.get(kind, "")
        back = self._open_question() if kind not in ("navigate", "stop") else ""
        full = " ".join(x for x in (say, back) if x).strip() or _t("clarify", lang)
        label = {"doubt": "Guru explains" if lang == "en" else "Guru samjhaate hain"}.get(kind)
        lane_list = ([{"lane": "illustrative", "text": say, "label": label}] if label and say else
                     [{"lane": "question", "text": say, "label": ""}] if say else [])
        if back:
            lane_list.append({"lane": "question", "text": back, "label": "Guru ka sawaal" if lang != "en" else "Guru asks"})
        return self._reply(full, lane_list or None, move={"action": kind}, extra={"navigate": navigate} if navigate else None)

    def _progress(self) -> dict:
        lang = self.lang
        tried = [(c, self.model.p_now(c, self.t)) for c in self.graph.ids if self.model.s[c].n > 0]
        if not tried:
            say = _t("progress_none", lang)
        else:
            best = max(tried, key=lambda x: x[1])
            weak = min(tried, key=lambda x: x[1])
            say = _t("progress", lang, n=len(tried), best=_name(best[0]), bp=round(best[1] * 100),
                     weak=_name(weak[0]), wp=round(weak[1] * 100))
        back = self._open_question()
        return self._reply(" ".join(x for x in (say, back) if x), move={"action": "progress"}, extra={"navigate": "mastery"})

    # ---- requests
    def _handle_intent(self, intent: str, arg: str | None, text: str) -> dict:
        lang = self.lang
        pr = self.problem
        if intent == "stop":
            self.s["phase"] = "done"
            return self._reply(_t("bye", lang))
        if intent == "repeat":
            return self._reply(self.s.get("last_say") or (pr.text if pr else ""), extra={"repeat": True})
        if intent in ("lang_hi", "lang_en"):
            self.s["lang"] = "hinglish" if intent == "lang_hi" else "en"
            if pr:
                self._set_problem(P.retell(pr, pr.context, self.lang))
                return self._reply(_t("try", self.lang) + self.problem.text)
            return self._intro()
        if intent == "topic":
            return self.start(text, concept=arg)
        if intent == "context":
            self.s["context"] = arg
            concept = self.s["concept"]
            analogy = contexts.analogy(concept, arg, lang) or ""
            if pr:
                new = P.retell(pr, arg, lang)
                if new.context != arg:          # no story of that kind for this problem type: new problem in that context
                    new = self._new_problem(concept, pr.difficulty, pr.probe_for, arg)
                else:
                    self.s["problem"] = new.to_dict()
                q = _t("try", lang) + new.text
                say = " ".join(x for x in (_t("context", lang, ctx=contexts.CONTEXTS[arg]["label"].lower()), analogy, q) if x)
                return self._reply(say, lanes(None, analogy or None, q, lang))
            return self._intro()
        if intent == "simpler":
            self.s["phase"] = "answer"
            return self._simpler()
        if intent == "hint" and pr:
            return self._reply(_t("hint", lang, hint=P.hint(pr, lang)))
        if intent == "why":
            concept = self.s["concept"]
            why = contexts.analogy(concept, self.s.get("context", "neutral"), lang) or curriculum.BY_ID[concept]["summary"]
            q = (" " + _t("try", lang) + pr.text) if pr else ""
            return self._reply(_t("why", lang, why=why) + q, lanes(passage(self.db, concept), why, q.strip() or None, lang))
        return self._reply(pr.text if pr else _t("bye", lang))

    def _simpler(self) -> dict:
        concept = self.s["concept"]
        asked = self.s.setdefault("simpler_n", {})
        n = asked.get(concept, 0)
        asked[concept] = n + 1
        if n >= 1:
            # the easier version of the same explanation did not help: change the teaching approach (picture, then a
            # worked example with guided practice, then a hands-on experiment) instead of repeating the same words
            chain = self.s.setdefault("explain_chain", {})
            chain[concept] = max(chain.get(concept, 0), 1)       # the analogy was already used by the first "simpler"
            out = self.explain()
            lead = "Chalo, is baar alag tarike se samajhte hain. " if self.lang != "en" else "Let's try a different way this time. "
            out["say"] = lead + out["say"]
            return out
        card = self._card(concept)
        pr = self._new_problem(concept, 1)
        analogy = contexts.analogy(concept, self.s.get("context", "neutral"), self.lang) or ""
        taught = teach.spoken_summary(card) if card else ""
        q = _t("try", self.lang) + pr.text
        say = " ".join(x for x in (_t("simpler", self.lang), analogy, taught, q) if x)
        return self._reply(say, lanes(None, " ".join(x for x in (analogy, taught) if x) or None, q, self.lang), extra={"teach": card})

    # ---- counterfactual teaching: one explanation style per trial
    def _explain(self, pr: P.Problem, mid: str | None = None) -> tuple[str, dict | None, str]:
        style = interventions.choose(self.db, self.sid, self.rng)
        text, vis = interventions.render(style, pr, self.lang, mid)
        return text, vis, style

    def _trial(self, style: str, trigger: P.Problem, nxt: P.Problem, mid: str | None = None) -> dict:
        expected = self.model.predict(nxt.concept, "numeric", nxt.difficulty, self.t)
        interventions.open_trial(self.db, self.sid, nxt.concept, style, trigger, expected, mid)
        return {"intervention": {"style": style, "label": interventions.STYLES[style]["label"], "expected": round(expected, 3)}}

    def _explain_lanes(self, book, text: str, q: str, style: str) -> list[dict]:
        out = lanes(book, text, q, self.lang)
        for lane in out:
            if lane.get("lane") == "illustrative":
                lane["label"] = (lane.get("label") or "Guru explains") + " · " + interventions.STYLES[style]["label"]
        return out

    # ---- attempts
    def _on_attempt(self, text: str, conf: float | None, alts: list[str] | None, forced: bool = False) -> dict:
        pr = self.problem
        concept = self.s["concept"]
        phase = self.s.get("phase", "answer")
        ev = classify(pr, text, None if forced else conf, None if forced else alts)
        self.diag.update(pr, ev, text)
        move = next_move(ev, self.diag, concept)
        lang = self.lang
        if move["action"] not in ("confirm_number", "ask_repeat"):
            self._observe(concept, ev, pr.difficulty)
            src = "transfer" if self.s.get("transfer_fp") == pr.params else "lesson"
            attempts.record(self.db, self.sid, pr, ev, src, text, lang, _stated_confidence(text))
            if ev.kind in attempts.ANSWER_KINDS:
                res = interventions.close_trial(self.db, self.sid, pr, ev.kind == "correct")
                if res:
                    self.s["trial_result"] = res
        self.s["attempt"] = self.s.get("attempt", 0) + 1
        heard = fmt(F(ev.heard)) if ev.heard else "?"

        if move["action"] == "ask_repeat":
            return self._reply(_t("repeat_audio", lang), ev=ev, move=move)
        if move["action"] == "confirm_number":
            a, b = (fmt(F(x)) for x in ev.alternatives)
            self.s["phase"], self.s["pending"] = "confirm", {"options": ev.alternatives, "return": phase, "text": text}
            return self._reply(_t("confirm", lang, a=a, b=b), ev=ev, move=move)

        if move["action"] == "advance":
            return self._on_correct(ev, move, phase)
        if move["action"] == "probe":
            return self._probe(ev, move, phase)
        if move["action"] == "remediate":
            return self._remediate(ev, move)
        if move["action"] == "recheck_arithmetic":
            if self.s["attempt"] >= 2:
                return self._show_and_move_on(ev, move)
            return self._reply(_t("slip", lang, hint=P.hint(pr, lang)), ev=ev, move=move)
        if move["action"] == "scaffold":
            if self.s["attempt"] >= 2:
                return self._show_and_move_on(ev, move, easier=True)
            return self._reply(_t("dont_worry", lang) + _t("hint", lang, hint=P.hint(pr, lang)), ev=ev, move=move)
        # ask_reasoning
        if self.s["attempt"] >= 3:
            return self._show_and_move_on(ev, move)
        self.s["phase"] = "explain"
        self.s["explain_for"] = "wrong"
        return self._reply(_t("walk", lang, heard=heard), ev=ev, move=move)

    def _show_and_move_on(self, ev: Evidence, move: dict, easier: bool = False) -> dict:
        pr = self.problem
        sol, vis, style = self._explain(pr)
        nxt = self._new_problem(self.s["concept"], 1 if easier else max(1, pr.difficulty - 1))
        self.s["phase"] = "answer"
        q = _t("another", self.lang) + " " + nxt.text
        extra = {**self._trial(style, pr, nxt), "visual": vis}
        return self._reply(_t("solution", self.lang, sol=sol) + " " + q, self._explain_lanes(None, sol, q, style), ev=ev, move=move,
                           extra=extra)

    def _on_correct(self, ev: Evidence, move: dict, phase: str) -> dict:
        lang = self.lang
        concept = self.s["concept"]
        pr = self.problem
        self.s["streak"] = self.s.get("streak", 0) + 1
        prefix = _t("correct", lang)
        if phase in ("probe", "recheck"):
            target = pr.probe_for and self.diag.h.get(pr.probe_for)
            if target:
                m = M.BY_ID[target.misconception]
                if phase == "recheck":
                    prefix += _t("improved", lang)
                    if target.status in ("resolved", "ruled_out"):
                        memory.resolve_alerts(self.db, self.sid, m.id)
                elif target.items_matched:
                    prefix += _t("not_misc", lang, concept=_name(concept), belief_short=_belief_short(m, lang)) + _t("fixed", lang)
            if phase == "recheck" and target and target.status == "confirmed" and self.s.get("rechecks", 0) < 1:
                self.s["rechecks"] = self.s.get("rechecks", 0) + 1
                nxt = self._new_problem(concept, 2, probe_for=target.misconception)
                self.s["phase"] = "recheck"
                return self._reply(prefix + _t("another", lang) + " " + nxt.text, ev=ev, move=move)
        if phase == "revisit":
            back = self.s.get("return_to") or concept
            self.s["concept"], self.s["return_to"] = back, None
            say = prefix + _t("revisit_ok", lang, prev=_name(concept), concept=_name(back))
            reply = self._intro()
            reply["say"] = say + " " + reply["say"]
            self.s["last_say"] = reply["say"]
            self.db.set_kv(_key(self.sid), self.s)
            reply["evidence"], reply["move"] = ev.to_dict(), move
            return reply
        # Evaluate reasoning, not only answers: after a bare first correct answer, ask how.
        if self.s["streak"] == 1 and not read(self.s.get("last_attempt_text", "")).operations and phase == "answer" \
                and not self.s.get("asked_how", {}).get(concept):
            self.s.setdefault("asked_how", {})[concept] = True
            self.s["phase"], self.s["explain_for"] = "explain", "correct"
            return self._reply(prefix + _t("how", lang), ev=ev, move={"action": "ask_reasoning", "why": "check the reasoning behind a correct answer"})
        return self._next_item(prefix, ev, move)

    def _next_item(self, prefix: str, ev: Evidence | None, move: dict | None) -> dict:
        lang = self.lang
        concept = self.s["concept"]
        p = self.model.p_now(concept, self.t)
        open_misc = [h for h in self.diag.h.values() if h.concept == concept and h.status in ("confirmed", "suspected")]
        if p >= 0.85 and self.s.get("streak", 0) >= 2 and not open_misc and not self.s.get("transfer_done", {}).get(concept):
            # Before calling it mastered: does it work somewhere the student has never met it?
            self.s.setdefault("transfer_done", {})[concept] = True
            ctxs = transfer.candidate_contexts(P.KIND[concept], transfer.familiar_contexts(self.db, self.sid, concept))
            if ctxs:
                pr = transfer.make(concept, ctxs[0], 2, lang, self.rng, self.s.get("asked"))
                self._set_problem(pr)
                self.s["transfer_fp"] = pr.params
                self.s["phase"] = "answer"
                q = _t("transfer", lang, concept=_name(concept)) + pr.text
                return self._reply(prefix + q, lanes(None, None, prefix + q, lang), ev=ev,
                                   move={"action": "transfer", "why": "test the concept in an unfamiliar setting"})
        if p >= 0.85 and self.s.get("streak", 0) >= 2 and not open_misc:
            if self.s.get("transfer_fp") and self.problem and self.problem.params == self.s["transfer_fp"]:
                prefix += _t("transfer_ok", lang)
                self.s["transfer_fp"] = None
            from ..core import teachback as TB
            if concept in TB.IDEAS and not self.s.get("teachback_done", {}).get(concept):
                # teach-back: can they explain it, not just compute it?
                self.s.setdefault("teachback_done", {})[concept] = True
                self.s["phase"] = "teachback"
                say = prefix + _t("teachback", lang) + TB.prompt(concept, lang)
                return self._reply(say, move={"action": "teach_back", "why": "check understanding, not memorisation"})
            nxt_concepts = [c for c in self.graph.children[concept] if self.model.readiness(c, self.t) > 0.5] or \
                           [c for c in self.graph.ids if self.model.p_now(c, self.t) < 0.85 and c != concept]
            if nxt_concepts:
                nxt = max(nxt_concepts, key=lambda c: self.model.readiness(c, self.t) * (1 - self.model.p_now(c, self.t)))
                self.s.update(concept=nxt, streak=0)
                reply = self._intro()
                head = prefix + _t("mastered", lang, concept=_name(concept), next=_name(nxt))
                reply["say"] = head + " " + reply["say"]
                reply["lanes"].insert(0, {"lane": "praise", "text": head, "label": ""})
                self.s["last_say"] = reply["say"]
                self.db.set_kv(_key(self.sid), self.s)
                reply["evidence"], reply["move"] = ev.to_dict() if ev else None, move
                return reply
            self.s["phase"] = "done"
            return self._reply(prefix + _t("mastered_end", lang, concept=_name(concept)), ev=ev, move=move)
        pr = self._new_problem(concept)
        self.s["phase"] = "answer"
        q = _t("try", lang) + pr.text
        self.s["asked_n"] = self.s.get("asked_n", 0) + 1
        if self.s["asked_n"] % 3 == 0:                       # confidence-based assessment, every third question
            q += _t("how_sure", lang)
        return self._reply(prefix + q, lanes(None, None, prefix + q, lang), ev=ev, move=move)

    def _probe(self, ev: Evidence, move: dict, phase: str) -> dict:
        lang = self.lang
        mid = move["misconception"]
        m = M.BY_ID[mid]
        pr = self.problem
        reflect = _t("interesting", lang) + _reflect(self.s.get("last_attempt_text", ""), ev, lang)
        hyp = self.diag.h.get(mid)
        if phase in ("probe", "recheck") or (hyp and hyp.probes):
            # already probed once: a discriminating item decides
            nxt = self._new_problem(m.concept, 2, probe_for=mid)
            self.s["phase"] = "probe"
            q = _t("try", lang) + nxt.text
            return self._reply(reflect + q, lanes(None, None, reflect + q, lang), ev=ev, move=move)
        conflict = m.conflict(pr.params)
        self.s["phase"] = "conflict"
        self.s["pending"] = {"misconception": mid, "answer": str(conflict["answer"]),
                             "after": conflict["after_hi" if lang in ("hi", "hinglish") else "after_en"], "then": "probe"}
        q = conflict["hi" if lang in ("hi", "hinglish") else "en"]
        return self._reply(reflect + q, lanes(None, None, reflect + q, lang), ev=ev, move=move)

    def _on_conflict(self, text: str) -> dict:
        lang = self.lang
        pend = self.s.get("pending") or {}
        expected = F(pend.get("answer", "0"))
        r = read(text)
        low = text.lower()
        if expected == 0:
            ok = bool(re.search(r"\b(no|nahi|nahin|not same|alag|different)\b", low))
        else:
            ok = r.answer == expected or (expected == 1 and re.search(r"\b(whole|poori|puri|one|ek)\b", low) is not None)
        mid = pend.get("misconception")
        m = M.BY_ID[mid]
        concept = self.s["concept"]
        # a cognitive-conflict answer is soft evidence of learning, not a diagnosis item
        ups = self.model.observe(concept, 1.0 if ok else 0.0, "short", 1, self.t, weight=0.3)
        self.updates += _named(save_updates(self.db, self.sid, self.model, ups, "guru_conflict", 1.0 if ok else 0.0, mid))
        head = (_t("correct", lang) if ok else _t("conflict_wrong", lang)) + pend.get("after", "") + " "
        if pend.get("then") == "recheck":
            trigger = self.problem
            remedy, vis, style = self._explain(trigger, mid)
            nxt = self._new_problem(concept, 1, probe_for=mid)
            self.s["phase"], self.s["pending"], self.s["rechecks"] = "recheck", None, 0
            q = _t("another", lang) + " " + nxt.text
            return self._reply(head + remedy + " " + q, self._explain_lanes(passage(self.db, concept), remedy, q, style),
                               move={"action": "remediate", "misconception": mid},
                               extra={**self._trial(style, trigger, nxt, mid), "visual": vis})
        nxt = self._new_problem(concept, 2, probe_for=mid)
        self.s["phase"], self.s["pending"] = "probe", None
        q = _t("another", lang) + " " + nxt.text
        return self._reply(head + q, lanes(None, pend.get("after"), q, lang), move={"action": "probe", "misconception": mid})

    def _remediate(self, ev: Evidence, move: dict) -> dict:
        lang = self.lang
        mid = move["misconception"]
        m = M.BY_ID[mid]
        concept = self.s["concept"]
        pr = self.problem
        rounds = self.s.setdefault("remediations", {})
        rounds[mid] = rounds.get(mid, 0) + 1
        still = ""
        if rounds[mid] >= 2:
            still = _t("still", lang)
            memory.alert(self.db, self.sid, mid, f"{m.name}: persisted after {rounds[mid] - 1} remediation(s).")
            # change the context for the second explanation
            others = [c for c in contexts.CONTEXTS if c not in ("neutral", self.s.get("context"))]
            self.s["context"] = self.rng.choice(others)
        if rounds[mid] == 1:
            conflict = m.conflict(pr.params)
            self.s["phase"] = "conflict"
            self.s["pending"] = {"misconception": mid, "answer": str(conflict["answer"]),
                                 "after": conflict["after_hi" if lang in ("hi", "hinglish") else "after_en"], "then": "recheck"}
            q = conflict["hi" if lang in ("hi", "hinglish") else "en"]
            say = _t("interesting", lang) + _reflect(self.s.get("last_attempt_text", ""), ev, lang) + q
            return self._reply(say, lanes(None, None, say, lang), ev=ev, move=move)
        remedy, vis, style = self._explain(pr, mid)
        nxt = self._new_problem(concept, 1, probe_for=mid)
        self.s["phase"], self.s["rechecks"] = "recheck", 0
        q = _t("another", lang) + " " + nxt.text
        say = still + remedy + " " + q
        extra = {**self._trial(style, pr, nxt, mid), "visual": vis}
        if rounds[mid] >= 2:                     # words were not enough twice: offer a hands-on experiment
            from . import experiments
            extra["experiment"] = experiments.create(self.db, self.sid, concept=concept, lang=lang)
        return self._reply(say, self._explain_lanes(passage(self.db, concept), remedy, q, style), ev=ev, move=move, extra=extra)

    def _on_confirm(self, text: str) -> dict:
        pend = self.s.get("pending") or {}
        opts = [F(o) for o in pend.get("options", [])]
        r = read(text)
        low = text.lower()
        chosen = r.answer if r.answer in opts else None
        if chosen is None and opts:
            if re.search(r"\b(first|pehla|pahla)\b", low):
                chosen = opts[0]
            elif re.search(r"\b(second|doosra|dusra)\b", low):
                chosen = opts[-1]
        self.s["phase"] = pend.get("return", "answer")
        self.s["pending"] = None
        if chosen is None:
            chosen = r.answer
        if chosen is None:
            return self._reply(_t("repeat_audio", self.lang))
        return self._on_attempt(str(chosen), None, None, forced=True)

    def _on_explain(self, text: str) -> dict:
        """The student explains their steps; the explanation itself is evidence about their reasoning."""
        lang = self.lang
        pr = self.problem
        concept = self.s["concept"]
        why = self.s.get("explain_for")
        ev = classify(pr, text)
        r = read(text)
        if why == "correct":
            if ev.reasoning:
                ev.kind, ev.shaky_reasoning = "correct", True
                self.diag.update(pr, Evidence("misconception", heard=ev.heard, reasoning=ev.reasoning), text)
                move = {"action": "probe", "misconception": ev.reasoning[0], "why": "right answer, but a stated step follows a buggy rule"}
                self.s["phase"] = "answer"
                return self._probe(ev, move, "answer")
            self.s["phase"] = "answer"
            said_steps = bool(r.operations) or len(text.split()) >= 4
            return self._next_item(_t("nice_reason" if said_steps else "ok_next", lang), ev if r.answer else None, {"action": "advance"})
        # explaining a wrong answer
        if ev.reasoning or ev.matches:
            ev.kind = "misconception"
            self.diag.update(pr, ev, text)
            move = next_move(ev, self.diag, concept)
            if move["action"] in ("probe", "remediate"):
                self.s["phase"] = "answer"
                return self._probe(ev, move, "answer") if move["action"] == "probe" else self._remediate(ev, move)
        if r.answer is not None and r.answer == pr.key:
            self.s["phase"] = "answer"
            return self._on_attempt(text, None, None, forced=True)
        self.s["phase"] = "answer"
        weak_tested = [c for c in self.graph.prereqs[concept]
                       if self.model.s[c].n > 0 and self.model.p_now(c, self.t) < self.model.params.weak]
        rc = min(weak_tested, key=lambda c: self.model.p_now(c, self.t)) if weak_tested else concept
        if rc != concept and not self.s.get("return_to"):
            self.s["return_to"], self.s["concept"], self.s["phase"] = concept, rc, "revisit"
            nxt = self._new_problem(rc, 1)
            say = _t("revisit", lang, concept=_name(concept), prev=_name(rc)) + " " + _t("try", lang) + nxt.text
            return self._reply(say, move={"action": "revisit", "concept": rc})
        return self._show_and_move_on(ev, {"action": "show_solution"})


def _stated_confidence(text: str) -> float | None:
    """'I'm sure it's 50' / 'shayad 25' / 'guessing, 100' -> stated confidence (evidence, not mastery)."""
    low = f" {(text or '').lower()} "
    if re.search(r"\b(guess|guessing|tukka|andaaza|no idea)\b", low):
        return 0.25
    if re.search(r"\b(not sure|not confident|pakka nahi|pata nahi)\b", low):
        return 0.35
    if re.search(r"\b(somewhat|maybe|shayad|i think|lagta|thoda pakka|probably)\b", low):
        return 0.55
    if re.search(r"\b(sure|pakka|definitely|confident|100 percent|bilkul)\b", low):
        return 0.9
    return None


def _named(updates: list[dict]) -> list[dict]:
    for u in updates:
        if u["concept_id"] in curriculum.BY_ID:
            u["name"] = curriculum.BY_ID[u["concept_id"]]["name"]
    return updates


def _belief_short(m: M.Misconception, lang: str) -> str:
    en = {"pct-reverse-division": "reversed the division", "add-across": "added the denominators",
          "eq-no-sign-change": "moved a term without changing its sign", "pct-is-amount": "used the percentage as the amount",
          "pct-forget-100": "forgot to divide by 100", "div-no-flip": "forgot to flip the second fraction",
          "mul-cross": "cross-multiplied", "add-keep-den": "added fractions with different-sized pieces"}
    hi = {"pct-reverse-division": "bhaag ulta kar diya", "add-across": "denominator jod diye",
          "eq-no-sign-change": "term ko bina sign badle paar kiya", "pct-is-amount": "percent ko hi raashi maan liya",
          "pct-forget-100": "100 se bhaag dena bhool gaye", "div-no-flip": "doosra fraction ulta karna bhool gaye",
          "mul-cross": "cross-multiply kar diya", "add-keep-den": "alag size ke tukde jod diye"}
    table = hi if lang in ("hi", "hinglish") else en
    return table.get(m.id, m.name[0].lower() + m.name[1:])


def _reflect(text: str, ev: Evidence, lang: str) -> str:
    """Say back what the student did, without judging it: 'You divided 25 by 200.'"""
    r = read(text or "")
    verbs_en = {"/": "divided {a} by {b}", "*": "multiplied {a} by {b}", "+": "added {a} and {b}", "-": "took {b} from {a}"}
    verbs_hi = {"/": "{a} ko {b} se bhaag diya", "*": "{a} ko {b} se guna kiya", "+": "{a} aur {b} jode", "-": "{a} mein se {b} ghataya"}
    if r.operations:
        a, op, b = r.operations[0]
        v = (verbs_hi if lang in ("hi", "hinglish") else verbs_en)[op].format(a=fmt(a), b=fmt(b))
        return ("Aapne " + v + ". ") if lang in ("hi", "hinglish") else ("You " + v + ". ")
    return _t("you_got", lang, heard=fmt(F(ev.heard)) if ev.heard else "?")


def start(db: DB, student_id: str, text: str | None = None, concept: str | None = None, lang: str | None = None,
          context: str | None = None) -> dict:
    return Lesson(db, student_id).start(text, concept, lang, context)


def turn(db: DB, student_id: str, text: str, asr_confidence: float | None = None, alternatives: list[str] | None = None) -> dict:
    lesson = Lesson(db, student_id)
    lesson.s["last_attempt_text"] = text
    return lesson.turn(text, asr_confidence, alternatives)


def state(db: DB, student_id: str) -> dict:
    lesson = Lesson(db, student_id)
    pr = lesson.problem
    return {"session": {k: lesson.s.get(k) for k in ("concept", "phase", "lang", "context", "last_say")},
            "problem": {"text": pr.text, "difficulty": pr.difficulty} if pr else None,
            "mastery": lesson._mastery(), "profile": memory.profile(db, student_id),
            "turns": db.q("SELECT role, text, ts, phase, meta FROM guru_turns WHERE student_id=? ORDER BY id DESC LIMIT 30", (student_id,))[::-1]}


def set_language(db: DB, student_id: str, display: str, terms: str | None = None) -> dict:
    return Lesson(db, student_id).set_language(display, terms)


def retry_misconception(db: DB, student_id: str, misconception_id: str) -> dict:
    from .mistakes import history

    lesson = Lesson(db, student_id)
    item = next((h for h in history(db, student_id, lesson.lang) if h["misconception_id"] == misconception_id), None)
    if not item:
        raise KeyError(misconception_id)
    return lesson.retry_misconception(misconception_id, item["invite"])
