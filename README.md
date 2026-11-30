<div align="center">

<img src="frontend/public/logo.png" alt="Pramāṇa Bodhi" width="420" />

# Pramāṇa Bodhi

**A voice-first learning companion that connects a student, their teacher and their parents, in the languages India speaks.**

*Pramāṇa* (प्रमाण): a means of valid knowledge. *Bodhi* (बोधि): awakening, the moment of real understanding.

[Live deployment](https://pramana-5rue.onrender.com) · [Interactive demo (no sign-in, no keys)](#try-it-in-2-minutes) · [Technical reference](docs/TECHNICAL_REFERENCE.md)

</div>

---

## In one minute

**The problem.** In a typical Indian government classroom, one teacher has 40+ students. Many students learn in a mix of Hindi and English (Hinglish), and many parents cannot read a progress report. A wrong answer is marked wrong, but nobody finds out *why* the child got it wrong. A generic chatbot does not fix this. It answers confidently, cites nothing, cannot tell a slip from a misconception, and leaves the teacher and parent out.

**What Pramāṇa Bodhi does:**

| For | What they get |
|---|---|
| **Students** | A Socratic maths teacher, *Guru*, that they talk to in English, Hindi, Hinglish or another Indian language. It reads their reasoning, tests a suspected misconception with a follow-up question before naming it, and adapts to how they talk. |
| **Teachers** | Answers by voice ("*kamzor bachche kaun hain?*"), computed from students' recorded answers: who is struggling, which misconception, the students' own words, prerequisite gaps, groups, and a what-if simulator. Plus attendance, homework, materials and messages. |
| **Parents** | A plain-language weekly picture in their language, activities to do at home without a device, and messages to the teacher by voice. Every outward action is read back first and sent only after a spoken "haan". |

**What makes it different:**
1. **Diagnosis, not just grading.** 21 misconceptions are written as executable "buggy rules". A matching answer is only a hypothesis until a discriminating follow-up question confirms it. In a benchmark of 206 simulated students: precision 1.00 and 0 false labels, against 0.875 precision and up to 25% false labels for a naive grader. These are synthetic results; see [Evidence](#testing-and-evidence).
2. **Voice is the main way to use it, and works across the app.** Gnani Prisma STT (with code-mixing) and Timbre TTS, Gemini Live as an automatic fallback, then browser speech. You can interrupt Guru by speaking, it repeats or simplifies on request, numbers are spoken naturally, and teachers can give Guru their own cloned voice.
3. **One shared evidence store.** The student, teacher and parent screens read the same learner model, so the numbers agree everywhere.
4. **Built for low-resource settings.** Shared-tablet mode, classroom (projector) mode, offline lesson packs with later sync, and a basic-phone (IVR) mode over Twilio.

**Stack:** FastAPI + SQLite (Python 3.11+) · React 18 + Vite · Gnani Prisma v3.0 / Timbre v3.0 · Google Gemini (LLM brain and Gemini Live) · optional Anthropic Claude · fastembed (local embeddings) + BM25 · Twilio (phone) · Docker / Render.

---

## Try it in 2 minutes

| Option | How |
|---|---|
| **Interactive demo** (no keys, no backend calls) | Open the app and choose **Explore the interactive demo** on the Welcome screen. An 18-step guided tour runs on the real screens with a fictional school. You hear Asha's lesson (recorded voices), then Sunita the teacher, then Meena the parent. See [docs/DEMO_SCENARIOS.md](docs/DEMO_SCENARIOS.md). |
| **Hosted** | [pramana-5rue.onrender.com](https://pramana-5rue.onrender.com). This is the Render free tier: the first request after it sleeps can take about a minute, and data is reset on restart. |
| **Local, Docker** | `docker compose up --build`, then open http://localhost:10000 (details below). |

---

## Features

All of the following is implemented. Limits are listed in [Limitations](#limitations-honest-list) and [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md).

### Students

| Feature | What it does | Code |
|---|---|---|
| **Guru voice lesson** | Socratic lessons on Class 7–9 fractions, percentages and linear equations (10 concepts). Each reply ends with one question; the student can ask for "repeat", "simpler", "hint", "why?" or a cricket or market example. | `backend/pramana/guru/session.py`, `frontend/src/pages/Guru.jsx` |
| **Reasoning-aware answer reading** | "*I think 25 because 25 divided by 200*" is read as a method, not just a number. Number words, "teen bata chaar" and Devanagari digits are all understood. | `guru/spoken.py`, `guru/diagnosis.py` |
| **Slip vs misconception vs mishearing** | Arithmetic slips and recogniser confusions ("fifteen/fifty") are handled separately, for example "Did you say 15 or 50?". | `guru/diagnosis.py` |
| **Cognitive conflict and transfer** | A question where the student's rule and the correct rule disagree; then the idea in a new setting; then "explain it in your own words" (teach-back). | `guru/session.py`, `guru/transfer.py`, `core/teachback.py` |
| **Long-term memory** | An old misconception triggers a quick revisit before dependent topics; spaced-revision "forgetting radar". | `guru/memory.py`, `guru/radar.py` |
| **Mind Lab** | Learning DNA (which explanation styles actually helped), calibration, transfer score, a cognitive twin ("why am I stuck?"), Explain-my-mistake, Socratic debate, a working checker (draw, photo or type), and visual experiments. | `guru/dna.py`, `twin.py`, `debate.py`, `working.py`, `experiments.py`; `pages/Lab.jsx` |
| **Speaking practice** | Pronunciation and expression feedback from acoustic features. | `speech/acoustics.py`, `speech/assess.py` |
| **Homework, progress, practice** | Homework with materials; a progress journey; quizzes and mock exams. | `school/assign.py`, `core/`, `assess/` |
| **Grounded textbook tutor** | Upload a PDF, slides or a YouTube lecture. Answers quote the source verbatim, and quotes are checked in code before they are shown. | `grounding.py`, `ingest/`, `embed.py` |

### Teachers

| Feature | Code |
|---|---|
| Voice assistant over class data: who needs help and why, weekly summary, lesson plans, parent updates, homework drafted by voice and sent after a spoken yes, attendance by voice | `agent/brain.py`, `agent/intents.py`, `school/voice.py` |
| **Insights:** misconceptions with students' own words, a class mastery heat map, prerequisite gaps, support/on-track/extend groups, and alerts for mistakes that came back after re-teaching | `guru/teacher.py`, `pages/Teacher.jsx` |
| **Intervention simulator:** "What if I spend 20 minutes on fractions with the whole class?" Estimates with ranges, labelled as estimates. | `guru/simulator.py` |
| Differentiated practice sets and oral tests. Answer keys are computed by code from the problem's numbers, never written by a model. | `guru/problems.py`, `guru/teacher.py` |
| Classes, enrolment, attendance, homework (create, publish, review), exams, content, interventions | `school/store.py`, `school/assign.py`, `pages/Classroom.jsx` |
| Plans and reports (copilot): lesson plans, class reports, drafts | `core/copilot.py`, `core/lesson_plan.py` |
| **My voice:** record 5–30 s and Guru speaks in the teacher's cloned voice (Gnani voice clone), plus the teacher's own phrases | `voice/persona.py`, `pages/VoiceStudio.jsx` |
| Classroom mode: one projected screen, with the class answering together | `school/live_class.py`, `pages/ClassMode.jsx` |

### Parents

| Feature | Code |
|---|---|
| Overview, learning journey, attendance, homework and tests, achievements, a weekly briefing in plain words (no teacher jargon: support reasons are rewritten for parents) | `core/family.py`, `pages/ParentPortal.jsx` |
| Home-learning activities with things at home (coins, rotis, a weighing scale), no device needed | `core/family.py` |
| Messages to the teacher, typed or dictated, with a read-back and confirmation; absence notes | `agent/messages.py`, `core/family_voice.py` |
| Basic-phone line: a parent can hear the update over a phone call (Twilio IVR) | `school/ivr_parent.py` |

### Platform

- **Voice sign-in.** "*Main Sunita, teacher hoon*" in any supported language (`agent/onboard.py`).
- **Sessions and access rules.** Server-issued tokens, with each role limited to its own data (`auth.py`; enforced by default). There are no passwords or PINs yet; see Limitations.
- **Design system and accessibility.**
  - A responsive layout from 320 px up.
  - 44 px touch targets.
  - Labelled fields and keyboard tabs.
  - "Not yet" wording for learning mistakes.
  - Details in [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md).
- **Demo Mode.** A browser-only guided tour; see [docs/DEMO_MODE_ARCHITECTURE.md](docs/DEMO_MODE_ARCHITECTURE.md).

---

## How the teaching works

```
answer heard → read number + stated steps → compare with the correct rule and 21 buggy rules
            → correct? slip? misheard? matches a misconception (hypothesis with a posterior)?
            → choose a move: advance · ask reasoning · confirm number · probe · remediate · transfer · revisit
            → update mastery (BKT) and the misconception's posterior → reply in the student's language and style
```

**Misconception diagnosis** (`guru/misconceptions.py`, `guru/diagnosis.py`):
- Each misconception is executable. For example, "adds across" means a/b + c/d = (a+c)/(b+d).
- An answer that matches a buggy rule raises a Bayesian posterior for that misconception.
- Guru then generates a *discriminating* item (`problems.make(probe_for=…)`), on which the buggy rule and the correct rule give different answers.
- A misconception is **confirmed only after a probe**. In the benchmark, the median was 3 turns to confirm, and every confirmation came after a probe.

**Learner model** (`learner.py`, and per-concept mastery in the Guru engine):
- Bayesian Knowledge Tracing with question-type-specific slip and guess.
- Noisy-AND attribution to prerequisites.
- Prerequisite consistency, and forgetting through per-concept stability.
- The same code runs in the product and in the simulated-student evaluation.

**Adaptive teaching** (`guru/teach.py`, `guru/dna.py`):
- Explanation styles (visual, analogy, procedural, Socratic, real-world) are tried as small experiments.
- The style that actually led to a correct next answer is preferred. Guru never asks students "how do you like to learn".

**Grounded answers** (`grounding.py`):
- Retrieval is hybrid: local `bge-small` embeddings plus BM25, merged with reciprocal-rank fusion.
- A coverage gate declines off-topic questions before any model call.
- Citations must match the source text character for character (with a 0.9 fuzzy allowance for line breaks); otherwise the answer is relabelled "unverified".
- Guru quotes an uploaded NCERT chapter with its page number and labels everything else "illustrative example".

**Teacher analytics** (`guru/teacher.py`, `school/insight.py`, `guru/interventions.py`): every number is computed from recorded answers. LLMs only phrase answers, and numbers in a model's reply are checked against the data before it is used (`numbers_locked` in `agent/brain.py`).

---

## Voice-first design

| Layer | Primary | Fallbacks | Code |
|---|---|---|---|
| Speech to text | **Gnani Prisma v3.0**: code-mix output; an optional dual pass (code-mix + digits); maths key terms; the previous Guru line as context | Gemini Live, then browser speech recognition | `voice/gnani.py`, `frontend/src/voice/recorder.js` |
| Understanding | LLM brain (Gemini; Anthropic or Gnani Evon optional), with a 15 s cap | A multilingual rules brain that works with no key; its state is shown at `/api/agent/brain-health` | `agent/brain.py`, `agent/intents.py` |
| Text to speech | **Gnani Timbre v3.0** (speeds 0.8/1.0/1.2; disk cache), or the teacher's cloned voice | Gemini Live, then browser speech synthesis | `voice/gnani.py`, `voice/persona.py` |
| Streaming *(off by default)* | Gnani WebSocket STT and TTS (`GNANI_STREAMING=1`) | REST | `voice/stream.py`, `frontend/src/voice/gnaniStream.js` |

**Behaviours:**
- **Barge-in and echo:** speaking over Guru interrupts it, and Guru's own voice from the speaker is ignored (an echo gate).
- **Noise:** a voice-activity detector with an adaptive noise floor, plus the browser's noise suppression and echo cancellation.
- **Mishearing:** a "did you say 15 or 50?" confirmation instead of guessing.
- **Spoken numbers:** a verbaliser turns digits into natural speech, for example 3/4 → "teen bata chaar" (`voice/verbalize.py`).
- **Language:** the conversation follows the language the person actually speaks (`agent/lang.py`, `guru/lingua.py`).
- **Speech-style adaptation** (`guru/style.py`): Guru learns how each student talks (tum/aap formality, friendly fillers such as "yaar", energy, sentence length, code-mix ratio, humour) and mirrors the register. Teaching content and numbers never change.
- **Reading help:** "*mujhe padhna nahi aata*" switches to read-everything-aloud with shorter, slower replies (`core/student_voice.py`).

**Languages:**
- **Speech output (Gnani Timbre):** English, Hinglish, Hindi, Marathi, Bengali, Tamil, Telugu, Kannada, Malayalam, Gujarati, Punjabi.
- **Odia:** in the menus, but Timbre has no Odia setting, so Gnani gets automatic language detection.
- **Lessons:** written in English and Hinglish, and translated for other languages, with maths terms optionally kept in English.

---

## Access for India

| Situation | What exists | Code |
|---|---|---|
| One tablet for many students | **Shared-device mode:** "*ab Kabir ki baari*" switches the student; progress is kept per student | `school/devices.py` |
| One projector, whole class | **Classroom mode** | `school/live_class.py` |
| Poor or no internet | **Offline packs:** download lessons, practise offline, sync answers later; app shell through a service worker. Voice needs the internet (browser speech may work offline where the device supports it). | `school/offline.py`, `frontend/src/offline/store.js`, `frontend/public/sw.js` |
| Basic phones only | **Phone (IVR) mode** for students and parents: Twilio webhooks, plus an in-app simulator | `school/ivr.py`, `school/ivr_parent.py` |
| Cannot read well | Voice everywhere; read-aloud mode; plain-language parent wording | see above |
| Blind and low-vision learners | **Partial:** the core flows can be done entirely by voice, and screens have labels, keyboard support and focus rings. There is no dedicated screen-reader mode, and the visual tools (Mind Lab experiments, the heat map) are not accessible without sight. | `frontend/src/a11y.js` |

---

## Use cases beyond the maths lessons

**Built and tested:**
- Rural maths classrooms (shared tablet plus projector).
- Parent–teacher communication by voice or phone.
- Hinglish lessons for code-mixing students.

**Possible but not built or evaluated:** the grounded tutor (Library + Doubts) works on any uploaded course material. It could hold *exploratory or philosophy discussions* grounded in a set text, or answer *sensitive topics such as sex education* strictly from a school-approved document, since it declines what the document does not cover and shows its sources. These have **not** been tested or designed for: they would need age-appropriate content review, safeguarding and teacher controls first. Guru's diagnostic engine is specific to maths.

---

## Architecture

```mermaid
flowchart LR
  subgraph Browser["Browser · React 18 + Vite"]
    UI["Student · Teacher · Parent screens"]
    VA["Voice agent (useVoiceAgent)<br/>VAD · barge-in · echo gate"]
    DM["Demo Mode<br/>(answers /api in-browser)"]
  end
  subgraph Server["FastAPI · backend/pramana"]
    AUTH["auth.py<br/>sessions + role rules"]
    BRAIN["agent/brain.py<br/>LLM brain → rules fallback"]
    GURU["guru/<br/>lesson · diagnosis · BKT · Mind Lab"]
    SCHOOL["school/ + core/<br/>classes · homework · family · IVR · offline"]
    RAG["ingest/ · embed.py · grounding.py · assess/"]
    VOICE["voice/<br/>Gnani proxy · Live token · personas"]
    DB[("SQLite")]
  end
  subgraph External["Third-party services"]
    GN["Gnani Prisma STT · Timbre TTS · voice clone"]
    GM["Google Gemini<br/>(LLM + Live)"]
    AN["Anthropic Claude (optional)"]
    TW["Twilio (phone)"]
  end
  UI --> AUTH
  VA --> AUTH
  AUTH --> BRAIN & GURU & SCHOOL & RAG & VOICE
  BRAIN --> GURU & SCHOOL
  GURU & SCHOOL & RAG --> DB
  VOICE --> GN
  VA -. "Gemini Live fallback" .-> GM
  BRAIN --> GM
  BRAIN -.-> AN
  RAG --> GM
  TW --> SCHOOL
```

**Our engineering vs third-party services:**
- **Third-party:** STT and TTS (Gnani, Gemini Live, the browser), LLM phrasing and understanding (Gemini, Anthropic), embeddings (`fastembed`), telephony (Twilio).
- **Ours:** the diagnosis engine and the 21 buggy rules, problem generation with computed keys, BKT, the Mind Lab models, the rules brain, the voice pipeline (VAD, barge-in, echo gate, provider fallback, verbaliser, style adaptation), quote-lock grounding, teacher analytics and the simulator, the parent wording, the low-resource modes and Demo Mode.

### Key technical decisions

| Decision | Why | Trade-off |
|---|---|---|
| **Deterministic core, LLM at the edges** | Diagnoses, answer keys, mastery and analytics must be checkable and must work without a key. LLMs only understand and phrase. | Less fluent than an all-LLM tutor; the curriculum is hand-encoded (10 concepts). |
| **Gnani as primary voice** | Built for Indian languages and code-mixed speech, with Indian voices and voice cloning. | Rate limits under bursts, mitigated by a retry and the fallback chain. |
| **Three-level voice fallback** (Gnani → Gemini Live → browser) | A classroom session must not die when one provider fails mid-conversation. | Voice quality changes when it falls back. |
| **Rules brain as last resort** | The app stays usable without keys or when an LLM is overloaded. | Narrower phrasing; some actions, such as enrolling by voice, need the LLM. |
| **SQLite, single process** | Zero-ops deployment for a school or a free host. | One instance only; not horizontally scalable as-is. |
| **Local embeddings + BM25** | No per-query cost, works offline, and is strong on rare terms. | English-centred retrieval (non-English queries are rewritten first). |

**Failure handling:**
- An overloaded Gemini call (503/504) is retried on another configured model.
- Voice turns are capped at 15 s, after which the rules answer.
- Gnani gets one retry on 429 or a connection reset.
- Every fallback is visible: in the teacher's voice dock and at `/api/agent/brain-health`.

---

## Setup

**Requirements:** Python 3.11+, Node 18+, about 600 MB of disk. Keys are optional: without them, voice uses the browser and understanding uses the rules brain.

### Docker (recommended)

```bash
cp .env.example .env          # optional: add GNANI_API_KEY, GEMINI_API_KEY
docker compose up --build     # → http://localhost:10000
```

- **Open http://localhost:10000** (the first log line says so). The landing page offers **Explore the interactive demo** (a guided tour that needs no keys and no sign-in, and never calls the server) alongside normal sign-in.
- **Without keys, normal mode still works.** It runs on built-in rules and the browser's voice. A notice lists the missing keys, and every feature that needs one says *"No API key configured: … needs GEMINI_API_KEY / GNANI_API_KEY in .env"*. The list is also returned by `/api/status` under `keys`; key values are never shown.
- Data persists in the `pramana-data` volume; `docker compose down -v` deletes it.
- The health check is `/api/status`.

### Local

```bash
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                 # Windows: copy .env.example .env
cd frontend && npm install && npm run build && cd ..
cd backend && python -m pramana.cli serve            # → http://127.0.0.1:8000
```

**Development:** run `npm run dev` in `frontend/`. Vite serves port 5173 and proxies `/api` to port 8000.

**Optional: ingest the probability course** used by the grounded tutor: run `python -m pramana.cli ingest` in `backend/`. It needs a model key for figure reading and the concept graph.

### Key environment variables (full list in `.env.example`)

| Variable | Purpose |
|---|---|
| `GNANI_API_KEY` | Gnani STT/TTS. Without it, the browser voice is used. |
| `GEMINI_API_KEY` | LLM brain, generation, Gemini Live fallback |
| `ANTHROPIC_API_KEY` | Optional alternative LLM provider |
| `PRAMANA_VOICE` | `auto` (default), `gnani`, `live` or `browser` |
| `PRAMANA_AGENT`, `PRAMANA_GENERATOR`, `PRAMANA_VERIFIER` | Model per role, as `provider:model` |
| `GNANI_STREAMING`, `GNANI_DUAL_PASS` | Streaming voice; two-pass STT |
| `PRAMANA_AUTH` | Access rules: enforced by default; `off` only for local experiments |
| `PRAMANA_DATA` | Data folder (SQLite, uploads, caches) |

**Render:** `render.yaml` deploys the Dockerfile. The free plan has no persistent disk.

---

## Codebase map

| Area | Path |
|---|---|
| API app and routes | `backend/pramana/api.py`, `*/routes.py` |
| Voice agent brain, intents, sign-in, messages | `backend/pramana/agent/` |
| Guru engine: lessons, diagnosis, misconceptions, problems, Mind Lab | `backend/pramana/guru/` |
| School: classes, homework, devices, offline, IVR, classroom mode | `backend/pramana/school/` |
| Family, parent views, copilot, revision, teach-back | `backend/pramana/core/` |
| Voice providers: Gnani, Gemini Live, personas, verbaliser | `backend/pramana/voice/` |
| Speech assessment | `backend/pramana/speech/` |
| Grounded tutor and assessment (RAG) | `backend/pramana/ingest/`, `embed.py`, `grounding.py`, `assess/`, `learner.py` |
| Auth | `backend/pramana/auth.py` |
| Frontend pages, voice, demo | `frontend/src/pages/`, `frontend/src/voice/`, `frontend/src/demo/` |
| Evaluation | `eval/` |
| Tests | `tests/` (backend), `frontend/src/**/*.test.*` |

---

## Testing and evidence

[![CI](https://github.com/harshbansal120-cell/Pramana2/actions/workflows/ci.yml/badge.svg)](https://github.com/harshbansal120-cell/Pramana2/actions/workflows/ci.yml)

**Every push is verified automatically** by GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)). It runs with no secrets: `tests/conftest.py` blanks all provider keys, so no paid API is called, and only `tests/live/` is skipped.

| CI job | What it runs |
|---|---|
| Backend (Python 3.11 and 3.13) | Compile every Python file; import all backend modules and build the FastAPI app (`scripts/ci_import_check.py`); full `pytest` |
| Frontend | `npm ci`, Vitest unit tests, production build |
| Demo smoke test | The whole interactive tour in headless Chrome against the built files only, at 3 screen widths |
| Docker | Builds the deployment image |

| Check | Result (30 Nov 2026) | Run |
|---|---|---|
| Backend tests | **385 passed**, 7 skipped (live-provider tests skip without keys) | `python -m pytest -q` |
| Frontend tests | **53 passed** (API client, navigation, accessibility helpers, voice control, Demo Mode) | `cd frontend && npm test` |
| Demo smoke test (no backend, headless Chrome, 360/768/1366 px) | **PASS**: 18/18 steps, 0 `/api` requests, 0 console errors | `python scripts/demo_smoke.py` |
| Diagnosis benchmark: 206 simulated students, synthetic | Guru precision **1.00**, recall 0.91, F1 0.95, false labels 0% (clean and noisy). Naive grader: precision 0.875, recall 1.00, false labels 5% / 25%. | `python eval/guru_benchmark.py` |
| Spoken-answer reading (34 utterances: EN, Hinglish, Devanagari, code-mixed) | 34/34 | same |
| Retrieval (58 questions, 996 units, no LLM) | Hybrid hit@3 0.845, hit@8 1.00, MRR 0.757 | `python eval/run_retrieval_eval.py` |
| Live providers | Gemini, Gemini Live and Gnani REST were verified live in the audit. Anthropic, Gnani Evon, streaming and Twilio were verified manually by the project owner. | [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) |

The benchmarks use **simulated learners**. They show the diagnosis logic behaves as designed; they are not classroom learning-outcome studies. No real-student trial has been run yet. Details: [docs/EVALUATION.md](docs/EVALUATION.md), [docs/TEST_COVERAGE_MATRIX.md](docs/TEST_COVERAGE_MATRIX.md).

---

## Dependencies, cost and resilience

| Dependency | Used for | If unavailable |
|---|---|---|
| Gnani (paid API) | STT, TTS, voice clone | Gemini Live, then browser speech |
| Google Gemini (paid API; free tier possible) | Understanding, phrasing, generation, Live | Another configured model for that call, then the rules brain. Diagnosis, keys and analytics are unaffected. |
| Anthropic (optional) | Alternative LLM | Not needed |
| Twilio (paid) | Phone mode | In-app phone simulator |
| fastembed model (download once) | Retrieval | Cached locally after the first run |

Costs scale with voice minutes and LLM calls. The deterministic core makes no paid calls, and TTS and LLM responses are cached on disk.

---

## Limitations (honest list)

- **No passwords or PINs.** Anyone can choose any profile. Sessions block raw-API misuse and cross-role access, but a school login is needed before real use.
- **Small curriculum.** Guru covers 10 maths concepts for Classes 7–9. Other subjects use only the grounded tutor.
- **Single instance.** SQLite and one process. The hosted free tier loses data on restart.
- **Some voice actions need an LLM**, for example enrolling students by voice. The rules brain covers the common intents.
- **One known inconsistency.** A Classroom roster summary can still say a student "struggles" after their misconception was resolved (`school/insight.py` counts past matches). This is not yet fixed.
- More in [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md).

---

## Launch path and future scope (planned, not built)

1. **Pilot:** 2–3 government schools, one class each, on a shared tablet plus the teacher's phone. Measure teacher time saved and misconception resolution against a control class.
2. **Before the pilot:** a school PIN login, consent flows for parents, and a persistent hosted database.
3. **Then:**
   - more NCERT maths chapters (the misconception format extends chapter by chapter);
   - science, using the same diagnose-then-probe pattern;
   - native Odia and other voices as providers add them;
   - a screen-reader-first mode for blind learners;
   - an on-device STT option for fully offline voice.
4. **Distribution:** through state education departments and NGOs that already run tablet programmes. The parent IVR line needs no smartphone.

---

## Documentation

- [docs/AI_VOICE_ARCHITECTURE.md](docs/AI_VOICE_ARCHITECTURE.md): the voice pipeline.
- [docs/GURU.md](docs/GURU.md): the teaching engine.
- [docs/INSIGHT.md](docs/INSIGHT.md): Mind Lab.
- [docs/PARENT_PORTAL.md](docs/PARENT_PORTAL.md).
- [docs/SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md).
- [docs/FINAL_ENGINEERING_REPORT.md](docs/FINAL_ENGINEERING_REPORT.md).
- [docs/TECHNICAL_REFERENCE.md](docs/TECHNICAL_REFERENCE.md): ingestion, retrieval, quote-lock, assessment and learner model in depth.
- [docs/DEMO_MODE_ARCHITECTURE.md](docs/DEMO_MODE_ARCHITECTURE.md).
