# Demo Mode: testing

## Automated

### Unit and consistency tests: `frontend/src/demo/demo.test.js` (Vitest, 30 tests, part of `npm test`)

| Area | Checks |
|---|---|
| Audio controller | One clip at a time; a new clip stops the old one; a late `ended` from an old clip is ignored; a blocked autoplay waits for `retry()` instead of skipping; missing and muted clips resolve; pause and resume |
| Scenario engine | Lines play in order with their clip ids; identical runs give identical replies; off-script input gets an honest hint (nothing invented); skipping ahead, seek, reset; normalisation |
| Tour engine | Forward and back with progress; a missing target never blocks; skipping drops the old step's late result; pause holds the action between parts; replay, restart (resets the demo), summary → done, exit stops audio |
| Router (no server) | Fixtures, including ignorable query parameters; an unknown GET → 404 and is recorded; writes outside the script → 403 and change nothing; enrolment changes only demo state, the fixture is untouched, Reset removes it; a parent message reaches parent and teacher views; a voice "haan" sends the read-back text; fake demo tokens; clip ids on voice turns |
| Fetch guard and isolation | In the demo, `fetch('/api/…')` and the TTS call never reach the network and `WebSocket` is refused; outside the demo, the real fetch is used again; exiting removes every demo key and leaves the real app's keys untouched |
| Consistency | Every conversation line has a clip speaking exactly that text; every clip file exists and is local; tour steps use real pages, existing clips and existing turns; the tour's claims match the captured replies (misconception at turn 3, transfer, the teacher's reply names Rohan, "bhej doon?", sent); Asha's mastery is equal on the student, teacher and parent screens; the data is fictional and contains no keys |

### Smoke test with no backend and no keys: `scripts/demo_smoke.py`

```
cd frontend && npm run build && cd ..
python scripts/demo_smoke.py            # 360, 768 and 1366 px wide (sound on at 1366)
python scripts/demo_smoke.py --quick    # 1366 px, sound off
```

It serves **only the built files** (no `/api` exists) and clicks through the whole tour in headless Chrome.

**It fails on any of these:**
- a request to `/api`;
- a request to another site (fonts excepted);
- a console error or exception;
- a missing popup, or a step that never finishes;
- horizontal scrolling;
- a GET the router could not answer;
- the story not appearing on screen: Guru's misconception reasoning, the enrolled students, the parent's message.

**Optional outputs:**
- `DEMO_SMOKE_SHOTS=<folder>` saves a screenshot of every step.
- `DEMO_SMOKE_REPORT=<file>` writes a JSON report.

**Start-up:** headless Chrome occasionally drops its DevTools connection at start-up; the script then retries once.

## Results (30 Nov 2026)

| Suite | Result |
|---|---|
| Frontend `npm test` | **53 passed** (30 demo tests + 23 existing) |
| Backend `pytest` | **378 passed**, 7 skipped (unchanged by Demo Mode) |
| `vite build` | Passes; `data.json` builds as its own lazy chunk |
| Smoke 360 px | PASS: 18/18 steps, 0 missing targets, 0 `/api` requests, 0 external requests, no console errors |
| Smoke 768 px | PASS: same |
| Smoke 1366 px, sound on | PASS: same, with real audio playback (each voice step waited for its clips to end) |

## Manual checklist (a real browser with speakers)

1. Open the app and choose **Explore the interactive demo → Start the full tour**. The banner reads "Demo mode · Fictional school · nothing is saved or sent".
2. If the browser blocks audio, **▶ Play the audio** appears; one click continues.
3. Check the tour controls during a voice step:
   - Pause stops the audio and Resume continues it;
   - Skip moves on at once with no overlapping audio;
   - Replay plays the step again without duplicating the conversation;
   - ← and → work; Esc pauses.
4. On a phone (or a narrow window), the popup is a sheet and never covers the highlighted part.
5. **Explore on my own:**
   - Tap the microphone: the next scripted line plays.
   - Type something else: you get the "follows a script" hint.
   - Try "Create a class": "Not available in the demo".
6. **Reset demo** removes Nikhil, Pooja and the sent message, then restarts the tour.
7. **Exit demo** returns to the real Welcome screen. Signing in afterwards uses the real server, and no demo user appears in the real lists.
8. Screen reader: the step heading is focused on each step, and the controls are buttons with names.

## Not covered

- Real microphone input is not simulated in the demo; the microphone plays the scripted lines.
- Voice enrolment needs the AI model, so the demo shows enrolment on the Classroom screen instead (see `DEMO_SCENARIOS.md`).
- Browsers other than Chrome were not tested automatically.
