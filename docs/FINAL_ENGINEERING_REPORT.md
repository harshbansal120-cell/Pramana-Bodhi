# Final engineering report

*Product name: **Pramāṇa Bodhi** (renamed from Pramāṇa Guru after this audit; the code package is still `pramana`).*

Local working tree only. **Nothing was committed, pushed, deployed or synchronised.** Branch `ramam`, from a clean tree at `7d0d21b`.

The detail lives in:
- [ENGINEERING_AUDIT](ENGINEERING_AUDIT.md): architecture, feature inventory, defects;
- [TEST_COVERAGE_MATRIX](TEST_COVERAGE_MATRIX.md);
- [SECURITY_AUDIT](SECURITY_AUDIT.md);
- [AI_VOICE_ARCHITECTURE](AI_VOICE_ARCHITECTURE.md);
- [KNOWN_ISSUES](KNOWN_ISSUES.md).

## 1. Original state (baseline)

- **Backend tests:** 268 passed, 6 errors. The errors came from `fastembed` and `rank-bm25` (in requirements.txt) not being installed locally. After installing them: 274/274.
- **Frontend:** no tests, no lint. The production build passed.
- **Docker:** not verifiable (engine not running). There was no compose file.
- **Startup with no `.env` and no keys:** OK.
- **The 10 known issues** (reproduced first):
  - broken: #2, #3, #5, #6 ("एक सौ बीस" was read as 20) and #7 (a mock-exam request mid-lesson was marked as an answer);
  - partial: #1, #4, #9;
  - working: #8 and #10.
- **Critical defects:**
  - arbitrary file read through the SPA route (confirmed live);
  - no authentication or authorization on any of 195 routes;
  - tests able to open the developer DB.

## 2. Problems found and fixed (by batch)

| Batch | Fixed |
|---|---|
| 1 Critical | **File-read hole closed** (path containment). **Uploads**: extension allow-list, size caps, `nosniff`, capped STT socket. **Test isolation** (temporary data folder; shared model cache). **Devanagari numbers** 0–100, scales, साढ़े/सवा/पौने/डेढ़/ढाई, चौथाई/तिहाई, प्रतिशत; plus the Roman bug where "saadhe teen sau" read as nothing. |
| 2 Known issues | **#1** enrolment offers to create the class, keeps the count, collects the names by voice, reads them back and enrols on yes. **#2** a new `add_content` action opens and highlights the Classroom upload form. **#3** `thinking_profile`: evidence, possible and unknown, plus a diagnostic offer, with no personality claims. **#4** a repeated "simpler" moves along the strategy chain. **#5** `reading_help`: read-aloud, slower voice, voice always on. **#6** numbers. **#7** `start_assessment`: Practice auto-starts the requested mode when a course exists; otherwise the maths check test or mixed practice. **#8b** English-order dictation ("tell the teacher that…") is now a message. **#9** `child_thinking` refuses labels; low mastery is never called "best". |
| 2 (found while fixing) | Showing a Devanagari speaker a letter-by-letter transliteration of Guru's reply garbled English words. Now: a real translation when a model is available, else the readable original. Transliteration is used only for the browser's Hindi voice. Two **regexes containing backspace characters** instead of `\b` (one in the message classifier, from earlier work) were found by a byte scan and fixed. |
| 3 Frontend | One `useAction` pattern (busy state, visible error, double-click ignored) on Send, Publish, Create class, Save attendance, Grade, interventions, link approvals and Parent Portal actions. Profile forms and Today Submit no longer stay stuck "busy". Dashboard, Evaluation, Today and Journey show an error and retry instead of "Loading…" forever. Copilot's inert **Support worksheet** button now generates materials; stale `setTimeout(makePlan)` closures removed. Bare-`fetch` DELETEs now check errors. Demo seeding handles failure. **Voice clicks on Publish/Send/Delete ask for a yes.** The Tutor and Mind Lab microphones support 12 languages, report errors, and take the microphone from the dock. |
| 4 Backend | Demo-class thread failures recorded on the job. Embedding model unavailable gives **503** (was 500). Guru and school uploads refresh the Tutor's search index. Provider error bodies redacted. SDK timeouts (60 s). STT proxy: idle timeout, control-message allow-list. |
| D1 Access rules | `auth.py`: sessions issued at sign-in (all sign-in paths go through `pick()`); one middleware (public / teacher-only / student-scoped / parent-scoped); voice turn bound to the session; no self-linking to children; a cloned teacher voice only speaks Guru's own replies; owner-only personas; Live token and child-code rate limits; the frontend renews the session on 401. Decision D1 asked for this on the sensitive routes; it covers every `/api` route except the public ones. |
| D2 Docker | `docker-compose.yml` (one service, named volume, health check, optional `.env`). `.env.example` documents the new variables. render.yaml comment corrected; data-loss note added. |
| 5 Tests and docs | New: `test_hardening` (35), `test_known_issues` (18), `test_auth` (17), `test_providers` (19, mocked), `tests/live` (7, opt-in). Frontend Vitest: `voiceControl.test.js` (11), `api.test.js` (4). Six documents. |

