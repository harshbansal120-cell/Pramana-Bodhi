"""The voice brain: one spoken turn from any user -> what they meant -> verified action -> what to say.

There are no trigger phrases. Each utterance (with both Prisma transcripts when available) goes to the agent
model together with the role, the recent conversation and a snapshot of the state that role may see. The
model returns a structured *plan* (action + arguments + optional short reply) constrained by a JSON schema
whose action list depends on the role. Code then carries out the plan:

    student  -> `Lesson.act`: answers still go through the diagnosis engine; keys are computed; an
                explanation that would reveal the open question's answer is replaced by a hint
    teacher  -> class analytics from stored evidence; practice sets and oral tests with computed keys
    parent   -> their own child's progress only (guardianship checked on every turn)

Anything the model says to a teacher or parent passes the **number-lock**: every number in it must appear in
the snapshot it was given, otherwise the deterministic answer is used instead. Without an LLM, or if the call
fails, a multilingual rules router keeps the app usable (`source: "rules"`). Bare numeric answers during a
lesson skip the model entirely (`source: "fast"`) to keep spoken answers snappy.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid

from .. import config, llm
from ..db import DB
from ..guru import contexts, curriculum, session as S, teacher as TS
from ..guru.spoken import read
from ..speech import assess as SA
from ..voice import persona as VP
from ..voice.verbalize import verbalize
from ..school import insight as SI, voice as SV
from . import intents as INT
from ..guru import style as STY
from . import lang as LANG
from . import messages as MSG
from . import tools, users

CONCEPT_IDS = [c["id"] for c in curriculum.CONCEPTS]
CONTEXT_IDS = [c for c in contexts.CONTEXTS if c != "neutral"]
LANGS = ("en", "hinglish", "hi")
LESSON_LANGS = LANGS + ("ta", "bn", "mr", "te", "kn", "ml", "gu", "pa", "or")   # a lesson can switch to these (term-locked translation)

_log = logging.getLogger("pramana.agent")
COMMON_ACTIONS = ("slower", "faster", "navigate", "chitchat", "clarify", "ui_action")
ACTIONS = {
    "student": ("answer", "start_topic", "explain", "teach_back", "repeat", "simpler", "hint", "why", "show_solution", "dont_know", "example",
                "set_language", "doubt", "progress", "speech_practice", "speech_attempt", "stop", *COMMON_ACTIONS),
    "teacher": ("class_question", "student_report", "practice_set", "oral_assessment", "load_demo", "read_messages",
                "message_parent", "speech_report", "record_voice", "add_phrase", "remove_phrase", "list_phrases",
                "voice_settings", "preview_voice", "confirm", "cancel", "repeat", "help", *COMMON_ACTIONS),
    "parent": ("child_question", "home_activities", "switch_child", "message_teacher", "check_replies", "confirm",
               "cancel", "repeat", "help", *COMMON_ACTIONS),
}
for _r, _extra in SV.ACTIONS.items():          # classroom management actions (school layer)
    ACTIONS[_r] = (*ACTIONS[_r], *_extra)
VIEWS = {
    "student": ("lesson", "mastery", "practice", "tutor", "speaking", "lab", "today", "modes", "journey"),
    "teacher": ("home", "studio", "heatmap", "misconceptions", "practice", "student", "library", "evaluation", "voices", "classroom", "classmode", "modes", "copilot"),
    "parent": ("home", "report", "overview", "journey", "attendance", "home_learning", "messages", "achievements", "briefing", "link", "settings"),
}
VOICE_OPS = ("use_for_subject", "delete_voice", "speak_slower", "speak_faster")
PENDING_TTL = 600            # a "shall I send it?" waits 10 minutes for an answer
NUM = re.compile(r"\d+(?:\.\d+)?")

# --------------------------------------------------------------------------- prompts

COMMON = """You are the understanding layer of Pramana Bodhi, a voice-first maths learning app for Indian schools \
(Class 7-9: fractions, percentages, linear equations). Students, teachers and parents talk to it by voice in English, \
Hindi, Hinglish or any mix of them, through noisy classroom and home microphones. You get the speech-recognition \
transcript of ONE utterance plus the app state, and you decide what the person wants as a structured action. \
Verified code then carries the action out.

Reading speech:
- Transcripts mix scripts freely. English words often arrive in Devanagari (फ्रेक्शंस = fractions, डिवीजन = division, \
परसेंटेज = percentage, एग्जाम = exam) and Hindi words in Roman script (samjhao, kitna, bata).
- Recognition errors are normal: words can be phonetically wrong (समझो for समझाओ, fifteen for fifty), clipped, or \
include stray noise words. Infer what was meant from meaning and context. Never rely on exact keywords.
- When a second transcript (numbers written as digits) is given, use both.
- The latest correction wins: "fractions nahi, percentage sikhao" asks for percentage.
- If the input is empty, noise, cut off, or ambiguous enough that acting could be wrong, choose "clarify" and put a \
short clarifying question in `say`.
- reply_language is the language the person is using now (see the last rule below).

- slower / faster: the person wants the app to speak more slowly or faster ("thoda dheere boliye", "too fast").
- When state.pending_confirmation is set, the app has just asked the person to confirm something (sending a message, \
deleting a voice). A yes in any form ("haan", "ji", "bhej do", "theek hai", "yes") is confirm; a no ("nahi", "ruko", \
"mat bhejo") is cancel. Adding more to the message ("aur yeh bhi bolna ki...") repeats the original action with \
only the extra content in `message`.
- Many users are not comfortable with technology. Never ask them to click, type or fill anything; everything can be \
done by speaking.
- Understand by MEANING, never by exact wording. People rephrase, ramble, start a sentence and change it, use their own \
words for things ("uski padhai", "how is my boy managing", "kuch samajh mein aata hai usko?"). Pick the action that \
matches what they want, even if no listed example sounds like it.
- Use the conversation so far: "woh", "uska", "that one", "the same for Diya", "aur?" refer to what was just discussed \
(recent_conversation and last_reply). A follow-up question continues the previous topic unless they clearly change it.
- If the person interrupts a reply or changes their mind ("nahi nahi, ruko", "actually..."), act on the NEW request.
- ui_action: they want something done on the screen in front of them that matches one of state.screen_actions (press \
or open something, switch student, start or stop a mode, download lessons for offline use, upload, publish, save). \
Set ui_action to that action's id and ui_args to any detail they gave (a name, number, topic, class). Prefer a \
specific action over navigate when one matches.
- Reply in the SAME language and script as the person's latest utterance: English -> "en"; Hindi or a mix written in \
Roman script -> "hinglish"; anything written in Devanagari -> "hi" and write `say` in Devanagari.

Writing `say`: it is spoken aloud. One to three short, warm sentences. No markdown, lists, emojis or symbols. Write \
numbers as digits. Leave `say` null when the action does not need it. Use null for any argument that does not apply."""

ROLE_PROMPTS = {
    "student": """The speaker is a STUDENT in a Socratic lesson: Guru asks questions instead of giving answers.
Guru is the student's friend, not a strict teacher: any `say` you write follows state.talking_style (their own register and friendly words, warm, never stern), while numbers and maths stay exact.
Actions:
- answer: any attempt at Guru's open question or reply to Guru's follow-up (a number, working, "I think...", yes/no \
to a check question, "the first one"). If a number is said during a lesson, it is almost always this. Copy the attempt \
into answer_text as said, but with numbers in digits ("पच्चीस" -> "25", "teen bata chaar" -> "3/4"). Never correct, \
complete or improve the student's answer.
- start_topic: wants to learn or switch to a topic; set concept. Also "my exam is tomorrow, explain fractions".
- explain: wants the current concept taught or explained (again), in an easier, creative or visual way: "phir se samjhao", "explain with a picture", "kahani se samjhao", "I still don't get it, teach me properly", "diagram dikhao".
- repeat, simpler, hint, why (why the method works), show_solution, dont_know.
- example: wants a real-life explanation; set context to the closest of the allowed contexts.
- set_language: asks Guru to speak another language; set language.
- doubt: a conceptual question ("why do we flip the second fraction?", "denominator kya hota hai?"). Answer in `say` \
simply, with a tiny example that uses DIFFERENT numbers from the open question. Never reveal or work out the answer \
to the open question.
- progress: asks how they are doing.
- speech_practice: wants to practise speaking, reading aloud, pronunciation, clear speech, expression or fluency, or \
asks how they speak ("meri pronunciation check karo", "I want to speak English better", "padhkar sunao"); set \
speech_focus (any if unclear). Also "next one" / "ek aur" while practising speaking.
- speech_attempt: when state.speech_task is set, the student's reading of, or answer to, that speaking task. Almost \
everything said while a speaking task is open is this, unless it clearly asks for something else (stop, another \
task, a maths topic, a question).
- navigate: wants to see a screen; set view.
- chitchat: greetings, feelings ("exam se dar lag raha hai"), off-topic. Reply kindly in `say` and steer back.
- stop: wants to finish for now (also stops speaking practice).
- clarify.
Concepts: {concepts}""",
    "teacher": """The speaker is a TEACHER asking about their class or asking the app to do something.
