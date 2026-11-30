# Pramāṇa — Engineering Audit (Checkpoint 1: discovery and baseline)

*Product name: **Pramāṇa Bodhi** (renamed from Pramāṇa Guru after this audit; the code package is still `pramana`).*

Status: **discovery complete. No source code has been changed in this audit.** The only file created is this document.
Branch `ramam`. At the start, the working tree was clean at `7d0d21b`. The remote was inspected but not touched.

Method:
- I read the source myself: brain, voice, guru, core, school and family modules.
- Three read-only discovery passes covered the frontend, the backend API and security, and the textbook pipeline.
- I ran the full test suite, a frontend production build, a server start with no keys and no `.env`, and live HTTP probes.
- I wrote reproduction scripts for the 10 known issues.
- Every claim below was either executed or read in code. Items marked *unverified* were neither.

---

## 1. Actual architecture

```
Browser (React 18 + Vite, no router: App.jsx switches `page` per role)
 ├─ Voice stack  src/voice/: useVoiceAgent (Gnani → Gemini Live → browser), once.js (sign-in), geminiLive.js (WebSocket to Google),
 │               gnaniStream.js (WebSocket/stream via our server), recorder.js (VAD), voiceControl.js (DOM voice commands, echo, barge-in)
 ├─ Pages        student: Guru, Today, Journey, Lab, Dashboard, Speaking, Modes, Practice, Tutor
 │               teacher: VoiceHome(Assistant), Classroom, Copilot, VoiceStudio, Teacher Studio, ClassMode, Modes, Library, Evaluation
 │               parent:  ParentPortal (Overview, Journey, Attendance&Homework, Home learning, Messages, Achievements, Settings), VoiceHome, Parent(report)
 └─ Identity     localStorage {role,id}; no authentication
        │ HTTP JSON (195 routes, 9 routers) + 1 WebSocket (Gnani STT proxy) + direct browser→Google WebSocket (Gemini Live, ephemeral token)
FastAPI (backend/pramana/api.py)
 ├─ agent/   brain.py (one voice turn for all roles: LLM plan → rules → meaning-matcher → action), onboard (voice sign-in), lang/i18n, intents, messages, users
 ├─ guru/    Socratic maths tutor: session (lesson state machine), spoken (number reading), diagnosis/misconceptions/problems, memory (hypotheses, attempts),
 │           teacher studio, insight modules (dna, twin, radar, debate, working, experiments, simulator, transfer), style (talking style)
 ├─ core/    Intelligence Core: state, ledger (evidence), teachback, questions, materials, revision, motivation, recovery, lesson_plan, copilot, parent,
 │           family (Parent Portal), outcomes, peer, paths, events
 ├─ school/  classes, enrolment, attendance, content, assignments, exams, notes, interventions, live class, devices, offline packs, IVR (student + parent)
 ├─ ingest/ embed/ grounding/ assess/ learner/ service   — the original textbook-grounded RAG tutor, quizzes and mock exams (probability course)
 ├─ voice/   gnani (Prisma STT, Timbre TTS, clone), stream (WebSocket STT/TTS), live (Gemini Live token + setup), persona (teacher voices), translit
 └─ llm.py   provider abstraction: anthropic | google | gnani(Evon); roles generator / verifier / bulk / agent; JSON-schema outputs
SQLite (data/pramana.sqlite, one file, ~60 tables created lazily by each module's ensure()), files under data/raw, renders, cache
```

### Dependency map (main flows)

| User action | Frontend | Backend | Tables | External |
|---|---|---|---|---|
| Any spoken or typed turn | useVoiceAgent → `/api/agent/turn` | brain.handle → role handler → guru/core/school/family | users, agent_turns, guru_*, school_*, family_* | agent LLM (optional) |
| Speech in | recorder → `/api/voice/stt` or WS `/api/voice/stt/stream`; or Gemini Live WS; or browser SpeechRecognition | voice/routes → gnani / stream | — | Gnani Prisma, Google |
| Speech out | `/api/voice/tts`, `/tts/stream`; Live audio; speechSynthesis | gnani.synthesize / stream | voice_personas | Gnani Timbre |
| Voice sign-in | once.js / Live → `/api/agent/identify` | onboard.identify | users, guardianships | agent LLM (optional) |
| Lesson | Guru page via agent | guru/session.Lesson | guru_turns, guru_attempts, mastery, events | — |
| Textbook doubt | Tutor → `/api/chat` | grounding.answer (hybrid retrieval + quote check) | chats, units, sources | generator, bulk; fastembed model |
| Quiz / mock | Practice → `/api/assessments` | assess.generate + verify | questions, assessments | generator, verifier |
| Homework | Classroom / Today → `/api/school/assignments` | school/assign | school_assignments, school_submissions | verifier (short answers) |
| Parent portal | ParentPortal → `/api/family/...` | core/family | reads all of the above | translation (optional) |
| Phone (IVR) | Modes / Settings simulator, Twilio webhook | school/ivr, ivr_parent | school_phone_codes, family_phones | Twilio (not configured) |

