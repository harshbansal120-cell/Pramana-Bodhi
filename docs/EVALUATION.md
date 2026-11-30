# Evaluation

What has been measured, how, on what data, and what it does and does not show.

**The short version:** all learner evaluations use **simulated students**. They show that the engine behaves as designed under stated assumptions. **They are not evidence of learning gains in real classrooms.** No real-student study has been run yet; the planned pilot is described at the end.

## Results at a glance

| # | What was evaluated | Population / data | Headline result | Baseline | Type |
|---|---|---|---|---|---|
| 1 | Backend correctness | 392 pytest tests | **385 passed**, 7 skipped (live-provider tests need keys) | — | Automated tests |
| 2 | Frontend correctness | 53 Vitest tests | **53 passed** | — | Automated tests |
| 3 | Interactive demo, end to end | 18-step tour × 3 screen widths, headless Chrome, no backend | **18/18 steps** at each width; 0 backend requests; 0 console errors | — | Automated E2E |
| 4 | Misconception diagnosis in full Guru lessons | **206 simulated students**, 22-turn lessons | Precision **1.00**, recall **0.91**, F1 **0.95**; false labels **0%** (clean and noisy) | Naive one-shot grader: precision 0.875, recall 1.00, F1 0.93; false labels 5% (clean) / 25% (noisy) | **Synthetic** |
| 5 | Reading spoken answers | 34 hand-written utterances (EN, Hinglish, Devanagari, code-mixed) | **34/34** | — | Hand-built test set |
| 6 | Retrieval (grounded tutor) | 58 answerable questions, 996 indexed units | Hybrid hit@3 **0.845**, hit@8 **1.00**, MRR **0.757** | Dense only: 0.793 / 0.983 / 0.741; BM25 only: 0.828 / 0.897 / 0.662 | Hand-built test set |
| 7 | Refusal gate | 58 answerable, 10 off-topic, 10 uncovered in-domain questions | Held-out half: 100% answerable passed, 100% off-topic declined, 80% uncovered declined | Without the rare-term rescue: 89.7% answerable passed | Hand-built test set |
| 8 | Question selection and mastery estimation | 30 simulated students × 8 sessions (stand-in graph) | Mastery gain **+0.118**; final estimate RMSE 0.394, AUC 0.768 | Random +0.010; syllabus order +0.036 | **Synthetic** |
| — | Generation quality (RAGAS faithfulness, relevancy) | — | **Not run.** Needs API keys; no numbers are claimed | — | — |

All runs are on 30 Nov 2026. Every row is re-run automatically in CI except 4–8, which are offline scripts (commands below).

## 1–3. Automated tests

| Suite | What it covers | Command |
|---|---|---|
| Backend `pytest` (`tests/`) | Learner model, quote-lock, sandbox, grading; Guru lessons and diagnosis; the voice agent, intents and multilingual handling; school, family and parent views; access rules (`test_auth.py`); low-resource modes; voice features; hardening; known-issue regressions. Provider keys are blanked by `tests/conftest.py`; `tests/live/` runs only with `PRAMANA_LIVE_TESTS=1` | `python -m pytest -q` |
| Frontend (Vitest) | API client, navigation integrity (voice can reach every page), accessibility helpers, voice control (barge-in, echo), Demo Mode (audio controller, tour engine, router, isolation, data and audio consistency) | `cd frontend && npm test` |
| Demo smoke (`scripts/demo_smoke.py`) | The whole guided tour on the built files only. Fails on any `/api` request, any other-site request (fonts excepted), console errors, sideways scrolling, unfinished steps, or a story that does not appear on screen | `python scripts/demo_smoke.py` |

**Note on skips:** 8 hardening tests serve the built frontend. Without `frontend/dist` they skip, giving 377 passed, 15 skipped. CI builds the frontend first.

**CI:** `.github/workflows/ci.yml` runs on every push. It does a Python syntax check, imports every backend module, runs pytest on Python 3.11 and 3.13, runs the frontend tests and build, runs the demo smoke test, and builds the Docker image.

## 4. Misconception diagnosis benchmark

**Question:** can Guru tell a real misconception from an arithmetic slip or a misheard number, without wrongly labelling children?

