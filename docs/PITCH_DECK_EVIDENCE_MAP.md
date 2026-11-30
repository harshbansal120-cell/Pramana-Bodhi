# Pitch deck evidence map

Each product claim in the deck, with the evidence behind it, its status and the qualification used. External figures are in `PITCH_DECK_RESEARCH.md`.

**Status:**
- **Built** — implemented and covered by tests or a verified run.
- **Partial** — works, with stated limits.
- **Planned** — not built.

| Claim (slide) | Evidence | Status | Qualification in the deck |
|---|---|---|---|
| Socratic voice maths lessons, 10 concepts, Classes 7–9 (4, 8) | `guru/session.py`, `guru/curriculum.py` (10 concepts) | Built | Maths only |
| 21 misconceptions as executable buggy rules (4, 8) | `guru/misconceptions.py` (`len(BY_ID) == 21`) | Built | — |
| Hypothesis, then discriminating probe, then confirmation (5, 8) | `guru/diagnosis.py`, `problems.make(probe_for=…)`; benchmark: probe_before_confirm 1.0, median 3 turns | Built | — |
| Asha's lesson transcript (5) | Captured from the real `/api/agent/turn` by `scripts/build_demo_data.py` → `frontend/src/demo/data.json` | Built | Rules mode, no AI key; only Asha's words scripted; numbers vary between data rebuilds |
| BKT with prerequisites and forgetting (8) | `learner.py`; per-concept stability | Built | — |
| Learning DNA, memory, forgetting radar (8) | `guru/dna.py`, `memory.py`, `radar.py` | Built | — |
| Grounded answers with quote-lock (8) | `grounding.py`, `embed.py` | Built | English-centred retrieval |
| Numbers locked against data (8) | `agent/brain.py: numbers_locked` | Built | — |
| Benchmark: precision 1.00, recall 0.91, 0% false labels (8, 19) | `eval/results/guru_benchmark.json` (206 students, re-run 30 Nov 2026 on the current code) | Built | Labelled **synthetic** |
| Spoken-answer reading 34/34 (19) | same file, `reading` | Built | Small set |
| Retrieval hit@3 0.845, hit@8 1.00, MRR 0.757 (19) | `eval/results/retrieval.json` | Built | Probability course corpus |
| Gnani Prisma v3.0 STT with code-mix, optional dual pass, key terms, previous-line context (6) | `voice/gnani.py: transcribe` | Built | — |
| Timbre v3.0 TTS, 11 language settings, speeds 0.8/1.0/1.2, disk cache (6) | `voice/gnani.py: TTS_LANG, TIMBRE_SPEEDS, synthesize` | Built | Odia sent as auto-detect |
| Fallback Gnani → Gemini Live → browser (6, 15, 16) | `frontend/src/voice/useVoiceAgent.js` (`fallToLiveRef`, browser path) | Built | Quality changes on fallback |
| VAD with adaptive noise floor, browser noise suppression, echo gate (6) | `frontend/src/voice/recorder.js`, `voiceControl.js`; docstring in `gnani.py` | Built | Reduces, does not remove, noise |
| Barge-in, repeat/simpler/hint, "15 or 50?" confirmation (6) | `useVoiceAgent.js` (`shouldBargeIn`), `guru/diagnosis.py` | Built | Owner-verified in a real browser |
| Gemini overload retry, 15 s cap, Gnani 429 retry (15) | docs/KNOWN_ISSUES.md; `llm.py`, `voice/gnani.py` | Built | — |
| Rules brain with no key (6, 15) | `agent/intents.py`, `agent/brain.py`; `/api/agent/brain-health` | Built | Narrower; voice enrolment needs an LLM |
| Teacher voice clone `vachana-vc-v1` from a ~25 s recording, consent line first, deletable (7) | `voice/persona.py` docstring and schema (`consent_text`, `consent_at`), `gnani.clone_embedding` | Built | Students see it is an AI version |
| Teacher phrases inserted by code around replies, no digits (7) | `voice/persona.py` | Built | Not prosody transfer |
| Student style adaptation (formality, fillers, energy, length, code-mix, humour) (7) | `guru/style.py` docstring | Built | No model training; content never changed |
| Read-aloud mode ("mujhe padhna nahi aata") (7, 10) | `core/student_voice.py` | Built | — |
| Speaking practice from acoustic features (7) | `speech/acoustics.py`, `speech/assess.py` | Built | — |
| Teacher Insights, simulator, practice and oral tests with computed keys (9) | `guru/teacher.py`, `guru/simulator.py`, `guru/problems.py`; `pages/Teacher.jsx` | Built | Simulator outputs labelled as estimates |
| Homework by voice, sent only after "haan" (9) | Captured teacher conversation in `frontend/src/demo/data.json`; `school/voice.py` | Built | — |
| Parent plain-language week, home activity, messages read back (9) | `core/family.py` (`parent_reasons`), `agent/messages.py`; captured parent conversation | Built | — |
| Voice sign-in; sessions and role rules (9) | `agent/onboard.py`, `auth.py`, `tests/test_auth.py` | Partial | No PIN or password |
| Shared-device mode (10) | `school/devices.py`, `tests/test_lowres.py` | Built | — |
| Classroom (projector) mode (10) | `school/live_class.py`, `pages/ClassMode.jsx` | Built | — |
| Offline packs, sync later (10) | `school/offline.py`, `frontend/src/offline/store.js`, `public/sw.js` | Partial | Voice and AI need the internet |
| Basic-phone IVR over Twilio (10) | `school/ivr.py`, `ivr_parent.py`; Twilio verified manually by the team (KNOWN_ISSUES) | Built | Not piloted |
| Blind and low-vision access (10) | Voice-complete core flows; `frontend/src/a11y.js`; DESIGN_SYSTEM.md | Partial | No screen-reader-first mode |
| Sensitive-topic private Q&A (11) | Grounded tutor only, which declines uncovered questions | Planned | Needs content review and safeguards |
| Philosophy dialogue (11) | Socratic debate exists for maths claims (`guru/debate.py`) | Planned | Not evaluated |
| Test counts: 378 backend, 53 frontend, smoke test (13, 19) | Runs on 30 Nov 2026: pytest 378 passed / 7 skipped; vitest 53 passed; `scripts/demo_smoke.py` PASS | Built | — |
| Wispr Flow used to dictate prompts, docs and voice-test notes (16) | Team statement (30 Nov 2026) | — | Development only; not a runtime dependency; no metrics claimed |
| Live deployment link (1) | `render.yaml`; URL supplied by the team | — | Free tier; redeploy needed for the latest changes |
| Launch stages, SOM numbers, pricing models (12, 18) | Plans | Planned | No partnerships, users or revenue claimed |

## Claims deliberately left out
- Learning-outcome improvement: there is no real-student data.
- Latency figures: none published.
- Gnani prices: not public.
- Universal language or accent coverage.
- That the codebase was built hands-free, or any Wispr Flow usage metrics.
- Any partnership or endorsement, including with DIKSHA, Bhashini or state programmes.
