# Known issues, limitations and risks (after the engineering audit)

## Verification status (environment)

| Item | Status |
|---|---|
| Gemini (all model roles), Gemini Live, Gnani Prisma and Timbre (REST) | Verified live by the audit on 2026-11-30 (FINAL_ENGINEERING_REPORT §7) |
| Anthropic and Gnani Evon (LLM) | verified by the project owner on 2026-11-30 (manual check; not re-run by the audit) |
| Gnani streaming (WebSocket STT/TTS, `GNANI_STREAMING=1`) | verified by the project owner on 2026-11-30 (manual check; not re-run by the audit) |
| Browser behaviour: microphone permissions, barge-in timing, echo gate, Gemini Live VAD | verified by the project owner on 2026-11-30 (manual check; not re-run by the audit) |
| Twilio phone flows (`/api/ivr/twilio`, `/api/ivr/parent/twilio`) | verified by the project owner on 2026-11-30 (manual check; not re-run by the audit) |
| Docker compose | Verified by the audit on 2026-11-30 |

## Provider behaviour observed live (2026-11-30)

- **Gemini models are intermittently overloaded** ("503 UNAVAILABLE … high demand", "504 DEADLINE_EXCEEDED"); the same model answered minutes later.
  - Mitigation: a call that fails this way is retried on another configured model, for that call only. Voice turns and translations are capped at 15 s (`PRAMANA_AGENT_TIMEOUT`); after that the rules answer and the original text is shown.
- **Gnani rate-limits bursts (429) and sometimes resets connections.** One retry is built in. The dual-pass STT sends two requests per utterance, which doubles the rate.
- **A translation can still fall back to the original Roman text** when the model is slow at that moment. This is logged as `pramana.lingua` "translation … failed".

## Open issues

1. **Identity is not authenticated.** There are no passwords or PINs, and anyone can pick any profile. Sessions only stop raw-API abuse and cross-role access (docs/SECURITY_AUDIT.md). A PIN or school login is needed before real school use.
2. **Hosted demo data is lost on restart.** The Render free plan has no persistent disk at `/var/data`.
3. **Three separate quiz systems:** textbook assessments, Guru practice sets and school homework. They are kept separate by decision D4.
   - Voice now opens the textbook Practice engine only when a course is ingested.
   - Otherwise it uses the maths check test or mixed practice.
4. **Two tutors with separate state.**
   - The textbook Tutor uses `chats` and the probability concept graph.
   - Guru uses `guru_turns` and the maths curriculum.
   - Both write the shared `mastery` table under different concept ids.
5. **Devanagari "दो"** is always read as 2, even when it means "give" ("मुझे दो सवाल दो" reads 2). This is pre-existing and left as is, because "दो" as a number is common in answers.
6. **The rules fallback is keyword- and TF-IDF-based.** With an AI model configured, understanding is by meaning; without one, unusual phrasings can still land on the role default. Check `/api/agent/brain-health`.
7. **Agent prompts include student names.** Pseudonymisation is recommended (SECURITY_AUDIT, children's data).
8. **Twilio webhook signatures are not verified.**
9. **Dev-only npm advisories** (Vite 5 / esbuild, Vitest 2). Fixing them needs a major upgrade (approval).
10. **Frontend accessibility.** Many inputs are labelled only by a placeholder, some buttons are emoji-only, and clickable rows and SVG nodes are not keyboard-reachable. The audit fixed errors and busy states, not these.
11. **Silent failures remain in secondary panels** (Lab tools, Modes, VoiceHome). The main actions now report errors.
12. **`tests/test_pipeline.py`** needs `fastembed` and `rank-bm25` installed, plus a one-time internet download of the embedding model (cached under the temp folder `pramana-test-models`).

## Weak but kept (not removed, by instruction)

- **The textbook Tutor's suggestion chips** are about the probability course, while the app teaches school maths.
- **`guru/grounding.passage`** does keyword-only search over attached sources, and its `index` argument is unused.
- **`eval/guru_benchmark.py`** results exist, but the Evaluation page does not show them.
