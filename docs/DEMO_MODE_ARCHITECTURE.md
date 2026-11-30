# Demo Mode: architecture

Demo Mode is a guided, interactive tour of the **real** Pramāṇa Bodhi screens, using a fictional school. It runs entirely in the browser:

- no account, no backend and no API keys;
- no AI, speech-to-text or text-to-speech calls;
- nothing written to any database.

**Starting it:** on the Welcome screen, choose **Explore the interactive demo**. You can take the full tour or one role (Student, Teacher or Parent).

## The parts

| Part | File | What it does |
|---|---|---|
| Flag and demo state | `frontend/src/demo/state.js` | `pramana.demo` in sessionStorage (this tab only). Demo changes live in `pramana.demo.state`, never in the real app's keys. **Reset** and **Exit** delete them. |
| Router | `frontend/src/demo/router.js` | Answers every `/api` request from `data.json`, with the visitor's demo changes laid on top (see "How requests are answered"). |
| Fetch guard | `router.js` (`installFetchGuard`), installed in `main.jsx` | Inert outside the demo. While the flag is on, it sits in front of `window.fetch`: every same-origin `/api` call is answered by the router, including raw calls such as TTS and metrics. Opening a `WebSocket` throws. |
| Scenario engine | `frontend/src/demo/scenarios.js` | Deterministic replies to the voice conversations. It keeps one position per role. Off-script input gets an honest "this demo follows a script" hint, never an invented answer. |
| Audio controller | `frontend/src/demo/audio.js` | Plays one prerecorded clip at a time (details below). |
| Tour engine | `frontend/src/demo/tourEngine.js` | Step state: next, back, replay, restart, pause, resume and exit. Every step change takes a new token, so late work from an older step is dropped. A missing target never blocks the tour. It has no React or DOM code, so it is unit-tested directly. |
| Tour UI | `frontend/src/demo/DemoLayer.jsx`, `demo.css` | Details below. |
| Steps | `frontend/src/demo/tours.js` | 18 steps (see `DEMO_SCENARIOS.md`). |

**Audio controller in detail:**
- Each play gets an epoch, so stale `ended` callbacks are ignored.
- When the browser blocks autoplay, the clip waits in the `blocked` state and the popup shows **▶ Play the audio**; the clip is never silently skipped.
- Muting keeps the captions and the tour flowing.

**Tour UI in detail:**
- the Demo-mode banner, with Reset demo and Exit demo;
- a spotlight on the target;
- an anchored popup (a bottom or top sheet on narrow screens);
- controls: Back, Replay, Pause/Resume, Sound, Next/Skip, Restart and Exit tour;
- a progress bar;
- keys: → next, ← back, P pause, Esc pause;
- the completion summary.

**Changes to the existing app (small):**
- `App.jsx`:
  - the demo entry card on the Welcome screen;
  - `DemoLayer` is mounted while the flag is on;
  - in the demo, the session is not saved to localStorage, and the saved real session is not restored.
- `api.js`: the fake demo token is kept in memory only.
- `useVoiceAgent.js`, in demo mode:
  - replies play their clip through the demo audio controller (`res.demo_audio`), never Gnani, Gemini or browser speech;
  - tapping the microphone plays the next scripted line through `demoTalk()`: its clip plays while the caption fills in (the simulated transcript), then it goes through the same `send()` path as real speech;
  - latency metrics are not sent.

The backend is unchanged.

## How requests are answered

| Request | Demo answer |
|---|---|
| `GET` with a captured fixture | The fixture, plus demo changes: enrolled students, saved attendance, sent messages, homework sent by voice |
| `GET` that differs only by `seen` / `student_id` | The same fixture |
| Any other `GET` | 404 "Not available in the demo". It is recorded in `window.__pramanaDemo.misses`, and the smoke test fails on it. |
| `POST /api/auth/session`, `/logout` | A fake `demo-session` token / ok |
| `POST /api/agent/turn` | The scenario engine (the captured reply, plus clip ids) |
| Enrol students, save attendance, parent message, Guru "New lesson" | Simulated in demo state |
| Every other write | 403 "Not available in the demo. Nothing was changed." The screen shows it in its normal error place. |

## Where the data comes from (and why it is consistent)

`python scripts/build_demo_data.py` builds `frontend/src/demo/data.json` in four steps:

1. **Seed.** It seeds a fictional school into a **temporary** data folder, never the developer or production database. All provider keys are removed and `PRAMANA_AUTH=off`.
   - The lessons are real simulated conversations through the Guru engine.
   - There is a week of attendance, two homework assignments, an exam, notes, a parent link and a message.
2. **Snapshot.** It requests every GET endpoint the toured screens call (FastAPI TestClient) and saves the responses as fixtures (61 in the current data; the next rebuild also captures two query-string variants that the router already maps).
3. **Capture the conversations.** It sends the scripted words to the real `/api/agent/turn` (rules brain, no AI) and saves the engine's replies.
   - In the lesson, Asha's answers are worked out from each question the engine actually asked.
   - This runs after the snapshot, so it cannot change the screens' fixtures.
4. **Result.** Every number on every screen comes from one snapshot of one engine run. Asha's mastery is identical on the student, teacher and parent screens, and a test checks this.

`python scripts/build_demo_audio.py` then records each line once with Gnani; see `DEMO_AUDIO_ASSETS.md`.

**Rebuilding the data changes the generated IDs and the lesson's numbers**, so rebuild the audio straight after. The tests fail if any clip's text no longer matches the data.

## Security and privacy

- **The demo flag is a UI switch, not a security boundary.**
  - The server does not know about it and its access rules are unchanged.
  - The demo is safe because the browser never calls the server while the flag is on, not because the server trusts a flag.
  - Someone who sets the flag by hand only gets the bundled fictional data.
- **No real data.** All people, the school and the records are fictional (`meta.school` says so, and a test checks it). The data contains no keys (also tested).
- **No external calls.**
  - The smoke test records every network request during the tour: 0 to `/api`, 0 to other sites.
  - The only external requests in the app are the Noto web fonts (Google Fonts), loaded by `index.html` for the whole app. They are static font files, not an AI or speech service.
- **No data written.** Demo changes stay in this tab's sessionStorage. Exiting the demo removes every `pramana.demo*` key and reloads into the real Welcome screen. The real app's `pramana.session` and `pramana.token` are never written by the demo.

## Bundle size

- `data.json` (about 210 KB, 30 KB gzipped) is a separate chunk, loaded only when the demo starts.
- The audio (about 4.4 MB, 33 MP3 files in `frontend/public/demo/audio/`) is fetched clip by clip as the tour plays.
- The demo code itself is small and sits in the main bundle (it is inert unless the flag is on).