### Duplicate or disconnected implementations (evidence-based)

1. **Two tutors with separate state.**
   - The older textbook Tutor uses `chats`, kv `check:{sid}`, the LLM-built probability concept graph, and its own browser SpeechRecognition with `hi-IN`/`en-IN` only.
   - Guru uses `guru_turns`/`guru_*`, the hard-coded maths curriculum `m-*`, and the shared voice stack.
   - Both write the same `mastery` table under different concept ids. Neither reads the other's history.
2. **Three quiz systems.**
   - `/api/assessments`: quiz, mock and diagnostic, verifier-gated, probability graph.
   - Guru `practice_set`: teacher voice.
   - School assignments (`create_quiz` / `assign_homework`).
   - **Voice cannot start the first one.** This is the root cause of known issue #7.
3. **Separate voice paths outside `src/voice`.**
   - `Tutor.jsx:100` and `LabTools.jsx:107` create their own SpeechRecognition. They do no barge-in or echo handling and support two languages only.
   - `api.js speak()` hard-codes `en-IN`/`hi-IN`.
4. **Guru grounding** (`guru/grounding.passage`) scores keywords only, over sources stored in kv. Its `index` argument is unused. Uploads made through Guru or school routes never reload the Tutor's in-memory search index.
5. **Conversation orchestration is already shared** for voice: one `brain.handle` serves student, teacher and parent, with one pending-confirmation flow, one language layer and one style layer.
   - The gaps are inside it: the rules fallback has role-specific catch-all defaults (§5).
   - It is not a missing orchestrator. **I do not recommend a new orchestration layer.**

---

## 2. Feature inventory (feature → code → status)

Status key:
- **W-t**: working, verified by automated tests (backend unit or integration; no browser E2E).
- **W-r**: working, verified by my reproduction or probe run.
- **P**: partial.
- **B**: broken, reproduced.
- **U**: unverified (needs credentials, a browser or an ingested corpus).

### A. Student

