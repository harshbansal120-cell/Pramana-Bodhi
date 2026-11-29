# Learning insight features

Eleven features that model *how* a student thinks, built on Guru's concept graph, prerequisite-aware BKT with forgetting
and the misconception engine. Students see them on the **Mind Lab** page; teachers get the simulator and per-student
insight in **Teacher Studio**. Answer checking never moves to a model: keys, counterexamples and steps are checked
with exact arithmetic.

All of them read one evidence log, `guru_attempts`: one row per answered item from any source (lesson, transfer test,
radar check, debate, working, experiment). It stores the context, the stated confidence, the student's words and the
misconceptions the answer matched.

| # | Feature | Module | What it does |
|---|---|---|---|
| 1 | Learning DNA | `guru/dna.py` | Reasoning style comes from *measured* learning gains, not a survey. Also reports error tendencies (reverses operations, skips steps, scale confusion, pattern guessing…), confidence calibration (stated vs actual accuracy) and retention half-lives |
| 2 | Cognitive digital twin | `guru/twin.py` | Each concept is understood, partial, not understood or untested. Shows open misconceptions with the student's words, weak prerequisite links and predicted difficulties. `why(concept)` traces a difficulty back through the prerequisites and quotes the actual responses |
| 3 | Forgetting radar | `guru/radar.py` | Days until recall crosses 60% (`p·e^(−dt/s) = 0.6`), and a short retrieval check before a concept fades. The answer updates stability, which reschedules the next check. A lesson checks a fading prerequisite first: "You learned … 12 days ago" |
| 4 | Socratic debate | `guru/debate.py` | Five claims. The student explains, meets a test case, recognises the contradiction, builds a counterexample (verified exactly), revises and transfers. The four skills are scored separately |
| 5 | Cross-modal working | `guru/working.py` | Accepts typed steps, a canvas drawing or a photo. Images are transcribed by a vision model when a key is set. An exact linear parser checks every line, tags buggy-rule steps and flags *right answer, wrong working* (errors that cancel out). You can point to one step; narration is read like a spoken answer |
| 6 | Counterfactual teaching | `guru/interventions.py` | Five explanation styles: visual, cricket analogy, step-by-step, Socratic, shopping. Each explanation is a trial, and its outcome is the next **unseen** item on that concept. Lift = outcome − what the model predicted. Styles are chosen by Thompson sampling after each has been tried once |
| 7 | Transfer test | `guru/transfer.py` | The same checked problem told in settings the student never learned it in (school, travel, science lab, and lesson stories not yet met). Gives a transfer score next to mastery. Guru runs one transfer item before declaring a concept mastered |
| 8 | Visual experiments | `guru/experiments.py` + `LabTools.jsx` | Fraction bar, percent grid, equation balance, dice simulation, triangle angles. The interaction log is evidence: a direct solution counts more than trial and error, and one-pan balance moves are flagged. Guru offers an experiment after a second failed explanation |
| 9 | Teacher intervention simulator | `guru/simulator.py` | Monte Carlo over each stored learner model: who would benefit, who already understands, who needs individual remediation, which gaps remain, and a prerequisite-first alternative. Results are always labelled as estimates. Also answers spoken questions like "What happens if I spend 20 minutes…?" |
| 10 | Explain My Mistake | `guru/mistakes.py` | A private history for the student: the belief, the response that revealed it, how Guru challenged it, whether it was corrected and whether it is now applied independently. "Three weeks ago, you believed… let's see how you solve it now" starts a discriminating item |
| 11 | Multilingual preservation | `guru/lingua.py` | Switch to English, Hinglish, Hindi, Tamil, Bengali, Marathi or Telugu mid-lesson: the concept, problem and key are kept. Translation must pass a number lock and an English-term lock. A glossary is shown in every language; with no model configured Guru falls back safely |

## HTTP API (`guru/insight_routes.py`)

Student: `GET /api/guru/students/{id}/lab` (everything at once), `/dna`, `/twin`, `/twin/why/{concept}`, `/radar`,
`POST /radar/check`, `/radar/answer`, `GET /transfer`, `POST /transfer/start`, `/transfer/answer`, `GET /mistakes`,
`POST /mistakes/{mid}/retry`, `POST /debate/start`, `/debate/turn`, `POST /working`, `/working/image`,
`GET /working/step/{i}`, `POST /experiments`, `/experiments/{id}/result`, `POST /language`; `GET /api/guru/glossary`.

Teacher: `POST /api/guru/teacher/simulate`, `GET /api/guru/teacher/students/{id}/insight` (DNA, twin and transfer only;
the mistake history stays private to the student).

Tests: `tests/test_insight.py` (32 tests, no network).