Defects: about 40 are catalogued across ENGINEERING_AUDIT §4–5 and SECURITY_AUDIT. Every critical and high finding is fixed or mitigated; the one remaining critical item is unauthenticated identity (C2), which is only mitigated. The issues still open are listed in KNOWN_ISSUES ("Open issues").

## 3. Tests at the end

| Suite | Result |
|---|---|
| Backend `python -m pytest tests` | **364 passed, 7 skipped.** The 7 skipped are the live-provider tests, which need `PRAMANA_LIVE_TESTS=1` and keys |
| Frontend `npm test` | **15 passed** |
| Production build `vite build` | Pass |
| HTTP end-to-end on a live server with access rules enforced | **19/19**: student lesson and mock exam; teacher class, voice enrolment, upload (HTML refused), assignment and publish (student refused); parent links by code, overview, other child refused, message preview, yes, teacher sees it |
| Path-traversal re-probe on a live server | Closed |
| Python 3.11 scan, control-character scan, `git diff --check` | Clean |
| Developer DB `data/pramana.sqlite` | No rows written. Once, at 01:10:45, an ad-hoc import check of mine created 4 empty `family_*` tables in it (see §6). A pre-audit backup is in the session scratchpad |

Live AI provider tests run: **0**. Live voice provider tests run: **0**. There are no credentials on this machine. Mocked boundary tests cover request construction, parsing and failures.

## 4. Docker

Not verified: the Docker Desktop engine was not running during the audit. To verify, start Docker Desktop, then run:

```
docker compose up --build
docker compose ps
curl -s localhost:10000/api/status
```

The service should report as healthy and `/api/status` should return 200.

## 5. Remaining work before submission

1. Start Docker and verify compose (start-up, health, restart, a run without `.env`).
2. Put keys in `.env` and run `tests/live`. Check `/api/agent/brain-health` reports `"ai": true` on the deployed `PRAMANA_AGENT`.
3. A manual device pass for voice: barge-in, the echo gate, Gnani → Live fallback, and Hindi read-aloud.
4. Decide on a PIN or school login (identity is still unauthenticated) and on name pseudonymisation in LLM prompts.
5. Render: attach a persistent disk, or accept that demo data resets.

## 6. Notes for review

- **Deliberate behaviour changes:**
  - Every `/api` route now needs a session; the frontend obtains one automatically at sign-in.
  - A parent's profile no longer links children directly; it creates teacher-approved requests.
  - The voice provider test was updated earlier to the Gnani-first order you asked for.
- **One existing test was rewritten** (`test_agent.py::test_answer_text_is_used_only_when_the_reader_finds_no_number`). Its premise ("the reader cannot read साठ") became false once Devanagari numbers were fixed. It now uses a phrase with no number, and a new stricter test checks that a number the reader finds wins over the model's text. The rewrite is shown in the diff.
- **Dev DB incident:** at 01:10:45 my bare `python -c "import pramana.api"` (without `PRAMANA_DATA`) made the app create 4 **empty** `family_*` tables in `data/pramana.sqlite`. No rows were written. I did not restore the backup, because overwriting the DB needs your approval.