Actions:
- class_question: any question about the class: concepts, misconceptions, gaps, groups, progress, alerts, what to \
teach next. Answer in `say` from the snapshot only. Every number you say must appear in the snapshot exactly as \
written. If the snapshot does not contain the answer, say so.
- student_report: about one student; set student to the name as heard, and answer in `say` from that student's row.
- practice_set: wants practice questions, a worksheet or homework; set concept, group and count if mentioned.
- oral_assessment: wants oral or viva questions for a concept; set concept.
- load_demo: wants the simulated demo class loaded.
- read_messages: wants to hear messages, complaints or feedback from parents ("koi message aaya?").
- message_parent: wants something passed on to a student's parent, including answering a parent's message ("Aarav \
ke papa ko bolo ki kal test hai"). Set student, and set message to just the content for the parent, in the \
teacher's words, without the instruction part ("kal test hai").
- speech_report: asks about students' speaking skills (pronunciation, fluency, expression, clarity, coherence). \
Answer in `say` from state.speech only.
- record_voice: wants to record their own voice so Guru speaks to students like them; set subject if said.
- add_phrase: wants to add a word or phrase they often use with students ("shabaash mere sher", "dimaag lagao \
beta"). Set phrase to exactly the phrase, without the instruction; set moment (greeting, praise, encourage, hint, \
goodbye, or any) from when they say they use it; set subject if said.
- remove_phrase: set phrase to the phrase as heard.
- list_phrases: asks what voices or phrases they have.
- voice_settings: set voice_op: use_for_subject (use their voice for a subject's students; set subject), \
delete_voice, speak_slower or speak_faster (their recorded voice's speed).
- preview_voice: wants to hear how Guru sounds in their voice.
- confirm, cancel: answer to state.pending_confirmation. repeat: wants the last reply again.
- navigate: wants to see a screen; set view (view "student" with student set for one student's profile; view \
"voices" for their voice and phrases).
- help: asks what you can do. chitchat. clarify.
Concepts: {concepts}""",
    "parent": """The speaker is a PARENT asking about their child. Use the snapshot only; every number you say must \
appear in it exactly as written. Be encouraging, concrete and free of jargon: describe mistakes in everyday words \
("adds the bottom numbers of fractions"), not technical labels. Many parents are not confident in maths or English, \
so match their language and keep it simple.
Actions:
- child_question (use state.child.this_week for "what did my child learn this week"): anything about how the child is doing, what they are learning, mistakes, time spent, what the \
teacher has flagged, and HOW the child learns and thinks (use state.child.how_child_learns: what helps them learn, \
their thinking patterns, what they understand and where they get stuck). Answer in `say`.
- home_activities: how they can help at home. Suggest one or two concrete activities from the snapshot's \
home_activity fields, in `say`.
- switch_child: asks about another of their children; set student.
- message_teacher: wants to tell the teacher something: a complaint, feedback, a concern, a question for the \
teacher, information ("kal bimaar tha"), or thanks. Set message to the content in the parent's own words, without \
the instruction ("teacher ko bolo"); set message_kind, urgency (urgent only for safety, health or bullying) and \
summary (one short English line).
- check_replies: asks whether the teacher answered or sent a message (state.teacher_messages).
- confirm, cancel: answer to state.pending_confirmation. repeat: wants the last reply again.
- Questions about how the child speaks (pronunciation, fluency, expression) are child_question; use \
state.child.speaking.
- navigate: wants to see the full report; set view.
- help. chitchat. clarify.""",
}


for _r, _txt in SV.PROMPT.items():
    ROLE_PROMPTS[_r] = ROLE_PROMPTS[_r] + "\nClassroom actions:\n" + _txt


def _schema(role: str) -> dict:
    return llm.obj(
        action=llm.enum(*ACTIONS[role]),
        concept=llm.nullable(llm.enum(*CONCEPT_IDS)),
        context=llm.nullable(llm.enum(*CONTEXT_IDS)),
        language=llm.nullable(llm.enum(*LESSON_LANGS)),
        view=llm.nullable(llm.enum(*VIEWS[role])),
        student=llm.NSTR,
        group=llm.nullable(llm.enum("support", "on-track", "extend")),
        count=llm.nullable(llm.INT),
        answer_text=llm.NSTR,
        speech_focus=llm.nullable(llm.enum(*SA.FOCUS)),
        subject=llm.nullable(llm.enum(*VP.SUBJECTS)),
        phrase=llm.NSTR,
        moment=llm.nullable(llm.enum(*VP.MOMENTS)),
        voice_op=llm.nullable(llm.enum(*VOICE_OPS)),
        message=llm.NSTR,
        message_kind=llm.nullable(llm.enum(*MSG.KINDS)),
        urgency=llm.nullable(llm.enum(*MSG.URGENCY)),
        summary=llm.NSTR,
        ui_action=llm.NSTR,
        ui_args=llm.NSTR,
        reply_language=llm.enum(*LANGS),
        say=llm.NSTR,
    )


PLAN_KEYS = ("concept", "context", "language", "view", "student", "group", "count", "answer_text", "speech_focus", "subject",
             "phrase", "moment", "voice_op", "message", "message_kind", "urgency", "summary", "ui_action", "ui_args", "say")


def _empty_plan(action: str, **kw) -> dict:
    plan = {k: None for k in PLAN_KEYS}
    plan.update(action=action, reply_language="en")
    plan.update(kw)
    return plan


# --------------------------------------------------------------------------- understanding

def _llm_plan(role: str, user: dict, text: str, alternatives: list[str], detected: str | None, snapshot: dict,
              history: list[dict], view: str | None) -> dict:
    concepts = "; ".join(f"{c['id']} = {c['name']}" for c in curriculum.CONCEPTS)
    system = COMMON + "\n\n" + ROLE_PROMPTS[role].format(concepts=concepts) + \
        f"\nAllowed contexts: {', '.join(CONTEXT_IDS)}. Allowed views: {', '.join(VIEWS[role])}."
    payload = {
        "speaker": {"role": role, "name": user.get("name"), "preferred_language": user.get("language")},
        "current_screen": view,
        "recent_conversation": [{"who": h["speaker"], "said": h["text"]} for h in history],
        "last_reply": next((h["text"] for h in reversed(history) if h["speaker"] == "assistant"), None),
        "state": snapshot,
        "utterance": {"transcript": text, "digits_transcript": alternatives[0] if alternatives else None,
                      "detected_language": detected},
    }
    t0 = time.time()
    plan = llm.ask("agent", system, json.dumps(payload, ensure_ascii=False, default=str), _schema(role), max_tokens=900,
                   timeout=config.AGENT_TIMEOUT_S)                   # a spoken turn never waits 60 s; the rules answer instead
    _log.info("agent understand role=%s action=%s ms=%d", role, plan.get("action"), (time.time() - t0) * 1000)
    ids = {a.get("id") for a in (snapshot.get("screen_actions") or [])}
    if plan.get("action") == "ui_action" and plan.get("ui_action") not in ids:
        plan["action"] = "clarify" if not plan.get("say") else "chitchat"
    if plan.get("action") not in ACTIONS[role]:
        raise llm.LLMError(f"unknown action {plan.get('action')}")
    for k in PLAN_KEYS:
        plan.setdefault(k, None)
    for k, allowed in (("concept", CONCEPT_IDS), ("context", CONTEXT_IDS), ("language", LESSON_LANGS), ("view", VIEWS[role]),
                       ("speech_focus", SA.FOCUS), ("subject", VP.SUBJECTS), ("moment", VP.MOMENTS),
                       ("voice_op", VOICE_OPS), ("message_kind", MSG.KINDS), ("urgency", MSG.URGENCY)):
        if plan.get(k) not in allowed:
            plan[k] = None
    if plan.get("reply_language") not in LANGS:
        plan["reply_language"] = "en"
    return plan


def _speaks_hindi(text: str) -> bool:
    return bool(re.search(r"[ऀ-ॿ]", text)) or bool(re.search(
        r"\b(mujhe|kya|kaise|hai|hain|nahi|samjhao|sikhao|batao|kitna|kyun|aur|mera|meri|mere|bachcha|bachche|beta|beti|yeh|ye|"
        r"jodo|karo|bolo|bata|dijiye|kijiye|boliye|ko|ki|ka|ke|mein|sunao|awaaz|wala|wali|kaun|kab|abhi|bhi|toh)\b", text.lower()))


# a meaning match below this is a guess: without an AI key the reply then says so (clear phrasings score 0.85+)
GUESS_BELOW = 0.75


def _role_rules(role: str, text: str, snapshot: dict) -> dict:
    low = text.lower()
    lang = "hinglish" if _speaks_hindi(text) else "en"
    school_action = SV.rules_action(role, text, bool(snapshot.get("classroom_live"))) if text.strip() else None
    if school_action and not (role == "student" and snapshot.get("speech_task")):
        return _empty_plan(school_action, reply_language=lang)
    if role == "student":
        if not text.strip():
            return _empty_plan("clarify", reply_language=lang)
        if re.search(r"how am i doing|my progress|progress|kaisa chal|kitna seekh|mastery|प्रगति", low):
            return _empty_plan("progress", reply_language=lang)
        if snapshot.get("lesson_active") and re.search(r"let me explain|main samjhaun|main samjhata|main samjhati|apne shabdon mein|in my own words", low):
            return _empty_plan("teach_back", reply_language=lang)
        if snapshot.get("lesson_active") and re.search(r"(phir se|dobara|again|properly|achhe se|picture|diagram|tasveer|kahani|story|visual|"
                                                        r"draw|chitra|samajh nahi aa raha).*(samjha|explain|sikha|batao|dikhao|teach)|"
                                                        r"(samjha|explain|teach|sikha)\w*.*(picture|diagram|story|kahani|properly|again|phir se|dobara|visual)", low):
            return _empty_plan("explain", reply_language=lang)
        intent, arg = S._intent(text)
        mapping = {"topic": ("start_topic", {"concept": arg}), "context": ("example", {"context": arg}),
                   "lang_hi": ("set_language", {"language": "hinglish"}), "lang_en": ("set_language", {"language": "en"})}
        if intent in mapping:
            action, extra = mapping[intent]
            return _empty_plan(action, reply_language=lang, **extra)
        if intent:
            return _empty_plan(intent, reply_language=lang)
        # no fixed phrase matched: understand by meaning before falling back (a spoken number in a lesson is an answer)
        if not (snapshot.get("lesson_active") and read(text).answer is not None):
            m = INT.match("student", text)
            if m and m[0] in ACTIONS["student"] and not (m[0] in ("explain", "teach_back", "repeat", "hint", "simpler", "why", "show_solution", "dont_know")
                                                          and not snapshot.get("lesson_active")):
                return _empty_plan(m[0], reply_language=lang, guessed=True if m[1] < GUESS_BELOW else None)
        if not snapshot.get("lesson_active"):
            topic = curriculum.match_topic(text)
            return _empty_plan("start_topic", concept=topic, reply_language=lang,
                               guessed=True if (topic is None and len(text.split()) >= 4) else None)
        return _empty_plan("answer", reply_language=lang)
    if role == "teacher":
        if re.search(r"heat ?map|हीटमैप", low):
            return _empty_plan("navigate", view="heatmap", reply_language=lang)
        if re.search(r"oral|viva|मौखिक", low):
            return _empty_plan("oral_assessment", concept=curriculum.match_topic(text), reply_language=lang)
        if re.search(r"practice|worksheet|homework|exercise|अभ्यास", low):
            return _empty_plan("practice_set", concept=curriculum.match_topic(text), reply_language=lang)
        if re.search(r"demo class|load demo|simulated", low):
            return _empty_plan("load_demo", reply_language=lang)
        if re.search(r"what can you do|help me use|kya kar sakte", low):
            return _empty_plan("help", reply_language=lang)
        m = INT.match("teacher", text)                # by meaning, before the default
        if m and m[0] in ACTIONS["teacher"]:
            return _empty_plan(m[0], reply_language=lang, guessed=True if m[1] < GUESS_BELOW else None)
        return _empty_plan("class_question", reply_language=lang, guessed=True)
    # parent
    if re.search(r"\b(home|ghar|help (him|her|my)|kya karein|kaise madad|activity)\b|घर", low):
        return _empty_plan("home_activities", reply_language=lang)
    if re.search(r"report|dashboard|dikhao|show me", low):
        return _empty_plan("navigate", view="report", reply_language=lang)
    m = INT.match("parent", text)                     # by meaning, before the default
    if m and m[0] in ACTIONS["parent"]:
        return _empty_plan(m[0], reply_language=lang, guessed=True if m[1] < GUESS_BELOW else None)
    return _empty_plan("child_question", reply_language=lang, guessed=True)


YES_RE = re.compile(r"^\W*(haan|haa|han|ha|yes|yeah|yep|ji|ji haan|haan ji|sahi|theek hai|thik hai|ok|okay|bilkul|"
                    r"bhej do|bhejo|send( it)?|kar do|hata do|confirm)\b|^\W*(हाँ|हां|जी|ठीक है|भेज दो|बिल्कुल)", re.I)
NO_RE = re.compile(r"^\W*(nahi|nahin|nai|no|nope|mat|ruko|cancel|rehne do|mat bhejo)\b|^\W*(नहीं|नही|मत|रुको)", re.I)
ADD_MORE_RE = re.compile(r"^\W*(aur (yeh|ye|ek baat|haan)?\s*(bhi)?\s*(bolna|batana|bata dena|bol dena|kehna)?\s*(ki|ke)?|"
                         r"and also( tell (them|her|him))?( that)?|also( say| tell them)?( that)?|"
                         r"और (यह|ये)?\s*(भी)?\s*(कि)?)\b", re.I)
SLOW_RE = re.compile(r"dheere|dhire|slow|slowly|aaram se|धीरे", re.I)
FAST_RE = re.compile(r"\b(tez|jaldi|faster|speed up|quick)\b.*\b(bol|speak|talk)|\b(bol|speak|talk)\w*\b.*\b(tez|faster)\b|तेज़", re.I)
SPEECH_RE = re.compile(r"pronunc|uchchar|uchar|उच्चारण|speaking|speak (better|clearly|english)|bolne ki practice|"
                       r"bolna (seekh|sikh)|fluency|expression|padhkar|read aloud|reading practice|tongue twister|bolna sikhao", re.I)
STOP_RE = re.compile(r"\b(stop|bas|band karo|khatam|enough|that's all|rok do|baad mein)\b|बस|बंद|खत्म", re.I)
NEXT_RE = re.compile(r"\b(next|agla|agli|another|ek aur|doosra|dusra|skip|change)\b|अगला|अगली|दूसरा", re.I)
MSG_TEACHER_RE = re.compile(r"(teacher|sir|madam|ma'?am|मैडम|सर|टीचर|class teacher)\s*(ko|se|ji ko|को|से)?\s*.*"
                            r"(bata|bol|keh|kah|tell|inform|complain|shikayat|message|बता|बोल|कह|शिकायत)|"
                            r"(complain|shikayat|feedback|शिकायत)|"
                            # English word order: "please tell the teacher that ...", "let his maths teacher know ..."
                            r"\b(tell|inform|message|let|ask|write to)\b.{0,25}\b(teacher|sir|madam|ma'?am)\b", re.I)
MSG_PARENT_RE = re.compile(r"(parent|papa|mummy|maa|father|mother|पापा|मम्मी|पेरेंट)\s*(ko|se|को)?\s*.*(bata|bol|keh|tell|inform|message|बता|बोल)", re.I)
READ_MSG_RE = re.compile(r"(message|sandesh|shikayat|complain|feedback|मैसेज|संदेश).*(suna|padh|read|dikha|kya|aaya|hai)|"
                         r"(suna|read|padh)\w*\s.*(message|मैसेज)|koi message|any message", re.I)
REPLY_RE = re.compile(r"(jawab|reply|answer|जवाब).*(aaya|aya|kya|hai)|teacher ne kya kaha|teacher.*(message|मैसेज).*(suna|aaya)|"
                      r"message suna", re.I)
RECORD_RE = re.compile(r"(record|रिकॉर्ड).*(awaaz|aawaz|awaz|voice|आवाज़|आवाज)|(awaaz|aawaz|awaz|voice|आवाज़|आवाज).*(record|रिकॉर्ड|"
                       r"bana|clone|use)|meri awaaz mein", re.I)
PHRASE_RE = re.compile(r"(phrase|catchphrase|shabd|word|line|tagline|फ्रेज|शब्द).*(add|jod|save|yaad|जोड़)|"
                       r"(add|jod|save|जोड़).*(phrase|shabd|word|line|फ्रेज|शब्द)", re.I)
REMOVE_PHRASE_RE = re.compile(r"(phrase|shabd|word|line|फ्रेज|शब्द).*(hata|remove|delete|nikal|हटा)|(hata|remove|delete|हटा).*(phrase|shabd|word|फ्रेज)", re.I)
DELETE_VOICE_RE = re.compile(r"(awaaz|aawaz|awaz|voice|आवाज़|आवाज).*(hata|delete|remove|mita|हटा|मिटा)", re.I)
PREVIEW_RE = re.compile(r"(meri|my)\s+(awaaz|aawaz|awaz|voice|आवाज़)\s*(mein|में|in)?.*(suna|bol|hear|play|sun)|"
                        r"(sound|sun).*(my voice|meri awaaz)", re.I)
LIST_PHRASES_RE = re.compile(r"(phrase|phrases|shabd|awaaz|voice|फ्रेज|आवाज़).*(batao|bataiye|dikhao|kya hai|kaun|list|sunao|which|what)|"
                             r"(which|what|kaun se|kya).*(phrase|phrases|voices)", re.I)
SPEAKING_Q_RE = re.compile(r"bol(ne|ta|ti)|speak|pronunc|uchchar|उच्चारण|fluen|expression|बोल", re.I)
SPEECH_REPORT_RE = re.compile(r"(pronunc|fluency|speaking|bolne|uchchar|उच्चारण|expression).*(class|bachch|students|kaun|kaise|report)|"
                              r"(class|bachch|students|kaun).*(pronunc|fluency|speaking|bolte|uchchar|उच्चारण)", re.I)


_STOP = {"the", "a", "an", "to", "ko", "karo", "kar", "do", "for", "on", "this", "is", "of", "in", "and", "my", "me", "please", "ke", "ki",
         "ka", "liye", "se", "mein", "hai", "open", "start", "shuru"}


def _screen_match(text: str, actions: list[dict]) -> tuple[str, str] | None:
    """Rules fallback for screen actions: the action whose label/keywords share the most meaningful words with the utterance."""
    words = set(re.findall(r"[\w\u0900-\u097F]+", text.lower())) - _STOP
    best, score = None, 0.0
    for a in actions or []:
        keys = set(re.findall(r"[\w\u0900-\u097F]+", " ".join([a.get("label", ""), *a.get("keywords", [])]).lower())) - _STOP
        hit = len(words & keys)
        if not keys or hit < 2:              # two meaningful words in common, so loose sentences do not trigger actions
            continue
        sc = hit / min(len(keys), 4)
        if sc > score:
            best, score = a, sc
    return (best["id"], text) if best and score >= 0.5 else None


def _rules_plan(role: str, text: str, snapshot: dict) -> dict:
    """Without a model: the few generic intents first (yes/no to a pending question, speed), then each role's rules."""
    low = text.lower()
    lang = "hinglish" if (_speaks_hindi(text) or LANG.detect(text) in ("hinglish", "hi")) else "en"   # phrasebook: Roman Hinglish
    words = len(text.split())
    hit = _screen_match(text, snapshot.get("screen_actions"))
    if hit and not snapshot.get("pending_confirmation"):
        return _empty_plan("ui_action", ui_action=hit[0], ui_args=hit[1], reply_language=lang)
    if role != "student" and snapshot.get("pending_confirmation") and words <= 6:
        if NO_RE.search(text):
            return _empty_plan("cancel", reply_language=lang)
        if YES_RE.search(text):
            return _empty_plan("confirm", reply_language=lang)
    pend = snapshot.get("pending_confirmation")
    if role != "student" and pend and pend.get("kind") == "send" and ADD_MORE_RE.search(text):
        more = ADD_MORE_RE.sub("", text, count=1).strip(" ,.")
        return _empty_plan("message_teacher" if role == "parent" else "message_parent", message=more,
                           student=pend.get("student"), reply_language=lang)
    if words <= 8 and SLOW_RE.search(low) and re.search(r"bol|speak|talk|बोल", low):
        return _empty_plan("slower", reply_language=lang)
    if words <= 8 and FAST_RE.search(low):
        return _empty_plan("faster", reply_language=lang)
    if role == "student":
        if snapshot.get("speech_task"):
            if STOP_RE.search(low) and words <= 6:
                return _empty_plan("stop", reply_language=lang)
            if NEXT_RE.search(low) and words <= 5:
                return _empty_plan("speech_practice", reply_language=lang)
            if not (curriculum.match_topic(text) and S._intent(text)[0] == "topic"):
                return _empty_plan("speech_attempt", reply_language=lang)
        if SPEECH_RE.search(low):
            focus = next((f for f, pat in (("pronunciation", r"pronunc|uchchar|उच्चारण"), ("fluency", r"fluen|ruk"),
                                           ("expressiveness", r"express|bhaav"), ("coherence", r"explain|samjha"),
                                           ("articulation", r"twister|clear|saaf")) if re.search(pat, low)), "any")
            return _empty_plan("speech_practice", speech_focus=focus, reply_language=lang)
        return _role_rules(role, text, snapshot)
    if role == "teacher":
        if DELETE_VOICE_RE.search(low):
            return _empty_plan("voice_settings", voice_op="delete_voice", reply_language=lang)
        if REMOVE_PHRASE_RE.search(low):
            return _empty_plan("remove_phrase", reply_language=lang)
        if PHRASE_RE.search(low):
            moment = next((m for m, pat in (("praise", r"praise|taareef|tareef|shabaash|sahi jawab"),
                                            ("encourage", r"encourag|himmat|galti|mistake"), ("greeting", r"greet|shuru|namaste|hello"),
                                            ("goodbye", r"bye|end|aakhir|alvida"), ("hint", r"hint")) if re.search(pat, low)), "any")
            return _empty_plan("add_phrase", moment=moment, reply_language=lang)
        if PREVIEW_RE.search(low):
            return _empty_plan("preview_voice", reply_language=lang)
        if RECORD_RE.search(low):
            return _empty_plan("record_voice", reply_language=lang)
        if LIST_PHRASES_RE.search(low):
            return _empty_plan("list_phrases", reply_language=lang)
        if READ_MSG_RE.search(low):
            return _empty_plan("read_messages", reply_language=lang)
        if MSG_PARENT_RE.search(low):
            st = re.search(r"([A-Za-zऀ-ॿ]+)\s+(?:ke|ki|ka|के|की|का)\s+(?:parent|papa|mummy|maa|father|mother|पापा|मम्मी)", text, re.I)
            body = re.search(r"(?:bolo|batao|bata do|bata dijiye|bol do|keh do|kehna|bolna|tell (?:them|him|her)|inform (?:them|him|her))"
                             r"\s+(?:ki|that|कि)?\s*(.+)|(?:बोलो|बताओ|बता दो)\s+(?:कि)?\s*(.+)", text, re.I)
            return _empty_plan("message_parent", student=st.group(1) if st else None,
                               message=(body.group(1) or body.group(2)).strip() if body else None, reply_language=lang)
        if SPEECH_REPORT_RE.search(low):
            return _empty_plan("speech_report", reply_language=lang)
        return _role_rules(role, text, snapshot)
    if REPLY_RE.search(low):
        return _empty_plan("check_replies", reply_language=lang)
    if MSG_TEACHER_RE.search(low):
        body = re.split(r"(?<!\S)(?:ki|that|कि|के लिए कि)(?!\S)", text, maxsplit=1)
        kind, urgency = MSG.guess_kind(text)
        return _empty_plan("message_teacher", message=body[1].strip() if len(body) > 1 and len(body[1].split()) >= 2 else text,
                           message_kind=kind, urgency=urgency, reply_language=lang)
    return _role_rules(role, text, snapshot)


def _fast_answer(role: str, text: str, snapshot: dict) -> bool:
    """A bare spoken number during a lesson is an answer; no need to ask the model."""
    if role != "student" or not snapshot.get("lesson_active") or snapshot.get("speech_task"):
        return False
    words = text.split()
    return 0 < len(words) <= 5 and read(text).answer is not None and S._intent(text) == (None, None)


def understand(role: str, user: dict, text: str, alternatives: list[str], detected: str | None, snapshot: dict,
               history: list[dict], view: str | None) -> tuple[dict, str, str | None]:
    """-> (plan, source, error). source is 'fast', 'llm' or 'rules'."""
    if _fast_answer(role, text, snapshot):
        return _empty_plan("answer", reply_language="hinglish" if _speaks_hindi(text) else "en"), "fast", None
    if llm.available("agent"):
        try:
            return _llm_plan(role, user, text, alternatives, detected, snapshot, history, view), "llm", None
        except Exception as e:                 # never lose a turn to a model hiccup
            _log.warning("agent understand failed, using rules: %s", str(e)[:300])
            return _rules_plan(role, text, snapshot), "rules", str(e)[:200]
    return _rules_plan(role, text, snapshot), "rules", None


def numbers_locked(say: str, *sources) -> bool:
    """Every number in `say` must occur somewhere in the evidence it was written from."""
    allowed = set()
    for s in sources:
        allowed.update(NUM.findall(s if isinstance(s, str) else json.dumps(s, ensure_ascii=False, default=str)))
    return set(NUM.findall(say or "")) <= allowed


# --------------------------------------------------------------------------- execution

HELP = {
    "teacher": ("Ask me anything about your class, in any language: who is struggling, which misconceptions I have "
                "confirmed, prerequisite gaps, one student's progress, or how your students speak. I can make a practice "
                "set or an oral test, read you parents' messages and send your reply, and record your voice so Guru "
                "teaches in it, with your own favourite phrases. Just say it."),
    "parent": ("Ask me how your child is doing, what they are learning, which mistakes keep coming back, how they speak, "
               "or how you can help at home. You can also tell me anything for the teacher, a complaint, feedback or a "
               "question, and I will pass it on. Speak in Hindi, English or both."),
}
HELP_HI = {
    "teacher": ("Apni class ke baare mein kuch bhi poochiye, kisi bhi bhasha mein: kaun peeche hai, kaun si galtiyan pakki "
                "hain, kisi ek bachche ki pragati, ya bachche kaise bolte hain. Main practice sawaal ya oral test bana sakti "
                "hoon, parents ke message suna sakti hoon aur aapka jawab bhej sakti hoon, aur aapki awaaz record karke Guru "
                "ko aapki awaaz aur aapke pasandeeda shabdon mein padha sakti hoon. Bas boliye."),
    "parent": ("Poochiye ki bachcha kaisa kar raha hai, kya seekh raha hai, kaun si galti baar baar hoti hai, kaise bolta "
               "hai, ya ghar par kaise madad karein. Teacher ko kuch bhi batana ho, shikayat, sujhav ya sawaal, mujhe boliye, "
               "main pahuncha dungi."),
}


def _hi(lang: str | None) -> bool:
    return (lang or "en") != "en"


def _out(role: str, say: str, lang: str, plan: dict, source: str, error: str | None, *, navigate: dict | None = None,
         data: dict | None = None, extra: dict | None = None, style: str | None = None) -> dict:
    return {"role": role, "say": say, "speak": verbalize(say, lang), "lang": lang, "tts_style": style,
            "navigate": navigate, "data": data,
            "understood": {"action": plan["action"], "source": source, "error": error,
                           "args": {k: v for k, v in plan.items() if k not in ("action", "say") and v is not None}},
            **(extra or {})}


# ---- small per-user state: pending confirmations, speaking task, voice speed

def _pending_key(role: str, uid: str) -> str:
    return f"agent:pending:{role}:{uid}"


def get_pending(db: DB, role: str, uid: str) -> dict | None:
    p = db.get_kv(_pending_key(role, uid))
    if p and time.time() - p.get("ts", 0) > PENDING_TTL:
        db.set_kv(_pending_key(role, uid), None)
        return None
    return p


def set_pending(db: DB, role: str, uid: str, p: dict | None) -> None:
    db.set_kv(_pending_key(role, uid), {**p, "ts": time.time()} if p else None)


def speed_of(db: DB, role: str, uid: str) -> float:
    return db.get_kv(f"voice:speed:{role}:{uid}") or 1.0


def _set_speed(db: DB, role: str, uid: str, faster: bool) -> float:
    cur = speed_of(db, role, uid)
    new = VP.snap_speed(cur + (0.2 if faster else -0.2))
    db.set_kv(f"voice:speed:{role}:{uid}", new)
    return new


def _speed_say(new: float, faster: bool, lang: str) -> str:
    hi = _hi(lang)
    if faster:
        return ("Theek hai, ab thoda tez bolungi." if new > 1.0 else "Theek hai, ab normal raftaar se bolungi.") if hi else \
            ("Okay, I'll speak a bit faster now." if new > 1.0 else "Okay, back to my normal pace.")
    return ("Theek hai, ab dheere dheere bolungi." if new < 1.0 else "Theek hai, ab normal raftaar se bolungi.") if hi else \
        ("Okay, I'll speak more slowly now." if new < 1.0 else "Okay, back to my normal pace.")


def _speech_key(sid: str) -> str:
    return f"speech:task:{sid}"


def _last_assistant(db: DB, role: str, uid: str) -> str | None:
    for h in reversed(users.history(db, role, uid, 6)):
        if h["speaker"] in ("assistant", "guru"):
            return h["text"]
    return None


# ---- confirmations shared by teachers and parents

def _send_pending(db: DB, p: dict, lang: str) -> str:
    hi = _hi(lang)
    m = MSG.send(db, student_id=p["student_id"], parent_id=p["parent_id"], direction=p["direction"], text=p["text"],
                 kind=p.get("msg_kind"), urgency=p.get("urgency"), summary=p.get("summary"), lang=lang,
                 teacher_id=p.get("teacher_id"), reply_to=p.get("reply_to"))
    if p["direction"] == "to_teacher":
        return ("Bhej diya. Teacher ko aapka message mil jaayega, aur jawab aate hi main aapko bata dungi." if hi
                else "Sent. Your message will reach the teacher, and I'll tell you as soon as they reply.") + \
            (" Ise zaroori bataya gaya hai." if hi and m["urgency"] == "urgent" else " I marked it urgent." if m["urgency"] == "urgent" else "")
    return (f"Bhej diya. {m['parent']} ji ko aapka message mil jaayega." if hi
            else f"Sent. {m['parent']} will get your message.")


def _confirm(db: DB, role: str, uid: str, plan: dict, source: str, error: str | None, yes: bool) -> dict | None:
    p = get_pending(db, role, uid)
    lang = plan.get("reply_language") or "en"
    hi = _hi(lang)
    if not p:
        return None
    set_pending(db, role, uid, None)
    if not yes:
        return _out(role, "Theek hai, nahi bheja." if hi and p["kind"] == "send" else "Theek hai, rehne diya." if hi
                    else "Okay, I didn't send it." if p["kind"] == "send" else "Okay, I've left it as it is.",
                    lang, plan, source, error)
    if p["kind"] == "send":
        return _out(role, _send_pending(db, p, lang), lang, plan, source, error, data={"sent": True})
    if p["kind"].startswith("school:"):
        r = SV.confirm(db, uid, p, hi)
        return _out(role, r["say"], lang, plan, source, error, data=r.get("data"))
    if p["kind"] == "delete_voice":
        VP.delete(db, p["persona_id"])
        return _out(role, "Aapki awaaz aur recording hata di gayi hai." if hi else "Your voice and its recording have been deleted.",
                    lang, plan, source, error, data={"voices_changed": True})
    return None


def _queue_message(db: DB, role: str, uid: str, base: dict, text: str, lang: str) -> str:
    """Start, or add to, a message waiting for "bhej doon?"."""
    hi = _hi(lang)
    p = get_pending(db, role, uid)
    if p and p.get("kind") == "send" and p.get("student_id") == base["student_id"] and p.get("direction") == base["direction"]:
        p["text"] = f"{p['text'].rstrip('. ')}. {text}"
        set_pending(db, role, uid, p)
        return (f"Jod diya. Poora message: {p['text']}. Bhej doon?" if hi else f"Added. The whole message: {p['text']}. Shall I send it?")
    set_pending(db, role, uid, {**base, "kind": "send", "text": text})
    if base["direction"] == "to_teacher":
        return (f"Main teacher ko yeh bata dungi: {text}. Bhej doon? Kuch aur jodna ho toh woh bhi boliye." if hi
                else f"I'll tell the teacher: {text}. Shall I send it? You can add more first if you like.")
    return (f"Main {base['student_name']} ke parent ko yeh bhejungi: {text}. Bhej doon?" if hi
            else f"I'll send this to {base['student_name']}'s parent: {text}. Shall I send it?")


# ---- student

def _persona_for(db: DB, subject: str) -> dict | None:
    return VP.active_for(db, subject) or (VP.active_for(db, "general") if subject != "general" else None)


def _flavour_reply(db: DB, sid: str, reply: dict, p: dict | None, greeting: bool) -> dict:
    """Put the teacher's own phrase around Guru's reply at the right moment, and say whose voice it is."""
    if not p:
        return reply
    moment = "greeting" if greeting else VP.moment_of(reply)
    last = db.get_kv(f"persona:last:{sid}")
    say, used = VP.flavour(reply["say"], moment, p["phrases"], reply.get("lang", "en"),
                           seed=f"{sid}:{reply['say']}:{moment}", last=last)
    if used:
        db.set_kv(f"persona:last:{sid}", used)
        added = say.replace(reply["say"], "").strip()
        lanes = reply.get("lanes") or []
        if lanes:
            if moment == "goodbye":
                lanes[-1] = {**lanes[-1], "text": f"{lanes[-1]['text']} {added}"}
            else:
                lanes[0] = {**lanes[0], "text": f"{added} {lanes[0]['text']}"}
        reply = {**reply, "say": say, "lanes": lanes, "phrase_used": used}
    return {**reply, "voice": VP.public(p), "persona_id": p["id"]}


def _ui(role: str, plan: dict, source: str, error: str | None) -> dict:
    """Do something on the screen: the browser runs the registered action (press, open, switch, download, mode)."""
    lang = plan.get("reply_language") or "en"
    say = plan.get("say") or ("Theek hai." if _hi(lang) else "Okay.")
    return _out(role, say, lang, plan, source, error, extra={"ui_action": {"id": plan.get("ui_action"), "args": plan.get("ui_args")}})


def _school(db: DB, role: str, uid: str, text: str, plan: dict, source: str, error: str | None, child_id: str | None = None) -> dict:
    """Classroom-management actions (school layer); changes wait for a spoken yes through the pending flow."""
    lang = plan.get("reply_language") or "en"
    r = SV.handle(db, role, uid, plan["action"], text, lang, child_id=child_id)
    if r.get("pending"):
        set_pending(db, role, uid, r["pending"])
    return _out(role, r["say"], lang, plan, source, error, navigate=r.get("navigate"), data=r.get("data"))


def _student(db: DB, sid: str, text: str, alternatives: list[str], plan: dict, source: str, error: str | None,
             features: dict | None = None) -> dict:
    a = plan["action"]
    lang_pref = plan.get("reply_language") or "en"
    if a == "ui_action":
        return _ui("student", plan, source, error)
    if a in SV.ACTIONS["student"]:
        return _school(db, "student", sid, text, plan, source, error)
    if a in ("slower", "faster"):
        new = _set_speed(db, "student", sid, a == "faster")
        return _out("student", _speed_say(new, a == "faster", lang_pref), lang_pref, plan, source, error)
    task = db.get_kv(_speech_key(sid))
    if a in ("speech_practice", "speech_attempt") or (task and a == "stop"):
        return _speech(db, sid, text, alternatives, plan, source, error, features, task)
    if task and a in ("start_topic", "answer", "progress", "navigate"):
        db.set_kv(_speech_key(sid), None)          # moving on from speaking practice
    lesson = S.Lesson(db, sid)
    args = {**plan}
    if a == "explain":                          # "explain this like I'm in Class 5"
        g = re.search(r"(?:class|kaksha|grade)\s*(\d{1,2})", text.lower())
        if g:
            args["grade"] = int(g.group(1))
    reply = lesson.act(a, args, text, None, alternatives or None)
    lang = reply.get("lang", "en")
    reply = _flavour_reply(db, sid, reply, _persona_for(db, "maths"), greeting=a == "start_topic")
    nav = reply.pop("navigate", None) or (plan.get("view") if a == "navigate" else None)
    style = "excited" if (reply.get("move") or {}).get("action") == "advance" else None
    _observe_lesson_speech(db, sid, text, alternatives, features, lang)
    return {**reply, "role": "student", "speak": verbalize(reply["say"], lang), "tts_style": style,
            "navigate": {"view": nav} if nav else None,
            "understood": {"action": a, "source": source, "error": error,
                           "args": {k: v for k, v in plan.items() if k not in ("action", "say") and v is not None}}}


def _observe_lesson_speech(db: DB, sid: str, text: str, alternatives: list[str], features: dict | None, lang: str) -> None:
    """Longer things a student says in lessons (explanations, doubts) also show how they speak; kept for trends."""
    if not features or (features.get("voiced_secs") or 0) < 2.0 or len(SA.words(text)) < 4:
        return
    try:
        res = SA.score(None, text, alternatives, features, lang)
        if any(v is not None for v in res["scores"].values()):
            SA.save(db, sid, "lesson", None, text, res)
    except Exception:
        pass                                          # observing must never break a lesson turn


TASK_INTRO = {
    "read": ("Read this aloud, clearly: ", "Yeh line saaf saaf, zor se padho: "),
    "twister": ("A tongue twister for clear speech. Say it clearly, then a little faster: ",
                "Saaf bolne ke liye ek tongue twister. Pehle saaf, phir thoda tez bolo: "),
    "expressive": ("Read this with feeling, as if it is really happening: ", "Ise bhaav ke saath padho, jaise sach mein ho raha ho: "),
    "explain": ("Answer in your own words: ", "Apne shabdon mein bolo: "),
    "words": ("Say these words after me: ", "Mere baad yeh shabd bolo: "),
}


def _task_say(task: dict, lang: str) -> str:
    return TASK_INTRO[task["kind"]][_hi(lang)] + task["text"]


def _speech(db: DB, sid: str, text: str, alternatives: list[str], plan: dict, source: str, error: str | None,
            features: dict | None, task: dict | None) -> dict:
    st = db.one("SELECT language FROM students WHERE id=?", (sid,)) or {}
    lang = plan.get("reply_language") or ("hinglish" if st.get("language") in ("hi", "hinglish") else "en")
    hi = _hi(lang)
    a = plan["action"]
    if a == "stop":
        db.set_kv(_speech_key(sid), None)
        prof = SA.profile(db, sid)
        say = ("Theek hai, speaking practice yahin rokte hain. Aaj bahut accha kiya!" if hi
               else "Okay, let's stop speaking practice here. Well done today!")
        return _speech_out(db, sid, say, lang, plan, source, error, None, None, None, prof)
    if a == "speech_practice" or not task:
        new = SA.pick_task(db, sid, plan.get("speech_focus"), lang)
        db.set_kv(_speech_key(sid), new)
        intro = ("Chalo bolne ki practice karte hain. Main sununga aur bataunga kya accha tha aur kya behtar ho sakta hai. "
                 if hi else "Let's practise speaking. I'll listen and tell you what was good and what to improve. ")
        say = (intro if a == "speech_practice" and not task else "") + _task_say(new, lang)
        return _speech_out(db, sid, say, lang, plan, source, error, new, None, None, SA.profile(db, sid))
    # an attempt at the open task
    result = SA.score(task, text, alternatives, features, lang)
    SA.save(db, sid, "practice", task, text, result)
    result["heard"] = text
    tip = SA.coach(result, lang)
    if not any(v is not None for v in result["scores"].values()):
        return _speech_out(db, sid, tip["say"] + " " + _task_say(task, lang), lang, plan, source, error, task, result, tip,
                           SA.profile(db, sid))
    if tip["model_words"] and task["kind"] != "words":
        nxt = SA.words_task(tip["model_words"])
        say = tip["say"]
    else:
        nxt = SA.pick_task(db, sid, task["focus"] if task["kind"] != "words" else "any", lang)
        say = f"{tip['say']} {'Agla' if hi else 'Next'}: {_task_say(nxt, lang)}"
    db.set_kv(_speech_key(sid), nxt)
    return _speech_out(db, sid, say, lang, plan, source, error, nxt, result, tip, SA.profile(db, sid))


def _speech_out(db, sid, say, lang, plan, source, error, task, result, tip, prof) -> dict:
    p = None
    if task:
        p = _persona_for(db, "english" if task.get("lang") == "en" else "maths")
    out = _out("student", say, lang, plan, source, error, navigate={"view": "speaking"},
               data={"speech": {"task": task, "result": result, "coach": tip, "profile": prof}})
    if p:
        out.update(voice=VP.public(p), persona_id=p["id"])
    return out


# ---- teacher

def _demo_job() -> str:
    from ..guru import routes as GR

    job = uuid.uuid4().hex[:8]
    GR.db.set_kv(f"guru:job:{job}", {"status": "running", "done": 0, "total": 42})
    threading.Thread(target=GR._seed_demo, args=(job, 42), daemon=True).start()
    return job


def _speech_sentence(sp: dict, lang: str) -> str:
    hi = _hi(lang)
    if not sp["students_with_speech_data"]:
        return ("Abhi kisi bachche ne speaking practice nahi ki hai. Bachche Guru se kahein: meri pronunciation check karo." if hi
                else "No student has done speaking practice yet. Students can just tell Guru: check my pronunciation.")
    avg = {d: v for d, v in sp["class_average"].items() if v is not None}
    weak = min(avg, key=avg.get)
    strong = max(avg, key=avg.get)
    out = (f"{sp['students_with_speech_data']} bachchon ka speaking data hai. Class sabse acchi {SA.NAMES[strong][1]} mein hai, "
           f"{avg[strong]} out of 100, aur sabse kamzor {SA.NAMES[weak][1]} mein, {avg[weak]}." if hi else
           f"I have speaking data for {sp['students_with_speech_data']} students. The class is strongest in {SA.NAMES[strong][0]}, "
           f"{avg[strong]} out of 100, and weakest in {SA.NAMES[weak][0]}, {avg[weak]}.")
    if sp["needs_help"]:
        names = ", ".join(f"{n['student']} ({SA.NAMES[n['weakest_skill']][1 if hi else 0]})" for n in sp["needs_help"][:3])
        out += (f" Inhe madad chahiye: {names}." if hi else f" Needing help: {names}.")
    return out


def _teacher(db: DB, uid: str, text: str, plan: dict, source: str, error: str | None, ov: dict, snap: dict) -> dict:
    a = plan["action"]
    lang = plan.get("reply_language") or "en"
    hi = _hi(lang)
    llm_say = plan.get("say") if source == "llm" else None
    locked = llm_say and numbers_locked(llm_say, snap, text)
    if a == "ui_action":
        return _ui("teacher", plan, source, error)
    if a not in ("confirm", "cancel", "navigate", "help", "repeat", "slower", "faster") and SV.awaiting_names(db, uid):
        r = SV.take_names(db, uid, text, hi)          # "Unke naam boliye" -> "Riya, Kabir, Asha" (read back, yes needed)
        if r:
            if r.get("pending"):
                set_pending(db, "teacher", uid, r["pending"])
            return _out("teacher", r["say"], lang, {**plan, "action": "enrol_students"}, source, error, navigate=r.get("navigate"))
    if a in SV.ACTIONS["teacher"]:
        return _school(db, "teacher", uid, text, plan, source, error)
    if a in ("confirm", "cancel"):
        out = _confirm(db, "teacher", uid, plan, source, error, a == "confirm")
        if out:
            return out
        return _out("teacher", "Abhi kuch confirm karne ko nahi hai." if hi else "There's nothing waiting for a yes right now.",
                    lang, plan, source, error)
    if a in ("slower", "faster"):
        new = _set_speed(db, "teacher", uid, a == "faster")
        return _out("teacher", _speed_say(new, a == "faster", lang), lang, plan, source, error)
    if a == "repeat":
        return _out("teacher", _last_assistant(db, "teacher", uid) or (HELP_HI if hi else HELP)["teacher"],
                    lang, plan, source, error)
    if a == "class_question":
        if locked:
            return _out("teacher", llm_say, lang, plan, source, error)
        ans = TS.ask(db, text)
        nav = {"view": "student", "id": ans["data"]["id"]} if ans["intent"] == "student" else None
        data = {"intent": ans["intent"], "result": ans["data"]}
        if ans["intent"] == "simulate":                # "what happens if I spend 20 minutes on fractions?"
            nav, data["simulation"] = {"view": "studio"}, ans["data"]["simulation"]
        return _out("teacher", ans["answer"], "en", plan, source, error, navigate=nav, data=data)
    if a == "student_report":
        st = tools.find_student(db, plan.get("student") or text, [{"id": s["id"], "name": s["name"]} for s in ov["roster"]]) \
            or tools.find_student(db, plan.get("student") or text)
        if not st:
            return _out("teacher", f"I couldn't find a student called {plan.get('student') or 'that'}. Could you say the name again?",
                        "en", plan, source, error)
        row = next((r for r in snap["students"] if r["name"] == st["name"]), None)
        say = llm_say if locked else (tools.student_sentence(row) if row else f"{st['name']} hasn't had a Guru lesson yet.")
        return _out("teacher", say, lang if locked else "en", plan, source, error, navigate={"view": "student", "id": st["id"]})
    if a == "practice_set":
        concept = plan.get("concept") or (ov["concepts"][0]["concept_id"] if ov["concepts"] else "m-frac-add")
        group = plan.get("group") or "support"
        n = max(1, min(plan.get("count") or 5, 12))
        ps = TS.practice_set(db, concept, group, n, lang="hinglish" if lang != "en" else "en")
        first = ps["items"][0]["question"] if ps["items"] else ""
        say = (f"I've made {n} {group} questions on {ps['concept'].lower()}, with computed answers, on your screen. "
               f"The first one: {first}")
        return _out("teacher", say, "en", plan, source, error, navigate={"view": "practice"}, data={"practice": ps})
    if a == "oral_assessment":
        concept = plan.get("concept") or (ov["concepts"][0]["concept_id"] if ov["concepts"] else "m-frac-add")
        oral = TS.oral_assessment(concept, 4, "hinglish" if lang != "en" else "en")
        say = (f"Here is an oral test on {curriculum.BY_ID[concept]['name'].lower()}. "
               + (f"Start with: {oral[0]['question']} If the student says {oral[0]['if_student_says']}, "
                  f"it suggests {oral[0]['that_means'].lower()}." if oral else ""))
        return _out("teacher", say, "en", plan, source, error, navigate={"view": "practice"}, data={"oral": oral, "concept": concept})
    if a == "load_demo":
        job = _demo_job()
        return _out("teacher", "Loading a demo class of 42 simulated students. It takes about a minute; they are clearly marked as demo data.",
                    "en", plan, source, error, data={"demo_job": job})
    if a == "read_messages":
        msgs = MSG.for_teacher(db, unread_only=True) or MSG.for_teacher(db, limit=3)
        MSG.mark_read(db, [m["id"] for m in msgs[:3]])
        return _out("teacher", MSG.spoken_list(msgs, lang), lang, plan, source, error, data={"messages": msgs[:5]})
    if a == "message_parent":
        st = tools.find_student(db, plan.get("student") or text)
        if not st:
            return _out("teacher", "Kis bachche ke parent ko bhejna hai? Bachche ka naam boliye." if hi
                        else "Which student's parent should I send it to? Please say the student's name.", lang, plan, source, error)
        parent_id = MSG.latest_parent_of(db, st["id"])
        if not parent_id:
            return _out("teacher", f"{st['name']} ke saath abhi koi parent juda nahi hai." if hi
                        else f"No parent is linked to {st['name']} yet.", lang, plan, source, error)
        body = (plan.get("message") or text).strip()
        MSG.ensure(db)
        last_in = db.one("SELECT id FROM family_messages WHERE student_id=? AND direction='to_teacher' AND status='open' "
                         "ORDER BY id DESC LIMIT 1", (st["id"],))
        say = _queue_message(db, "teacher", uid, {"direction": "to_parent", "student_id": st["id"], "student_name": st["name"],
                                                  "parent_id": parent_id, "teacher_id": uid,
                                                  "reply_to": last_in["id"] if last_in else None}, body, lang)
        return _out("teacher", say, lang, plan, source, error, data={"pending": get_pending(db, "teacher", uid)})
    if a == "speech_report":
        say = llm_say if locked else _speech_sentence(snap["speech"], lang)
        return _out("teacher", say, lang, plan, source, error, data={"speech": snap["speech"]})
    if a in ("record_voice", "add_phrase", "remove_phrase", "list_phrases", "voice_settings", "preview_voice"):
        return _teacher_voice(db, uid, text, plan, source, error)
    if a == "navigate":
        view = plan.get("view") or "studio"
        nav = {"view": view}
        if view == "student":
            st = tools.find_student(db, plan.get("student"))
            nav = {"view": "student", "id": st["id"]} if st else {"view": "studio"}
        say = llm_say if llm_say and numbers_locked(llm_say, snap, text) else ("Khol rahi hoon." if hi else "Opening it now.")
        return _out("teacher", say, lang if llm_say else ("hinglish" if hi else "en"), plan, source, error, navigate=nav)
    if a == "help":
        return _out("teacher", HELP_HI["teacher"] if hi else HELP["teacher"], lang if hi else "en", plan, source, error)
    default = "Maaf kijiye, theek se samajh nahi aaya. Ek baar phir boliye?" if hi else "Sorry, I didn't catch that. Could you say it again?"
    return _out("teacher", llm_say if locked else default, lang, plan, source, error)


MOMENT_HI = {"greeting": "shuruaat mein", "praise": "taareef mein", "encourage": "himmat badhane ke liye",
             "hint": "hint dete waqt", "goodbye": "aakhir mein", "any": "kabhi bhi"}
MOMENT_EN = {"greeting": "when greeting", "praise": "as praise", "encourage": "to encourage", "hint": "with hints",
             "goodbye": "when saying goodbye", "any": "now and then"}


def _strip_instruction(text: str) -> str:
    """Fallback phrase extraction when no model is available: "yeh phrase jodo: shabaash sher" -> "shabaash sher"."""
    m = re.search(r"[:\"“‘'](.+?)[\"”’']?\s*$", text)
    if m:
        return m.group(1).strip(" \"'“”‘’")
    t = re.sub(r"(?i)\b(add|jodo|jod do|save|yaad rakho|add karo|phrase|word|shabd|mera|meri|my|ye|yeh|this|please|ki|ko|"
               r"wala|vala|catchphrase|favourite|favorite|use karti hoon|use karta hoon|i use|i say|bolti hoon|bolta hoon)\b", " ", text)
    return re.sub(r"\s+", " ", t).strip(" ,.")


def _teacher_voice(db: DB, uid: str, text: str, plan: dict, source: str, error: str | None) -> dict:
    a = plan["action"]
    lang = plan.get("reply_language") or "en"
    hi = _hi(lang)
    subject = plan.get("subject")
    VP.ensure(db)
    teacher = users.get(db, "teacher", uid) or {}
    p = VP.find(db, uid, subject) if subject else (VP.find(db, uid, "maths") or VP.find(db, uid))
    nav = {"view": "voices"}

    def out(say, **kw):
        return _out("teacher", say, lang, plan, source, error, navigate=kw.pop("navigate", nav), **kw)

    if a == "record_voice":
        p = p or VP.create(db, uid, subject or "maths")
        lines = VP.consent_script(teacher.get("name", ""), p["subject"], "en" if not hi else "hinglish")
        taken = set(int(k) for k in p["meta"].get("takes", {}))
        line = next((i for i in range(len(lines)) if i not in taken), 0)
        intro = ("Chaliye aapki awaaz record karte hain, taaki Guru aapke bachchon se aapki awaaz mein baat kare. Main ek ek "
                 "line sunaungi, mere chup hone ke baad aap wahi line padhiye. Pehli line aapki anumati hai: " if hi else
                 "Let's record your voice so Guru can speak to your students in it. I'll say one line at a time; after I "
                 "stop, read the same line. The first line is your consent: ")
        return out(intro + lines[line], data={"capture": {"kind": "voice_take", "persona_id": p["id"], "line": line,
                                                          "lines": lines}})
    if a == "add_phrase":
        phrase = (plan.get("phrase") or "").strip() or _strip_instruction(text)
        p = p or VP.create(db, uid, subject or "maths")
        try:
            got = VP.add_phrase(db, p["id"], phrase, plan.get("moment") or "any")
        except ValueError as e:
            return out(("Yeh phrase nahi jod payi: " if hi else "I couldn't add that phrase: ") + str(e))
        when = (MOMENT_HI if hi else MOMENT_EN)[got["moment"]]
        say = (f"Jod diya: {got['text']}. Guru ise {when} bolega." if hi else f"Added: {got['text']}. Guru will use it {when}.")
        return out(say, data={"phrase": got, "voices_changed": True}, extra={"voice": VP.public(VP.get(db, p["id"])), "persona_id": p["id"]})
    if a == "remove_phrase":
        if not p:
            return out("Abhi aapka koi phrase save nahi hai." if hi else "You don't have any saved phrases yet.")
        hit = VP.remove_phrase(db, p["id"], plan.get("phrase") or _strip_instruction(text))
        if not hit:
            return out("Woh phrase nahi mila. Kaunsa hatana hai, phir se boliye?" if hi else "I couldn't find that phrase. Which one should I remove?")
        return out((f"Hata diya: {hit['text']}." if hi else f"Removed: {hit['text']}."), data={"voices_changed": True})
    if a == "list_phrases":
        ps = VP.of_teacher(db, uid)
        if not ps:
            return out("Abhi aapki koi awaaz ya phrase save nahi hai. Boliye: meri awaaz record karo." if hi
                       else "You haven't recorded a voice or saved any phrases yet. Just say: record my voice.")
        parts = []
        for v in ps:
            state = ("recorded" if v["has_clone"] else "not recorded yet") if not hi else ("record ho chuki" if v["has_clone"] else "abhi record nahi hui")
            ph = "; ".join(x["text"] for x in v["phrases"][:5])
            parts.append((f"{v['subject']} ki awaaz {state}" if hi else f"Your {v['subject']} voice is {state}")
                         + ((f", phrases: {ph}" if ph else "") if not hi else (f", phrases: {ph}" if ph else "")))
        return out(". ".join(parts) + ".", data={"voices_changed": True})
    if a == "voice_settings":
        op = plan.get("voice_op")
        if not p:
            return out("Pehle apni awaaz record kijiye. Boliye: meri awaaz record karo." if hi
                       else "Record your voice first. Just say: record my voice.")
        if op == "delete_voice":
            set_pending(db, "teacher", uid, {"kind": "delete_voice", "persona_id": p["id"]})
            return out(f"Kya main aapki {p['subject']} wali awaaz, recording aur phrases hamesha ke liye hata doon? Haan ya na?" if hi
                       else f"Shall I permanently delete your {p['subject']} voice, its recording and phrases? Yes or no?")
        if op in ("speak_slower", "speak_faster"):
            p = VP.update(db, p["id"], speed=(p["speed"] or 1.0) + (0.2 if op == "speak_faster" else -0.2))
            return out(("Theek hai, aapki awaaz ab " + ("thoda tez" if p["speed"] > 1 else "dheere" if p["speed"] < 1 else "normal") + " bolegi.")
                       if hi else f"Done. Your voice will now speak {'faster' if p['speed'] > 1 else 'slower' if p['speed'] < 1 else 'at a normal pace'}.",
                       data={"voices_changed": True}, extra={"voice": VP.public(p), "persona_id": p["id"]})
        if subject and subject != p["subject"]:
            p = VP.create(db, uid, subject)
        p = VP.activate(db, p["id"])
        return out((f"Ab {p['subject']} ke sab bachche Guru ko aapki awaaz mein sunenge." if hi
                    else f"From now on, every {p['subject']} student hears Guru in your voice."),
                   data={"voices_changed": True})
    # preview_voice
    if not p:
        return out("Pehle apni awaaz record kijiye. Boliye: meri awaaz record karo." if hi
                   else "Record your voice first. Just say: record my voice.")
    sample = ("Bahut badhiya! Bilkul sahi jawab. Chalo, ab agla sawaal karte hain." if hi
              else "Very good! That's exactly right. Now, let's try the next question.")
    say, _ = VP.flavour(sample, "praise", [{**x, "moment": "praise"} for x in p["phrases"] if x["moment"] in ("praise", "any")]
                        or p["phrases"], lang, seed=str(time.time()))
    note = "" if p["has_clone"] else (" Abhi yeh ek milti-julti awaaz hai; recording poori hone par aapki asli awaaz aayegi." if hi
                                      else " This is a stand-in voice until your recording is finished.")
    return out(say + note, extra={"voice": VP.public(p), "persona_id": p["id"]})


# ---- parent

def _parent(db: DB, parent_id: str, child_id: str | None, text: str, plan: dict, source: str, error: str | None,
            snap: dict | None, kids: list[dict], state: dict) -> dict:
    a = plan["action"]
    lang = plan.get("reply_language") or "en"
    hi = _hi(lang)
    from ..core import family_voice as FV
    if a == "cancel":
        FV.cancel_compose(db, parent_id)
    elif kids and child_id and FV.composing(db, parent_id) and a not in (
            "confirm", "navigate", "ui_action", "help", "repeat", "slower", "faster", "switch_child", "link_child", "talk_to_teacher"):
        r = FV.compose(db, parent_id, child_id, text, lang)        # "teacher se baat karni hai" -> this is the message
        if r:
            set_pending(db, "parent", parent_id, r["pending"])
            return _out("parent", r["say"], lang, plan, source, error, navigate=r.get("navigate"))
    if a in ("confirm", "cancel"):
        out = _confirm(db, "parent", parent_id, plan, source, error, a == "confirm")
        if out:
            return out
        return _out("parent", "Abhi kuch confirm karne ko nahi hai." if hi else "There's nothing waiting for a yes right now.",
                    lang, plan, source, error)
    if a in ("slower", "faster"):
        new = _set_speed(db, "parent", parent_id, a == "faster")
        return _out("parent", _speed_say(new, a == "faster", lang), lang, plan, source, error)
    if a == "repeat":
        return _out("parent", _last_assistant(db, "parent", parent_id) or (HELP_HI if hi else HELP)["parent"], lang, plan, source, error)
    if a == "ui_action":
        return _ui("parent", plan, source, error)
    if a in SV.ACTIONS["parent"] and kids:
        return _school(db, "parent", parent_id, text, plan, source, error, child_id=child_id)
    if not kids or a == "link_child":
        # guided linking first: the child's name and 4-digit school code link at once, a name alone asks the teacher
        r = FV.handle(db, "parent", parent_id, "link_child", text, lang, None)
        return _out("parent", r["say"], lang, plan, source, error, navigate=r.get("navigate"), data=r.get("data"),
                    extra={"child_id": r["data"]["linked"]["id"]} if r.get("data", {}).get("linked") else None)
    if a == "switch_child":
        kid = tools.find_student(db, plan.get("student") or text, kids)
        if kid:
            snap = tools.child_snapshot(db, kid["id"])
            return _out("parent", tools.parent_sentence(snap, lang), lang, plan, source, error,
                        navigate={"view": "report", "child": kid["id"]}, extra={"child_id": kid["id"]})
        names = ", ".join(k["name"] for k in kids)
        return _out("parent", (f"Main sirf in bachchon ke baare mein bata sakti hoon: {names}." if hi
                               else f"I can tell you about {names}."), lang, plan, source, error)
    if a == "message_teacher":
        body = (plan.get("message") or text).strip()
        kid = next(k for k in kids if k["id"] == child_id)
        say = _queue_message(db, "parent", parent_id, {"direction": "to_teacher", "student_id": child_id, "student_name": kid["name"],
                                                       "parent_id": parent_id, "msg_kind": plan.get("message_kind"),
                                                       "urgency": plan.get("urgency"), "summary": plan.get("summary")}, body, lang)
        return _out("parent", say, lang, plan, source, error, data={"pending": get_pending(db, "parent", parent_id)})
    if a == "check_replies":
        new = MSG.unread_replies(db, parent_id)
        if new:
            MSG.mark_read(db, [m["id"] for m in new])
            parts = [(f"Teacher {m['teacher'] or ''} ka message: {m['text']}" if hi else f"Message from {m['teacher'] or 'the teacher'}: {m['text']}")
                     for m in new[:3]]
            return _out("parent", " ".join(parts), lang, plan, source, error, data={"messages": new})
        last = next((m for m in MSG.for_parent(db, parent_id) if m["direction"] == "to_parent"), None)
        sent = next((m for m in MSG.for_parent(db, parent_id) if m["direction"] == "to_teacher"), None)
        say = ("Abhi teacher ka koi naya jawab nahi aaya." if hi else "There's no new reply from the teacher yet.")
        if sent and sent["status"] == "open":
            say += (f" Aapka {sent['when']} wala message pahunch gaya hai." if hi else f" Your message from {sent['when']} has been delivered.")
        if last:
            say += (f" Pichhla jawab tha: {last['text']}" if hi else f" Their last message was: {last['text']}")
        return _out("parent", say, lang, plan, source, error)
    llm_say = plan.get("say") if source == "llm" else None
    locked = bool(llm_say) and numbers_locked(llm_say, state, text)
    if a == "home_activities":
        return _out("parent", llm_say if locked else tools.home_activity_sentence(snap, lang), lang, plan, source, error)
    if a == "navigate":
        return _out("parent", llm_say if locked else ("Report khol rahi hoon." if hi else "Opening the full report."),
                    lang, plan, source, error, navigate={"view": "report", "child": child_id})
    if a == "help":
        return _out("parent", (HELP_HI if hi else HELP)["parent"], lang, plan, source, error)
    if a in ("chitchat", "clarify") and locked:
        return _out("parent", llm_say, lang, plan, source, error)
    if not locked and SPEAKING_Q_RE.search(text):
        return _out("parent", tools.speaking_sentence(snap, lang), lang, plan, source, error)
    return _out("parent", llm_say if locked else (tools.parent_sentence(snap, lang) + SV.school_brief((snap or {}).get("school"), lang)),
                lang, plan, source, error)


# ---- one turn

def handle(db: DB, role: str, user_id: str, text: str, **kw) -> dict:
    """One spoken (or typed) turn from any user, answered in the language they used (and, for students, in the way
    they talk: see guru/style.py)."""
    if role == "student":
        mode = STY.command(text or "")
        if mode:                                            # "dost ki tarah baat karo" / "formal raho" / "jaise pehle"
            STY.set_override(db, user_id, None if mode == "auto" else mode)
            user = users.get(db, role, user_id) or {}
            lang = LANG.reply_code(LANG.detect(text), "en" if user.get("language") == "en" else "hinglish")
            lang = lang if lang in ("en", "hinglish") else "hinglish"
            say = STY.confirm_say(mode, lang)
            users.log(db, role, user_id, "user", text)
            out = _out(role, say, lang, _empty_plan("chitchat", reply_language=lang), "rules", None,
                       data={"talking_style": STY.summary(STY.get(db, user_id))})
            return localize(db, role, user_id, text, out)
        try:
            STY.observe(db, user_id, text)
        except Exception:                                   # style is a nicety; never let it break a turn
            _log.exception("style observe failed")
    out = _handle(db, role, user_id, text, **kw)
    out = _say_no_key(out)
    if role == "student" and out.get("say"):
        out = restyle(db, user_id, out)
    return localize(db, role, user_id, text, out)


NO_KEY_NOTE = {"en": "No API key is configured, so I understand only common requests right now. ",
               "hinglish": "API key configure nahi hai, isliye abhi main sirf aam baatein samajh sakti hoon. "}


def _say_no_key(out: dict) -> dict:
    """The rules brain had to guess (nothing matched): say plainly that understanding any phrasing needs a key."""
    u = out.get("understood") or {}
    if u.get("source") != "rules" or not (u.get("args") or {}).get("guessed") or llm.available("agent") or not out.get("say"):
        return out
    lang = "en" if out.get("lang") == "en" else "hinglish"
    say = NO_KEY_NOTE[lang] + out["say"]
    return {**out, "say": say, "speak": verbalize(say, out.get("lang") or lang), "no_key": True}


def restyle(db: DB, student_id: str, out: dict) -> dict:
    """Say the reply the way this student talks (register, praise words, a friendly word of theirs now and then)."""
    try:
        s = STY.summary(STY.get(db, student_id))
        new = STY.apply(out["say"], s, out.get("lang") or "en", seed=f"{student_id}:{int(time.time() // 30)}")
        if new != out["say"]:
            out = {**out, "say": new, "speak": verbalize(new, out.get("lang") or "en")}
        out["talking_style"] = s["register"]
    except Exception:
        _log.exception("restyle failed")
    return out


def localize(db: DB, role: str, user_id: str, text: str, out: dict) -> dict:
    """The reply in the person's language and script, and speech text each voice pronounces well.

    * They spoke Tamil, Telugu, Bengali, Marathi, Kannada, Malayalam, Gujarati, Punjabi or Odia (or set it as their
      language): a reply written in English/Hinglish is translated (number-locked) when a model is available.
    * They spoke Hindi in Devanagari: a Roman-Hindi reply is shown and spoken in Devanagari.
    * Any Hindi reply gets `speak_deva`, a Devanagari reading for browser Hindi voices (which mangle Roman script).
    """
    from ..guru import lingua
    from ..voice import translit

    try:
        user = users.get(db, role, user_id) or {}
        heard = LANG.detect(text) if len((text or "").split()) >= 2 else None
        target = heard or (user.get("language") if user.get("language") in LANG.ALL else None)
        say = out.get("say") or ""
        said_in = LANG.detect(say)
        if target in LANG.OTHER and said_in != target and say:
            tr = lingua.translate(say, target, "en")
            if tr["translated"]:
                out["say"], out["speak"], out["lang"] = tr["text"], tr["text"], target
        elif target == "hi" and said_in == "hinglish" and say:
            # They wrote Devanagari. A real Hindi translation (numbers kept) when a model is available; otherwise the
            # reply stays in the readable Roman script it was written in. Letter-by-letter transliteration is used only
            # for the browser's Hindi voice (speak_deva below), never shown: it garbles English words ("स्तुदेंत्स").
            tr = lingua.translate(say, "hi", "en")
            if tr["translated"] and LANG.detect(tr["text"]) == "hi":
                out["say"], out["speak"], out["lang"] = tr["text"], tr["text"], "hi"
        final = LANG.detect(out.get("say") or "") or out.get("lang")
        if final in LANG.ALL:
            out["lang"] = final if final != "en" or out.get("lang") not in ("hinglish", "hi") else out.get("lang")
        if out.get("lang") in ("hinglish", "hi") or LANG.detect(out.get("speak") or "") == "hinglish":
            out["speak_deva"] = translit.to_devanagari(out.get("speak") or out.get("say") or "")
        out["tts_lang"] = LANG.BCP.get(out.get("lang"), out.get("tts_lang") or "en-IN")
    except Exception as e:                              # language polish must never lose a reply
        _log.warning("localize failed: %s", e)
    return out


def _handle(db: DB, role: str, user_id: str, text: str, *, alternatives: list[str] | None = None,
            detected_language: str | None = None, view: str | None = None, child_id: str | None = None,
            features: dict | None = None, screen_actions: list[dict] | None = None, page: dict | None = None) -> dict:
    """One spoken (or typed) turn from any user."""
    if role not in ACTIONS:
        raise ValueError(f"unknown role {role}")
    user = users.get(db, role, user_id)
    if not user:
        raise KeyError(user_id)
    text = (text or "").strip()
    alternatives = [a for a in (alternatives or []) if a and a.strip() and a.strip() != text]
    resumed = resume(db, role, user_id, text)
    if resumed:
        return resumed
    history = users.history(db, role, user_id)

    if role == "student":
        snap = tools.student_snapshot(db, user_id)
        try:
            snap["school"] = SI.student_school_snapshot(db, user_id)
            from ..core import state as CS
            snap["learning_state"] = CS.brief(db, user_id)       # the Intelligence Core's shared view of this student
        except Exception:
            pass
        snap["screen_actions"] = screen_actions or []
        snap["page"] = page
        try:
            snap["talking_style"] = STY.describe(STY.summary(STY.get(db, user_id)))
        except Exception:
            pass
        _follow_language(db, user_id, text)
        task = db.get_kv(_speech_key(user_id))
        if task:
            snap["speech_task"] = {"kind": task["kind"], "text": task["text"]}
        plan, source, err = understand(role, user, text, alternatives, detected_language, snap, history, view)
        out = _student(db, user_id, text, alternatives, plan, source, err, features)
        out["speed"] = speed_of(db, role, user_id)
        return out

    users.log(db, role, user_id, "user", text)
    pending = get_pending(db, role, user_id)
    pend_state = {"kind": pending["kind"], "text": pending.get("text"), "student": pending.get("student_name")} if pending else None
    if role == "teacher":
        ov = TS.overview(db)
        snap = tools.teacher_snapshot(db, ov)
        try:
            from ..school import store as SST
            snap["classes"] = [{"name": c["name"], "students": c["n_students"]} for c in SST.list_classes(db, user_id)][:10]
            from ..core import copilot as CP
            snap["recommendations"] = [r["text"] for r in CP.recommendations(db)][:3]
        except Exception:
            pass
        snap["screen_actions"] = screen_actions or []
        snap["page"] = page
        try:
            snap["talking_style"] = STY.describe(STY.summary(STY.get(db, user_id)))
        except Exception:
            pass
        live = db.get_kv(f"school:live:{user_id}")
        if live:
            snap["classroom_live"] = {"concept": live["concept_name"], "round": live["round"], "answers": len(live.get("answers", []))}
        if pend_state:
            snap["pending_confirmation"] = pend_state
        plan, source, err = understand(role, user, text, alternatives, detected_language, snap, history, view)
        out = _teacher(db, user_id, text, plan, source, err, ov, snap)
    else:
        kids = users.children_of(db, user_id)
        if child_id and not any(k["id"] == child_id for k in kids):
            child_id = None                       # a parent only ever hears about their own child
        child_id = child_id or (kids[0]["id"] if kids else None)
        snap = tools.child_snapshot(db, child_id) if child_id else None
        if snap is not None:
            try:
                snap["school"] = SI.student_school_snapshot(db, child_id)
                snap["how_child_learns"] = _how_child_learns(db, child_id)
                from ..core import parent as CPB
                snap["this_week"] = CPB.weekly(db, child_id, "en")
            except Exception:
                pass
        state = {"child": snap, "other_children": [k["name"] for k in kids if k["id"] != child_id],
                 "teacher_messages": [{"from": m["teacher"], "text": m["text"], "when": m["when"], "new": not m["read_at"]}
                                      for m in MSG.for_parent(db, user_id, child_id) if m["direction"] == "to_parent"][:5],
                 "my_messages_to_teacher": [{"text": m["text"], "when": m["when"], "status": m["status"]}
                                            for m in MSG.for_parent(db, user_id, child_id) if m["direction"] == "to_teacher"][:3]}
        if pend_state:
            state["pending_confirmation"] = pend_state
        state["screen_actions"] = screen_actions or []
        state["page"] = page
        plan, source, err = understand(role, user, text, alternatives, detected_language, state, history, view)
        out = _parent(db, user_id, child_id, text, plan, source, err, snap, kids, state)
        out.setdefault("child_id", child_id)
    users.log(db, role, user_id, "assistant", out["say"])
    out["speed"] = speed_of(db, role, user_id)
    return out


def _how_child_learns(db: DB, sid: str) -> dict:
    """For parents: how the child learns and thinks, in plain words, from Learning DNA and the learning signals."""
    from ..guru import dna as DNA

    d = DNA.compute(db, sid)
    summ = SI.summary(db, sid)
    tend = [t["label"].lower() for t in d["error_tendencies"] if t["count"] >= 2][:2]
    return {"summary": summ["text"], "learns_best_from": d["reasoning_style"]["inferred_label"],
            "what_helped": [f"{r['label']}: {r['successes']} of {r['trials']} next questions right" for r in d["learning_response"] if r["trials"]][:3],
            "thinking_patterns": tend, "confidence": d["calibration"]["label"], "understands": summ["strong"][:3],
            "gets_stuck_on": summ["struggling"][:3], "insights": d["insights"]}


def _follow_language(db: DB, sid: str, text: str) -> None:
    """Students: Guru answers in the language they just used (English, Hinglish, Hindi, Tamil, Bengali, Telugu)."""
    code = LANG.detect(text)
    if not code or len(text.split()) < 3:
        return
    from ..guru import lingua

    s = db.get_kv(S._key(sid)) or {}
    if not s.get("concept"):
        return
    want_engine = lingua.engine_lang(code)
    want_display = code if code in LANG.OTHER else None
    if s.get("lang") != want_engine or s.get("display_lang") != want_display:
        s["lang"], s["display_lang"] = want_engine, want_display
        db.set_kv(S._key(sid), s)


CONTINUE_RE = re.compile(r"^\W*(ok(ay)?|haan|achha|accha|theek hai|thik hai)?[\s,]*(continue|carry on|go on|keep going|aage (bolo|batao|chalo)|"
                         r"aage|jaari rakho|phir (se )?shuru karo|resume|where were we|age bolo)\b|^\W*(आगे|जारी)", re.I)


def interrupted(db: DB, role: str, uid: str, say: str, spoken_chars: int) -> None:
    """The browser says Guru was cut off after `spoken_chars` characters of `say` (barge-in)."""
    rest = (say or "")[max(0, spoken_chars):].strip()
    cut = rest.find(" ")
    if spoken_chars and cut > 0 and not (say[spoken_chars - 1:spoken_chars].isspace()):
        rest = rest[cut + 1:]                     # do not restart mid-word
    db.set_kv(f"agent:interrupted:{role}:{uid}", {"rest": rest, "ts": time.time()} if len(rest) > 3 else None)


def resume(db: DB, role: str, uid: str, text: str) -> dict | None:
    """'Okay, continue' after an interruption: finish what Guru was saying, without losing the lesson's place."""
    if not text or len(text.split()) > 6 or not CONTINUE_RE.search(text):
        return None
    k = f"agent:interrupted:{role}:{uid}"
    p = db.get_kv(k)
    if not p or time.time() - p["ts"] > 1800:
        return None
    db.set_kv(k, None)
    user = users.get(db, role, uid) or {}
    lang = "en" if user.get("language") == "en" else "hinglish"
    say = ("Haan, toh main keh rahi thi: " if lang != "en" else "Sure. As I was saying: ") + p["rest"]
    plan = _empty_plan("repeat", reply_language=lang)
    return _out(role, say, lang, plan, "fast", None, extra={"resumed": True})


def greet(db: DB, role: str, user_id: str) -> dict:
    """The first thing the voice home says, so a user can start talking straight away."""
    user = users.get(db, role, user_id)
    if not user:
        raise KeyError(user_id)
    name = user["name"]
    hi = user.get("language") in ("hi", "hinglish")
    extra = {}
    if role == "student":
        snap = tools.student_snapshot(db, user_id)
        if snap["lesson_active"] and snap["open_question"]:
            say = (f"Namaste {name}! Wapas swagat hai. Hum {snap['topic'].lower()} kar rahe the. {snap['open_question']}" if hi
                   else f"Welcome back, {name}! We were doing {snap['topic'].lower()}. {snap['open_question']}")
        else:
            say = (f"Namaste {name}! Aaj kya seekhna hai? Maths poochho, ya bolne ki practice karo. Kisi bhi bhasha mein." if hi
                   else f"Hello {name}! What would you like to learn today? Ask me anything in maths, or practise speaking, in any language.")
        p = _persona_for(db, "maths")
        if p:
            say, _ = VP.flavour(say, "greeting", p["phrases"], "hinglish" if hi else "en", seed=f"greet:{user_id}:{time.strftime('%Y%m%d')}")
            extra = {"voice": VP.public(p), "persona_id": p["id"]}
    elif role == "teacher":
        unread = MSG.for_teacher(db, unread_only=True)
        say = (f"Namaste {name}. Apni class ke baare mein kuch bhi poochiye, ya boliye kya karna hai." if hi
               else f"Hello {name}. Ask me anything about your class, or tell me what to do.")
        if unread:
            urgent = sum(1 for m in unread if m["urgency"] == "urgent")
            say += (f" Aapke liye {len(unread)} naye parent message hain" + (f", {urgent} zaroori" if urgent else "") + ". Sunne ke liye boliye: message sunao." if hi
                    else f" You have {len(unread)} new message{'s' if len(unread) > 1 else ''} from parents" + (f", {urgent} urgent" if urgent else "") + ". Say: read my messages.")
    else:
        kids = users.children_of(db, user_id)
        kid = kids[0]["name"] if kids else None
        say = ((f"Namaste {name}. {kid} ke baare mein kuch bhi poochiye, ya teacher ko kuch batana ho toh boliye." if kid else f"Namaste {name}. Pehle apne bachche ka naam bataiye.")
               if hi else (f"Hello {name}. Ask me anything about how {kid} is doing, or tell me anything for the teacher." if kid
                           else f"Hello {name}. Tell me your child's name to get started."))
        new = MSG.unread_replies(db, user_id)
        if new:
            say += (f" Teacher ka {len(new)} naya message aaya hai. Sunne ke liye boliye: message sunao." if hi
                    else f" You have {len(new)} new message{'s' if len(new) > 1 else ''} from the teacher. Say: read it.")
    lang = "hinglish" if hi else "en"
    out = {"role": role, "say": say, "speak": verbalize(say, lang), "lang": lang, "navigate": None, "data": None,
           "understood": None, "speed": speed_of(db, role, user_id), **extra}
    if role == "student":
        out = restyle(db, user_id, out)                     # greet them the way they talk
    return localize(db, role, user_id, "", out)           # greet in the person's own language
