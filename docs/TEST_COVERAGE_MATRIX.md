# Test coverage matrix

Coverage is reported by workflow, not by code percentage.

**Columns:**
- **H**: happy path.
- **I**: invalid input.
- **A**: authorization boundary.
- **F**: failure and recovery.
- **P**: persistence verified.
- **E2E**: frontend–backend integration.

**Cell values:**
- ✅: tested.
- ◐: partly tested.
- —: not tested.

**Test types:**
- **E2E (HTTP)**: an end-to-end run against a live uvicorn server with access rules enforced. The script lives in the audit scratchpad and its results are recorded in FINAL_ENGINEERING_REPORT §4. It is not part of `pytest`.
- **Browser E2E**: none exist (no Playwright or Selenium setup). Every "E2E" below is HTTP-level only.
- **Live provider tests** (`tests/live`): **7/7 passed on 2026-11-30** with real Gemini and Gnani keys. Anthropic and Gnani Evon were verified manually by the project owner; they were not run by the audit.

How to run:
- Backend: `python -m pytest tests -q`, currently 375 passed and 7 live tests skipped.
- Frontend: `cd frontend && npm test`, 15 passed.
- Live providers: `PRAMANA_LIVE_TESTS=1 python -m pytest tests/live -rs`.

## Student

| Workflow | Tests | H | I | A | F | P | E2E |
|---|---|---|---|---|---|---|---|
| Voice sign-in (12 languages) | test_multilingual, test_voice_features | ✅ | ✅ | — | ◐ | ✅ | — |
| Guru lesson (start, answer, diagnose) | test_guru, test_agent, test_insight | ✅ | ✅ | ✅ test_auth | ✅ (LLM failure → rules) | ✅ | ✅ HTTP |
| Spoken numbers: Roman, English, **Devanagari** | test_hardening, test_guru, test_known_issues #6 | ✅ | ✅ (confusable 15/50 flagged) | — | — | — | — |
| Simpler → different strategy | test_known_issues #4, test_core | ✅ | — | — | — | ✅ | — |
| Explain / teach-back / transfer | test_core, test_insight | ✅ | ◐ | — | — | ✅ | — |
| "How do I think" (evidence vs unknown) | test_known_issues #3 | ✅ | — | — | — | — | — |
| Reading help / read-aloud | test_known_issues #5 | ✅ | — | — | — | ✅ | — |
| Mock exam / quiz / diagnostic by voice | test_known_issues #7, #7b | ✅ | — | — | ◐ (no course → fallback) | — | ✅ HTTP |
| Textbook Tutor with citations | test_pipeline (mocked LLM) | ✅ | ✅ (off-topic declined, invented quote demoted) | ✅ (chat route) | ✅ (embedding unavailable → 503) | ✅ | — |
| Quiz / mock assessment engine | test_pipeline | ✅ | ✅ (wrong answer key rejected) | ✅ (owner check) | ◐ | ✅ | — |
| Learner model (BKT, forgetting) | test_learner, test_checks | ✅ | ✅ | — | — | ✅ | — |
| Homework answer / submit | test_school, test_lowres | ✅ | ◐ | ✅ (body student_id) | — | ✅ | — |
| Talking-style adaptation | test_parent_portal | ✅ | ✅ (rude words never mirrored) | — | — | ✅ | — |
| Offline packs, shared device, IVR | test_lowres | ✅ | ◐ | — | ◐ | ✅ | — |
| Mind Lab (DNA, twin, radar, debate…) | test_insight | ✅ | ◐ | ◐ (path rule) | — | ✅ | — |

## Teacher