| Feature | Frontend | Backend | Status | Notes |
|---|---|---|---|---|
| Voice sign-in (12 languages) | App VoiceSignIn | onboard.identify, i18n | W-t | Tamil/Telugu/Bengali/Marathi/Hinglish tested |
| Profile, language | App StudentForm | `/api/students` PATCH | P | Save failure is silent and the form stays busy (App.jsx:74) |
| Guru Socratic lesson | Guru | guru/session | W-t | |
| Spoken numbers (Roman Hindi, English) | — | guru/spoken | W-t | |
| **Spoken numbers (Devanagari)** | — | guru/spoken | **B** | "एक सौ बीस"→20, "पंद्रह"→none, "साढ़े तीन सौ"→100; "teen chauthai"→3 |
| Misconception diagnosis (Bayesian, probes) | — | diagnosis, memory | W-t | |
| Explain / simpler / visual / analogy chain | Guru, TeachCard | session explain chain | P | "Simpler" reuses the same explanation scaffold with new numbers (issue #4) |
| Hint / why / show solution / don't know | — | session | W-t | |
| Teach-back | — | core/teachback | W-t | |
| Confidence prompts, transfer check | — | session, transfer | W-t | |
| Talking-style adaptation | Journey card | guru/style | W-t | |
| Multilingual replies (translation) | — | brain.localize, lingua | U | Needs an LLM key; without one, other languages fall back to Hinglish or English |
| Today (homework, material, plan) | Today | school/assign, insight.today_plan | P | Submit failure leaves the button busy forever (Today.jsx:29) |
| Journey (gaps, revision, mixed practice, recovery) | Journey | core/* | P | 8 GETs with no catch, so "Loading…" forever on failure |
| Mind Lab (DNA, twin, radar, debate, working, experiments, transfer) | Lab, LabTools | guru/insight_routes | W-t (backend) | UI errors mostly silent; LabTools has its own speech recognition |
| Speaking practice | Speaking | speech/assess | W-t | |
| Textbook Tutor with citations | Tutor | grounding.answer | W-t (mocked LLM) / U live | Needs an ingested corpus (local DB is empty). Suggestions refer to the probability course |
| Citation verification | — | grounding.locate_quote | W-t | Code-based substring and fuzzy match: good |
| Quiz / mock / diagnostic | Practice | assess/* | W-t (mocked) / U live | **Voice cannot start it (B, issue #7)** |
| Flashcards, schedule, dashboard | Dashboard | api.py | W-t partial | |
| Learner model (BKT + forgetting) | — | learner.py | W-t | |
| Offline packs and sync | Modes | school/offline | W-t | |
| Shared device, group practice | Modes | school/devices, groups | W-t | |
| Phone (IVR) learning | Modes PhoneSim | school/ivr | W-t | Twilio itself is unverified |
| Accessible reading help (cannot read) | — | — | **B** | Misread as "don't know" and a hint is given (issue #5) |
| "How do I think / where do I go wrong" | — | brain student rules | **B** | Routed to `progress`. No evidence/unknown framing and no diagnostic offer (issue #3) |

### B. Teacher

| Feature | Frontend | Backend | Status | Notes |
|---|---|---|---|---|
| Classes, roster, enrol (UI) | Classroom | school/routes, store | W-t | Create / publish / attendance buttons have no duplicate-submit guard |
| **Enrol by voice** | — | school/voice `_enrol_students` | P | Hindi utterance → asks "which class". With no class, this is a dead end and is not offered to create one. Translit typo "जोदुं" (issue #1) |
| **Add content by voice** | — | brain teacher rules | **B** | Falls to `class_question` → "No student has had a Guru lesson yet" (issue #2) |
| Content upload | Classroom | school/routes:188 | P | **Unsanitised extension, no type or size limit** (see Security) |
| Assignments, quizzes, publish, grading | Classroom | school/assign | W-t | |
| Attendance | Classroom, voice | store.mark_attendance | W-t | |
| Analytics: heat map, misconceptions, gaps | Teacher Studio | guru/teacher | W-t | |
| Interventions | Classroom | school/insight | W-t | |
| Copilot: lesson plan, weekly, parent drafts, revision | Copilot | core/copilot, lesson_plan | P | Every action has no error handling. "Support worksheet" button is inert (Copilot.jsx:93). Stale `setTimeout` closures (Copilot.jsx:71) |
| Parent messages (read, reply by voice) | VoiceHome | agent/messages | W-t | |
| Teacher voice persona and cloning | VoiceStudio | voice/persona, gnani.clone | W-t (mocked) / U live | |
| Classroom mode (projector live class) | ClassMode | school/live_class | W-t | |
| Library ingestion | Library | ingest/pipeline | W-t (mocked LLM) / U live | Offline embedding failure gives HTTP 500 |
| Demo class | Teacher Studio | guru/routes `_seed_demo` | P | Background thread has no try/except, so a job can stay "running" forever |
| Approve parent links | Classroom, voice | core/family | W-t | Any caller can approve (no auth) |
| Evaluation page | Evaluation | `/api/eval` | P | `guru_benchmark` results are never shown; RAGAS not run |

### C. Parent

| Feature | Frontend | Backend | Status | Notes |
|---|---|---|---|---|
| Voice sign-in, profile | App | onboard, users | W-t | |
| Child linking (code or teacher approval) | ParentPortal LinkChild | core/family | W-t | **Bypassable**: PATCH `/api/agent/users/parent/{id}` with `children` links any child |
| Parent–child authorization on reads | — | `_own`, is_child | W-t | Only as strong as the unauthenticated identity |
| Overview, journey, attendance, homework, home learning, achievements, briefing | ParentPortal | core/family | W-t | Link, message and phone saves fail silently in the UI |
| Teacher message: preview + confirm | voice | brain `_queue_message`, family_voice | **W-r** | Full content preserved; nothing sent before "yes" (issue #8) |
| Thinking-pattern question | voice | brain parent default | P | No psychological claims (good), but says "best at fractions, 9%": a 9% mastery presented as "best" (issue #9) |
| Detailed report | voice → `report` page | brain navigate | W-r (backend) / U (browser) | Navigation is returned; the page exists (issue #10) |
| Parent phone line | Settings simulator | school/ivr_parent | W-t | Twilio itself is unverified |

### D. Shared

| Feature | Status | Notes |
|---|---|---|
| Authentication / sessions | **Missing** | Identity is whatever id the client sends |
| Voice provider selection (Gnani → Live → browser) | W-t | Status endpoint reports the real runtime provider |
| Barge-in / echo / interrupt words | W (unit-checked in Node) / U in browser | No automated frontend tests exist |
| Brain-health / model fallback | W-t | |
| Error responses | P | Structured 404/422 verified. 500 on offline embedding. Upstream error bodies returned to clients |
| Accessibility | P | Many unlabeled inputs and emoji-only buttons; clickable divs and SVGs |

Totals:
- About **95 user-facing features** inventoried.
- About 70 are backed by automated tests: backend-level, with LLM and voice providers mocked or absent.
- **0 browser end-to-end tests** exist.
- **0 live provider tests** were possible: no credentials on this machine.

---

## 3. Baseline results (before any change)

| Check | Command | Result |
|---|---|---|
| Backend tests | `PRAMANA_DATA=<tmp> python -m pytest tests -q` | **268 passed, 6 errors** (135 s) |
| ↳ the 6 errors | `tests/test_pipeline.py` | Environment: `fastembed` and `rank_bm25` were missing locally, though both are in requirements.txt. After `pip install` of both: **6/6 pass** → **274/274** |
| Frontend tests | — | None exist; no test runner configured |
| Lint / type check | — | None configured (no eslint config, no TypeScript, no mypy or ruff config) |
| Frontend production build | `npx vite build` | Pass (441 kB JS) |
| Docker build | `docker build .` | **Not executed**: the Docker Desktop engine is not running on this machine. No `docker-compose.yml` exists (only Dockerfile and render.yaml) |
| Start with no `.env` and no keys | `uvicorn pramana.api:app` | Pass. Status 200, brain-health reports "basic rules", unknown user 404, missing fields 422 |
| Live AI / voice providers | — | **Not possible**: GEMINI, ANTHROPIC and GNANI keys all unset |
| Eval scripts | `eval/*.py` | Not run. Retrieval and RAGAS need an ingested corpus; RAGAS also needs keys |

**Test-infrastructure defect.**
- The tests do not set `PRAMANA_DATA`. Any test that imports a routes module (they call `get_db()` at import) opens the developer database `data/pramana.sqlite`.
- One test does this today (`tests/test_multilingual.py::test_brain_health_without_key`).
- The local DB has 0 rows in every table, so nothing was lost. A read-only backup was taken before the baseline run.
- The test-pipeline embedding model also downloads into `data/cache`.

---

## 4. Reproduction of the 10 known issues (current code, rules path, isolated DB)

| # | Issue | Result | Root cause |
|---|---|---|---|
| 1 | "मुझे पाँच नए students add करने हैं" | **Partial**: `enrol_students` → "किस class में जोदुं?" | With no class it can't progress, and it doesn't offer to create a class or collect the 5 names. Transliteration writes ड़ as द |
| 2 | "मुझे content add करना है" | **Broken**: `class_question` → "No student has had a Guru lesson yet" | No content-upload intent in the teacher rules, the intent examples or the action list. Teacher catch-all default is `class_question` |
| 3 | "मैं सोचता कैसे हूँ और कहाँ-कहाँ गलतियाँ करता हूँ?" | **Broken**: `progress` → "nothing practised yet" | No "how do I think" intent. The evidence ledger (`core/ledger.standing`) and the diagnostic/recovery check exist but aren't used here |
| 4 | Simpler explanation, twice | **Partial**: new numbers, same sentence scaffold | `simpler` lowers the difficulty but doesn't advance the explain strategy chain (analogy → visual → procedural) |
| 5 | "mujhe padhna nahi aata" | **Broken**: `dont_know` → a written hint | No reading-difficulty intent. No read-aloud or slow-voice mode is offered |
| 6 | "एक सौ बीस" | **Broken (critical for maths)**: 20 | `HI_SCALES`, modifiers and fraction words are Roman-only. `DEVANAGARI_WORDS` covers about 18 words (no 11–19, no most tens); "chauthai" is missing |
| 7 | "mujhe mock exam dena hai" (mid-lesson) | **Broken**: treated as an *answer*; the solution is shown | No quiz or mock action for students. The lesson's `answer` default captures it |
| 8 | Parent dictates a message | **Works**: full text in the preview; nothing sent before yes | — |
| 9 | Parent: "how does my child think / learning style" | **Partial**: no unsupported claims, but "best at …, 9%" | `tools.parent_sentence` calls the highest mastery "best" even when it is very low |
| 10 | Parent: detailed report | **Works (backend)**: navigate → `report` | Browser not verified |

---

## 5. Defects and weaknesses, prioritised

### Critical

- **C1. Arbitrary file read** through the SPA catch-all (`api.py:400-403`: `FileResponse(_DIST / path)` with no containment check). **Confirmed live:**
  - `GET /..%2F..%2Fcourse.yaml` and `GET /C:%5CWindows%5Cwin.ini` return the files.
  - On the Linux deployment this exposes `/var/data/pramana.sqlite` (all student data) and likely `/proc/self/environ` (API keys).
  - Fix: about 3 lines (resolve and check the path is inside `_DIST`).
- **C2. No authentication or authorization.** Every route trusts client-supplied role and ids (195 routes). Examples:
  - Become any child's parent with PATCH `/api/agent/users/parent/{id}` `{"children":[...]}`.
  - Read any student's transcripts (`/api/guru/teacher/students/{id}`).
  - Send messages to parents as a teacher (`/api/core/parent-drafts/send`).
  - Delete teacher voice recordings, or speak arbitrary text in a teacher's cloned voice (`/api/voice/tts` with `persona_id`).
  - Wipe the demo data.
  - Fixing this properly is an **architectural change** (login, sessions, role checks): approval needed.
- **C3. Devanagari spoken numbers are misread** (issue #6). A correct "120" answer is marked as the wrong value "20", corrupting the learner evidence.

### High

- **H1. Content upload:** unsanitised extension, no type or size limit, served from `/files/raw` (stored XSS via `.html`/`.svg`). Possible write outside `data/raw` on Windows. Same XSS for `kind=video` in `api.py:163`.
- **H2. Unbounded uploads and buffers:** every upload does a full `read()` with no cap. The STT WebSocket uses `max_size=None` and its buffer grows without limit.
- **H3. Gemini Live token endpoint:** unauthenticated, no rate limit. The fallback setup lets the browser choose the system prompt, so anyone can use the server's Gemini quota.
- **H4. Child-link codes:** 4 digits, no rate limit, and handed out by `GET /api/ivr/codes/{class_id}`.
- **H5. Known issues #2, #3, #5, #7 are broken** (wrong action and a misleading reply). #1, #4, #9 are partial.
- **H6. Tests can touch the developer database** (no `PRAMANA_DATA` isolation).
- **H7. Frontend: silent failures and duplicate submits on high-impact actions.**
  - No busy guard on: publish homework, send parent updates, create class, save attendance, intervention "tell the parent", parent "send to teacher".
  - Voice `domCommand` can click any visible button with no confirmation.
  - About 40 API calls have no error handling. Several leave a button stuck "busy", or a page stuck on "Loading…".

### Medium

- M1. `_seed_demo` background thread has no exception handling; a job can stay "running" forever and the demo deletion is half-done.
- M2. An offline or failed embedding model gives HTTP 500 on `/api/search` and `/api/chat`. It should be a clear 503 and the Tutor should explain.
- M3. Guru and school uploads don't reload the Tutor's search index.
- M4. Tutor and LabTools speech recognition bypasses the voice stack: two languages, no barge-in, and it can fight the dock's microphone.
- M5. Upstream provider error bodies are returned to clients (gnani 502s, live). Model specs and last errors are public on status endpoints.
- M6. No timeouts set on the Anthropic and Gemini SDK calls (SDK defaults) or on yt-dlp. The STT WebSocket proxy has no idle timeout.
- M7. `tools.parent_sentence` calls a 9% mastery "best" (issue #9). Copilot "Support worksheet" button is inert, plus stale closures.
- M8. `config.AGENT` defaults to the largest Anthropic model when `PRAMANA_AGENT` is unset: slow voice turns. render.yaml sets a fast model.
- M9. render.yaml comment still says "Gemini Live first". The free plan has no persistent disk, so `/var/data` is lost on every restart and deploy (data loss in the hosted demo).

### Low

- Accessibility gaps (labels, emoji-only buttons, clickable divs and SVGs).
- Tutor suggestions refer to the probability course.
- `guru_benchmark` results are not shown.
- Unused `index` argument in `guru/grounding.passage`.
- GET with a side effect: `journey?seen=true`.

### Data sent to external AI providers (privacy)

Per turn, the agent LLM receives:
- the speaker's name and the last 8 turns;
- for teachers, up to 60 students' names with mastery, quoted utterances, and parents' messages;
- for parents, the child's snapshot and teacher messages.

Up to 150 student names go to Gnani as speech keyterms. This is functional, but it should be minimised (pseudonymise names in prompts) and disclosed. See SECURITY_AUDIT (Checkpoint 2).

---

## 6. Proposed Checkpoint 2 plan (awaiting your approval)

### Batch 1: critical, small and contained (recommended immediately)

- **C1:** path containment in the SPA route, plus a regression test.
- **H1, H2:**
  - Sanitise upload extensions against an allow-list.
  - Size caps on uploads.
  - Cap the STT WebSocket buffer.
  - Serve raw files with `Content-Disposition`/`nosniff`.
- **H6:** make `tests/conftest.py` set `PRAMANA_DATA` to a temp folder before any import.
- **C3:** Devanagari number words 0–100, scales (सौ, हज़ार, लाख), modifiers (साढ़े, सवा, पौने, डेढ़, ढाई), fraction words (chauthai/तिहाई/चौथाई, बटा), and percent.
  - Raw transcripts stay untouched.
  - Ambiguous cases (पंद्रह vs पचास via STT alternatives) keep the existing "confirm the number" path.

### Batch 2: known issues #1, #2, #3, #4, #5, #7, #9, with a regression test each

- **#1, #2:**
  - Content-upload intent, which navigates to and guides the Classroom upload.
  - Enrolment with no class offers to create one, then collects names.
- **#3:** a "how do I think" answer from the evidence ledger (known / possible / unknown) plus an offer of a diagnostic check.
- **#4:** "simpler" advances the explain strategy chain.
- **#5:** reading difficulty switches to read-aloud, slower and shorter mode, and confirms it.
- **#7:** a student `start_assessment` action that navigates to Practice with the mode pre-selected and auto-starts it. It does not interrupt a lesson's answer capture when the text is not a number.
- **#9:** the parent sentence never calls low mastery "best".

### Batch 3: frontend reliability

- One shared error and busy pattern for high-impact actions; fix the "Loading…" forever cases.
- Confirmation for voice `domCommand` clicks on Publish/Send/Delete-type buttons.
- Fix the inert Copilot button and the stale closures.
- Route the Tutor and LabTools microphones through the shared language map and stop the dock mic while they record.

### Batch 4: backend robustness

- M1 demo thread errors; M2 clean 503 for embedding failure; M3 index reload; M5 provider error redaction; M6 SDK timeouts.

### Batch 5: tests and documentation

- Mocked provider tests (Gemini and Anthropic request/response parsing, rate limit, timeout, malformed JSON).
- Separately runnable live smoke tests: `tests/live/`, skipped without keys.
- API contract and authorization tests.
- A minimal frontend test setup (Vitest) for the voice controller: echo, barge-in, stale-turn rules.
- Docs: TEST_COVERAGE_MATRIX, KNOWN_ISSUES, AI_VOICE_ARCHITECTURE, SECURITY_AUDIT, FINAL_ENGINEERING_REPORT.

### Needs your decision (architectural or dependency changes; I will not do these without approval)

- **D1. Authentication (C2).** Options:
  - (a) Full: PIN or passcode login per user, a signed session cookie, and role/ownership checks on every route. Large and touches every page.
  - (b) Minimal demo-grade: a server-issued session token at sign-in, bound to role and id. Enforce it on the most sensitive routes: parent links, user patch, messages, persona and voice, deletions, teacher-only reads. Keep student pages working.
  - (c) Leave as-is and document.
  - My recommendation: **(b)** for the hackathon.
- **D2. Docker Compose.** None exists. Should I add a minimal `docker-compose.yml` (one service plus a named volume) so `docker compose up --build` works? Docker Desktop must also be running for me to verify any Docker build.
- **D3. Live provider tests.** If you put keys in a local `.env` (never in chat), I can run the live smoke tests for Gemini, Gnani Prisma, Timbre and Evon. Otherwise these stay unverified.
- **D4. The quiz systems.** Should I keep the three quiz systems separate and only add voice entry points (recommended)? Or unify them? Unifying is an architectural change.

---

## 7. Status after Checkpoints 2 and 3

All approved batches (1–5) and decisions D1 (minimal sessions), D2 (compose file) and D4 (separate quiz systems, voice entry point) were implemented. Results and the remaining items are in [FINAL_ENGINEERING_REPORT.md](FINAL_ENGINEERING_REPORT.md) and [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

Still unverified: Docker (engine not running), live providers (D3: no keys), and real-device voice behaviour.