**How (`eval/guru_benchmark.py`, offline, no key, fixed seed 7):**
- Simulated students with **known** ground truth take real Guru lessons through the production `session.turn` code, 22 turns each.
- They make arithmetic slips, and are "heard" through a recogniser that sometimes turns "fifteen" into "fifty".
- Two labellers see **the same answers**:
  - **Guru (the product):** a matching answer only raises a hypothesis; Guru asks a discriminating follow-up and confirms only after it.
  - **Naive baseline** (`diagnosis.naive_label`): labels a misconception the first time an answer matches a buggy rule, as a one-shot grader would.

**Population (206 simulated students):**

| Profile | Count |
|---|---|
| No misconception, clean speech | 40 |
| No misconception, noisy (slips + mishearing) | 40 |
| One known misconception, from the 21 in `guru/misconceptions.py` | 126 |

**Metrics:**
- **Precision:** correct misconception labels ÷ all labels given.
- **Recall:** misconceptions correctly labelled ÷ the 126 students who have one.
- **F1:** the harmonic mean of precision and recall.
- **False-label rate:** share of misconception-free students who were given any label, reported separately for the clean and noisy groups.

**Results:**

| | Guru | Naive one-shot |
|---|---|---|
| Correct labels / missed / wrong labels | 115 / 11 / **0** | 126 / 0 / 18 |
| Precision | **1.00** | 0.875 |
| Recall | 0.91 | **1.00** |
| F1 | **0.95** | 0.93 |
| False labels, misconception-free students, clean speech | **0%** | 5% |
| False labels, misconception-free students, noisy speech | **0%** | 25% |

**How to read it:**
- Every Guru confirmation came after a probe; the median was 3 turns to confirm. Guru asked a speech confirmation ("did you say 15 or 50?") 41 times.
- **The trade-off is deliberate.** Guru misses 11 real misconceptions that the naive grader catches (it stops probing after two follow-ups and teaches instead), and in exchange never labels a child who does not hold one. The naive grader wrongly labels 18 times.

**Spoken-answer reading (part of the same script):** 34 utterances, each with the value a teacher would accept. Guru read **34/34** correctly: 17 English, 11 Hinglish, 3 Devanagari, 3 code-mixed. The set includes hedged answers, reasoning given before or after the answer, Hindi fractions ("teen bata chaar"), "dedh", "saadhe" and "pata nahi".

**Limits:**
- The students are simulated from the same 21 buggy rules the engine knows, so this shows the engine finds the rules it encodes under realistic noise. It says nothing about misconceptions outside the library.
- The noise model (slips, one kind of mishearing) is simpler than real classroom speech.
- One seed, so there are no confidence intervals.
- **The results change when the engine changes.** The figures here are from a 30 Nov 2026 re-run on the current code. An earlier run on 28 Nov reported recall 0.93 (naive: 0.88 precision, 0.96 recall); the lesson code changed in between. The run itself is deterministic: repeated runs on the same code give identical results, regardless of Python's hash seed.
- The utterance set is small and was written by the developers.

## 5–7. Retrieval and refusal gate (grounded tutor)

**What and how (`eval/run_retrieval_eval.py`):** no LLM calls, exactly reproducible. It runs over the default probability course: MIT OCW 6.041SC lectures and slides plus Grinstead & Snell, 996 units.

**Test set:** `eval/testset.json`, written by hand, with:
- **58 answerable questions** with gold source locations (37 slide, 16 textbook, 2 video, 3 figure);
- **10 off-topic questions**;
- **10 in-domain questions the material does not cover.** These are the hard negatives.

**Metrics:**
- **hit@k:** a gold location appears in the top k results.
- **MRR:** mean of 1 ÷ the rank of the first gold hit.
- **Gate rates:** the refusal-gate threshold is fitted on half the questions and scored on the other half.

**Results:**

| Retriever | hit@1 | hit@3 | hit@8 | MRR |
|---|---|---|---|---|
| **Hybrid (dense + BM25, used)** | 0.621 | **0.845** | **1.000** | **0.757** |
| Dense only | 0.621 | 0.793 | 0.983 | 0.741 |
| BM25 only | 0.517 | 0.828 | 0.897 | 0.662 |

