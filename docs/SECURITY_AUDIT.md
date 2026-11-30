# Security and privacy audit

Scope: the local repository, branch `ramam`.

How each finding was checked:
- Read in the code.
- Probed against a live local server where noted.

No legal or regulatory compliance claim is made: none has been assessed.

## Findings and status

| ID | Severity | Finding | Status | Where |
|---|---|---|---|---|
| C1 | **Critical** | The SPA catch-all served **any file** the process could read (`/..%2F..%2F<file>`, `/C:%5C…`). On the Linux deployment that means the student DB at `/var/data/pramana.sqlite`, and likely `/proc/self/environ` with API keys. Confirmed live. | **Fixed.** The resolved path must sit inside `frontend/dist`. Re-probed live: every attempt returns the app shell. | `api.py` spa(), `tests/test_hardening.py` |
| C2 | **Critical** | **No authentication or authorization:** all 195 routes trusted client-sent role and ids. | **Mitigated** (decision D1, minimal sessions). A session token is bound to the signed-in user. Every `/api` route needs one, except status, sign-in and phone webhooks. Teacher-only routes need a teacher. A student sees only their own records. A parent sees only their own linked children. Voice turns must match the session. See *Residual risk*. | `auth.py`, `tests/test_auth.py` |
| C2a | Critical | A parent could link to **any** child via `PATCH /api/agent/users/parent/{id}` `{"children": [...]}`, or via `POST /api/agent/users`. | **Fixed.** New children become teacher-approved link requests. Unlinking is still allowed. | `agent/routes.py` |
| C2b | High | Anyone could make a teacher's **cloned voice** say arbitrary text (`/api/voice/tts` with `persona_id`), or read, delete or modify another teacher's recordings. | **Fixed.** A persona only speaks text the server produced in a reply, or text its owner previews. Persona routes are owner-only. | `voice/routes.py`, `auth.py` |
| H1 | High | Content upload kept a **raw file extension**: `.html`/`.svg` gave stored XSS from `/files/raw`, and a path separator in the extension could write outside `data/raw`. | **Fixed.** Extension allow-list for every upload, plus `X-Content-Type-Options: nosniff` on every response. | `uploads.py`, `school/routes.py`, `api.py` |
| H2 | High | **Unbounded uploads:** a full `read()` everywhere. The STT WebSocket accepted frames of any size. | **Fixed.** Size caps (documents 100 MB, video 500 MB, audio 15 MB, image 8 MB; configurable). STT frames over 64 KB are dropped. Upstream frames capped at 1 MB. 2-minute idle timeout. | `uploads.py`, `voice/routes.py` |
| H3 | High | **Gemini Live token** was unauthenticated and unlimited, so anyone could spend the server's Gemini quota. | **Fixed.** A session is needed, except for the sign-in purpose. Rate-limited to 30/hour per session and 10/hour per anonymous client. | `voice/routes.py` |
| H4 | High | **4-digit child link codes** could be guessed at full speed. | **Mitigated.** 8 attempts per hour per parent in the app, 12 per hour per caller on the phone line. `/api/ivr/codes` is teacher-only. A 4-digit space is still small: see residual risk. | `core/family.py`, `school/ivr_parent.py` |
| H5 | High | The STT WebSocket forwarded **any client text frame** to Gnani (for example `update_settings`). | **Fixed.** Only `commit` and `flush` are forwarded. The socket needs a matching session. | `voice/routes.py` |
| H6 | High | Tests opened the **developer database** (no data-folder isolation). | **Fixed.** `tests/conftest.py` uses a temporary data folder. The dev DB was verified unchanged by the test runs. | `tests/conftest.py` |
| M1 | Medium | **Provider error bodies** (Gnani, Gemini Live, Evon) were returned to browsers. | **Fixed.** Clients get the status code and a category; full bodies are logged server-side. | `voice/gnani.py` `upstream_error` |
| M2 | Medium | The profile picker (`GET /api/agent/users?role=parent`) listed **which children each parent has**. | **Fixed.** Children are only included for teacher sessions. | `agent/routes.py` |
| M3 | Medium | Messages could be marked read or resolved by anyone. | **Fixed.** Only a teacher or the owning parent. | `agent/routes.py` |
| M4 | Medium | Assessment answers and reports were addressed by id alone. | **Fixed.** Owner check. | `api.py` |
| M5 | Medium | Voice "click X" could press Publish, Send or Delete on a misheard word. | **Fixed.** High-impact buttons ask for a yes first. | `voiceControl.js` |
| M6 | Medium | No timeouts on the Anthropic and Gemini SDK calls. | **Fixed.** 60 s cap (`PRAMANA_LLM_TIMEOUT`). | `llm.py` |
| L1 | Low | **Twilio webhooks** do not verify request signatures, so a forged webhook could drive the phone flow. | **Open.** Add `X-Twilio-Signature` validation when a real number is connected. | `school/lowres_routes.py` |
| L2 | Low | CORS allows only the Vite dev origins. It has no security effect without cookies; noted for completeness. | No change | `api.py` |
| L3 | Low | Dev-only npm advisories (moderate) for esbuild/Vite 5 and Vitest 2. The esbuild/Vite ones were already present before this audit. **Production dependencies: 0 vulnerabilities** (`npm audit --omit=dev`). | **Open**: needs a major Vite/Vitest upgrade (approval required) | `frontend/package.json` |
| SQL | — | All SQL values are parameterised. f-strings only interpolate placeholder lists and constant table or column names. | No issue found | — |

## Residual risk: identity is not authenticated

Pramāṇa has no passwords or PINs. People sign in by saying their name, and the profile picker lists everyone.

So **anyone can still choose any profile** and act as that person. Sessions stop:
- raw API calls that skip sign-in;
- cross-role escalation (a student or parent calling teacher actions);
- a parent reaching another family's child;
- self-linking to a child;
- misuse of a teacher's cloned voice.

They do not prove who is speaking. Before real school use, add one of:
- a per-user PIN (simplest, keeps voice-first);
- school SSO for teachers;
- a teacher-issued class code for student sign-in.

## Children's data and third parties

| Flow | What is sent | Notes / recommendation |
|---|---|---|
| Agent LLM (`brain._llm_plan`) | Speaker name and last 8 turns. Teachers: up to 60 students' names with mastery, quoted utterances and parents' messages. Parents: the child's snapshot and teacher messages. | Functional, but more than needed. **Recommended:** pseudonymise names in prompts (map to S1, S2 and back), and drop quoted utterances from teacher prompts unless asked. |
| Gnani Prisma keyterms | Up to 150 student names, for teacher sessions only (after this audit). | Improves name recognition. Disclose to schools. |
| Gnani TTS / Gemini Live | Reply text and microphone audio | Audio is streamed and not stored by Pramāṇa. Teacher consent recordings are stored under `data/voices` and served only to their owner. |
| Translation (`lingua.translate`) | Guru's reply text, which can contain names | Cached on disk under `data/cache`. |
| Logs | Timings, counts and provider status. **No keys or tokens are logged** (checked). | Provider error bodies are now logged server-side only. |

Recording retention:
- Voice-clone consent recordings are kept until the teacher deletes the voice. Delete is owner-only.
- No student audio is stored. Utterances are processed in memory; transcripts are kept in the conversation history.