| Workflow | Tests | H | I | A | F | P | E2E |
|---|---|---|---|---|---|---|---|
| Create class by voice | test_school, E2E | ✅ | ✅ (no grade → asks) | ✅ | — | ✅ | ✅ HTTP |
| Enrol new students by voice (count → names → yes) | test_known_issues #1, E2E | ✅ | ✅ (count mismatch) | — | — | ✅ | ✅ HTTP |
| Add content by voice → upload form | test_known_issues #2 | ✅ | — | — | — | — | ◐ (navigation only) |
| Content upload (type allow-list, size cap) | test_hardening, E2E | ✅ | ✅ (.html/.svg/traversal rejected) | ✅ (teacher only) | ✅ (413) | ✅ | ✅ HTTP |
| Assignments: create, publish, grade | test_school, E2E | ✅ | ◐ | ✅ (student cannot publish) | — | ✅ | ✅ HTTP |
| Attendance | test_school, test_parent_portal | ✅ | ◐ | ✅ | — | ✅ | — |
| Analytics, interventions, copilot | test_guru, test_core, test_insight | ✅ | ◐ | ✅ (teacher-only) | — | ✅ | — |
| Parent messages: read, reply | test_voice_features | ✅ | — | ✅ (message ownership) | — | ✅ | ✅ HTTP |
| Voice persona, cloning | test_voice_features, test_auth | ✅ (mocked Gnani) | ◐ | ✅ (owner only; cloned voice speaks only Guru's replies) | ◐ | ✅ | — |
| Approve parent link requests | test_parent_portal, test_auth | ✅ | — | ✅ (parents cannot approve) | — | ✅ | — |

## Parent

| Workflow | Tests | H | I | A | F | P | E2E |
|---|---|---|---|---|---|---|---|
| Link child (code / teacher approval) | test_parent_portal, test_auth, E2E | ✅ | ✅ (bad code, name mismatch) | ✅ (no self-link via profile; code attempts rate-limited) | — | ✅ | ✅ HTTP |
| Portal views (overview … achievements) | test_parent_portal | ✅ | ✅ (empty child) | ✅ (other child 403) | — | ✅ | ✅ HTTP |
| Dictate message → preview → yes | test_known_issues #8, #8b, test_parent_portal | ✅ | — | ✅ | — | ✅ | ✅ HTTP |
| Thinking-pattern question (no labels) | test_known_issues #9 | ✅ | — | — | — | — | — |
| Detailed report | test_known_issues #10 | ✅ | — | ✅ | — | — | — (browser) |
| Parent phone line | test_parent_portal | ✅ | ✅ (bad code) | ◐ (rate-limited codes) | — | ✅ | — |

## Shared, AI and voice

| Area | Tests | Notes |
|---|---|---|
| Access rules (sessions, roles, ownership) | test_auth (17) | Enforced path. Functional tests run with `PRAMANA_AUTH=off` |
| SPA path traversal | test_hardening (7 paths) | Also verified against a live uvicorn server |
| Test isolation from the developer DB | test_hardening | |
| Gemini adapter | test_providers (mocked SDK) + tests/live | Request shape, JSON retry, timeouts, SDK errors, overload fallback. **Live: passed** (all 4 roles) |
| Anthropic adapter | test_providers (mocked SDK) | Structured output, refusal, truncation, timeout. **Live: not run** |
| Gnani Evon | test_providers (mocked HTTP) | Prose-wrapped JSON, 401, 429, 500 (body redacted). **Live: not run** |
| Model fallback, bad plans, invented ids | test_multilingual, test_providers | Invalid action, non-dict, LLM error → rules; invented student not reported |
| Gnani Prisma / Timbre | test_providers (mocked HTTP) + tests/live | Dual pass, a failed pass, redaction, cache, retry. **Live: passed** (Hindi and English round trips) |
| Gemini Live token + session | test_providers, test_live, test_auth + tests/live | Full setup locked, key never returned, rate-limited. **Live: passed**, including a real WebSocket session with the respond tool |
| Voice controller (echo, barge-in, voice clicks) | frontend voiceControl.test.js (11) | jsdom; no real microphone |
| API client (session header, 401 re-sign-in) | frontend api.test.js (4) | |
| Provider selection (Gnani → Live → browser) | test_live | Runtime switching in the browser is **not** automatically tested |

## Known gaps (not covered)

- **No browser end-to-end tests.** UI flows such as the Classroom upload form, Practice auto-start and the dock language picker were checked by build and code review only.
- **Real microphone and speaker behaviour** (barge-in timing, echo gate thresholds, Gemini Live VAD) needs manual testing on a device.
- **Anthropic, Gnani Evon, Gnani streaming, real-device voice and Twilio**: verified manually by the project owner (2026-11-30). They are not automated; `tests/live` covers Anthropic and Evon when their keys are set.
- **Docker is verified**: build, health, restart persistence, no-`.env` start, and clean shutdown (FINAL_ENGINEERING_REPORT §7).