## 7. Live verification (2026-11-30, with real Gemini and Gnani keys)

Keys are in a local, git-ignored `.env`. The normal test suite now blanks them (`tests/conftest.py`) so it never makes paid calls.

### What was verified live

| Check | Result |
|---|---|
| `tests/live` (`PRAMANA_LIVE_TESTS=1`) | **7/7 passed**: all four Gemini model roles (agent `3.5-flash-lite`, generator and bulk `3.8-flash`, verifier `3.7-flash`), the Gemini Live token, and Gnani Timbre → Prisma round trips in Hindi and English |
| Gemini Live, real WebSocket session | Setup accepted. Guru's line spoken verbatim (~3.6 s of audio in about 6–7 s). The `respond` tool was called with the user's exact words, and Pramāṇa's reply was spoken verbatim |
| App end to end with real AI and voice | brain-health `ai: true`. Free phrasing → percentages lesson via the LLM (2.3 s). Hindi hint request (2.3 s). Teacher worksheet request (1.3 s). A Tamil parent answered in Tamil. TTS route 0.7 s. STT route heard "एक सौ बीस।" plus digits "120" (1.7 s). Live token through the app |
| Docker | `docker compose up --build` builds and reports **healthy**. Endpoints 200. Traversal probes inside Linux (`/proc/self/environ`, `/etc/passwd`, the DB) return the app shell. Data **persists across a restart**. A voice turn is understood by the LLM in the container. Logs contain no key text and no errors. **Without `.env`** the image starts and reports "basic rules" and browser voice. `docker compose down -v` is clean |

### Defects only the live services revealed (fixed, with regression tests)

1. **Gemini Live never worked.**
   - The token request used a non-existent field (`liveConnectConstraints`) and the `v1beta` endpoint. Both the full and the fallback request were rejected with 400, so the app always fell back.
   - Fixed: `v1alpha` `auth_tokens` with `bidiGenerateContentSetup` (the whole setup locked), and the `v1alpha` `BidiGenerateContentConstrained` WebSocket. This shape was confirmed against the SDK and the live API.
   - The two mocked tests that encoded the wrong shape were corrected.
2. **Punctuated transcripts broke answers.** Gnani ends transcripts with a full stop. "The answer is 25." read as nothing, "x = 7." as nothing, and "**3/4.**" as **3**, which marked a correct answer wrong and recorded false evidence. Fixed in the tokenizer.
3. **Gemini overload held voice turns for 60 s or more.**
   - Seen: "503 high demand" and "504 deadline" on one model while another answered.
   - Fixed: overload falls back to another configured model for that call only. Voice understanding and translation are capped at 15 s. Translation uses the fast model (a turn measured at 68.9 s now takes 2.3 s).
4. **Gnani connection resets and 429 bursts** failed a spoken reply. Fixed: one retry in the shared Gnani request function.
5. **Test isolation:** with a `.env` present, the test suite picked up the real keys and made a real call. Fixed: `conftest` blanks the provider keys unless running a live test.

Two failures in the first live run were mistakes in **my live test** (MP3 audio labelled as WAV, and a duplicate language list). They were corrected in `tests/live`.

### Final numbers

| Suite | Result |
|---|---|
| Backend tests | 375 passed, 7 skipped (the live tests, run separately) |
| Live provider tests | 7 passed |
| Frontend tests | 15 passed |
| Build | Pass |

### Verified by the project owner

The owner checked these manually on 2026-11-30; the audit did not re-run them:
- Anthropic and Gnani Evon.
- Gnani streaming mode.
- A real browser with a microphone and speakers (barge-in timing, echo gate).
- Twilio phone numbers.

**Please rotate both keys:** they were pasted into a chat transcript.