**Refusal gate:**

| Questions | Answerable passed | Off-topic declined | Uncovered declined |
|---|---|---|---|
| Held-out half (threshold 0.735) | 100% | 100% | 80% |
| All 78 questions | 100% | 90% | 60% |

The gate is tuned never to block answerable questions. Uncovered in-domain questions that pass it are meant to be caught by the generator's own coverage judgement, which is not measured here.

**Limits:**
- The test set is small.
- Gold locations were added for four questions after hand-judging the first run (pooled judging); hit@8 was 0.931 before that.
- The rare-term rule was designed while looking at this set.
- This measures the textbook tutor's retrieval, not Guru.

## 8. Question selection and mastery estimation

**What and how (`eval/simulate.py`):** the production learner model (`learner.py`, unmodified) runs against **30 simulated students**:
- 5 profiles (novice, average, prerequisite gaps, forgetful, strong reviser) × 6 seeds;
- each student has a hidden knowledge state, slip, learning and forgetting rates;
- 8 sessions of 10 questions, 2 days apart.

Every policy meets identical students. **The run used a hand-written stand-in concept graph** of 34 probability concepts (`eval/fixtures/probability_graph.json`).

**Results:**

| Policy | Mastery gain | Difference vs Pramāṇa (95% CI) |
|---|---|---|
| **Pramāṇa selector** | **+0.118** | — |
| Random questions | +0.010 | +0.108 [+0.069, +0.148] |
| Syllabus order | +0.036 | +0.081 [+0.036, +0.125] |

Estimate accuracy against the hidden truth improves up to session 4, then plateaus: RMSE goes from 0.449 to 0.394, and AUC from 0.564 to 0.768.

**What did not work** (reported on purpose):
- **Forgetting component:** it did not improve estimate accuracy, and removing it gave a lower RMSE at 2-day spacing.
- **Prerequisite structure:** its effect on mastery gain (+0.019) has a confidence interval that includes zero.
- **Weekly sessions:** every policy lost mastery. Pramāṇa lost the least.
- **Forgetful profile:** Pramāṇa lost mastery here too (−0.074).

**Limits:**
- The simulated world shares the model's own assumption that prerequisites matter, which favours the model.
- The model was revised three times after seeing earlier runs, so this is not a pre-registered test.

## Reproduce

```bash
pip install -r requirements.txt
cd frontend && npm ci && npm test && npm run build && cd ..   # frontend tests + the build the backend tests and smoke test use
python -m pytest -q                                          # backend: expect 385 passed, 7 skipped
python scripts/ci_import_check.py                            # every backend module imports
python scripts/demo_smoke.py                                 # demo tour, 3 widths (needs Google Chrome; set CHROME=path on Linux/macOS)
python eval/guru_benchmark.py                                # misconception benchmark → eval/results/guru_benchmark.json (deterministic for the same code; ~17 min on a laptop)
python eval/simulate.py                                      # selection/estimation study → eval/results/simulation.json
cd backend && python -m pramana.cli ingest && cd ..          # once, for retrieval (downloads the course; no key needed for parsing and embedding)
python eval/run_retrieval_eval.py                            # retrieval + refusal gate → eval/results/retrieval.json
```

None of these need an API key. `eval/run_ragas.py` (generation quality) does need one, and has not been run.

## Overall limitations

- **No real students yet.** Every learning number above is simulated or hand-built. We do not claim improved learning outcomes.
- **Live providers are not benchmarked.**
  - Gemini, Gemini Live and Gnani (REST) were verified to work in a live audit.
  - Anthropic, Gnani Evon, streaming voice and Twilio were verified manually by the team.
  - There are no latency or recognition-accuracy figures for real classroom audio.
- **Narrow coverage.** Guru's evaluation covers 10 maths concepts and 21 misconceptions. Retrieval is measured on one probability course.
- **Next step: a consented pilot** in design-partner schools. It would measure:
  - first-time understanding of student speech, per language;
  - teacher agreement with flagged misconceptions, by blind review;
  - pre and post tests against a comparison class;
  - teacher time saved.
