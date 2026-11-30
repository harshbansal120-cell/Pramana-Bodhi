# Guru (the voice teacher of Pramāṇa Bodhi): technical blueprint

*An AI teacher that understands how you think.*

Guru turns Pramāṇa Bodhi's evidence-grounded learning engine into a voice-first Socratic maths teacher
for Class 7–9 (fractions, percentages, linear equations), with a Teacher Intelligence Studio on top.
It does not just answer doubts. It teaches, asks questions, works out why an answer went wrong, remembers
what it found, and changes the lesson to fit.

The design rule is the same one Pramāṇa follows: **nothing reaches a student or a teacher unless a
mechanical check has passed.** In Guru that means:

| Claim Guru makes | The check that backs it |
|---|---|
| "The answer is 50" | The answer key is computed by code with exact fractions; no model writes keys |
| "You may be dividing the percentage by the amount" | The student's number equals the output of that buggy rule, run as code |
| "This is a persistent misconception" | Matched on ≥ 2 different items, one of them a follow-up built so that the rule and the truth disagree, and posterior ≥ 0.85 |
| "Did you say fifteen or fifty?" | The heard number is a known recogniser confusion of the key, or the recogniser's alternatives disagree; nothing is diagnosed from it |
| "From your textbook, p. 3: …" | The quote is found again in the cited page by the quote-lock check (`pramana.grounding.locate_quote`) |
| "18 of 42 students struggle with …" | Counted from stored mastery rows and confirmed hypotheses; the teacher's question is matched to an intent, not answered by a model |
| A reworded, warmer sentence (optional LLM) | **Number-lock**: accepted only if it contains exactly the same numbers as the original |

---

## 1. The seven capabilities and where each one lives

| Capability | What it does | Code |
|---|---|---|
| A. Socratic voice tutor | Voice in and out (browser STT/TTS, en-IN / hi-IN), interrupt Guru by speaking (barge-in), hands-free mode, repeat, simpler, hint, why, switch Hindi/English, ask for a cricket/market/kitchen example. Guided questions instead of answers | `guru/session.py`, `frontend/src/pages/Guru.jsx` |
| B. Misconception Intelligence Engine | 21 named misconceptions, each an executable buggy rule; Bayesian hypotheses; tells misconception, slip, misheard number and "don't know" apart; probes before diagnosing | `guru/misconceptions.py`, `guru/diagnosis.py` |
| C. Dynamic difficulty and personalised path | The existing prerequisite-aware BKT (`learner.py`) over a 10-concept maths graph; difficulty aimed at ~70 % predicted success; next concept chosen by readiness and need; no "mastered" while a misconception is still open | `guru/curriculum.py`, `learner.py` |
| D. Local contextual teaching | Same numbers, new story: cricket overs, sabzi market, farm, roti and milk. "Explain this using a cricket example" retells the current problem | `guru/contexts.py`, `problems.retell` |
| E. Evidence-grounded learning | Teacher uploads a chapter PDF (e.g. NCERT); Guru quotes it with the page; every reply is split into lanes: *From your textbook* (cited), *Illustrative example · not from the textbook*, *Guru asks* | `guru/grounding.py` |
| F. Teacher Intelligence Studio | Spoken questions about the class, struggling concepts, misconceptions with the students' own words as evidence, prerequisite gaps, support/on-track/extend groups, mastery heat map, differentiated practice, oral assessments, alerts when a misconception survives remediation | `guru/teacher.py`, `frontend/src/pages/Teacher.jsx` |
| G. Continuous learning memory | Hypotheses, transcripts and alerts persist; a confirmed misconception in a prerequisite triggers "Before we continue, let's quickly revisit…" in a later lesson; a resolved misconception starts from a higher prior if it seems to return | `guru/memory.py` |

## 2. Architecture

```mermaid
flowchart TB
    subgraph Student["Student interface · Guru.jsx"]
        MIC["Speech recognition<br/>en-IN / hi-IN<br/>confidence + alternatives"] --> TURN
        TTS["Speech synthesis<br/>barge-in"]
    end
    subgraph Teacher["Teacher interface · Teacher.jsx"]
        ASK["Spoken / typed question"]
        UP["Upload chapter PDF"]
    end
    TURN["POST /api/guru/turn"] --> LESSON
    subgraph Engine["Pramāṇa Learning Intelligence Engine · backend/pramana/guru"]
        LESSON["session.py<br/>Socratic state machine"]
        READ["spoken.py<br/>numbers, fractions, steps<br/>EN · HI · Hinglish"]
        DIAG["diagnosis.py<br/>classify → hypotheses → next move"]
        LIB["misconceptions.py<br/>21 executable buggy rules"]
        PROB["problems.py<br/>exact keys, discriminating follow-ups"]
        CTX["contexts.py<br/>cricket · market · farm · kitchen"]
        GRD["grounding.py<br/>quote-lock on teacher's chapter"]
        MEM["memory.py<br/>profile · transcripts · alerts"]
        BKT["learner.py (shared)<br/>prerequisite-aware BKT + forgetting"]
        TS["teacher.py<br/>class analytics, intent answers"]
    end
    LESSON --> READ --> DIAG
    DIAG --> LIB
    LESSON --> PROB --> LIB
    PROB --> CTX
    LESSON --> GRD
    LESSON --> BKT
    DIAG --> MEM
    ASK --> TS
    TS --> MEM
    TS --> BKT
    UP --> GRD
    LESSON --> TTS
    DB[("SQLite: mastery, events, guru_hypotheses, guru_turns, guru_alerts, units")]
    MEM --> DB
    BKT --> DB
    GRD --> DB
```

## 3. One turn, step by step

1. **Recognise.** The browser hands over the transcript, its confidence and up to two alternatives.
   Typed input has neither, and is never second-guessed as a mishearing.
2. **Read.** `spoken.read` finds the numbers ("teen bata chaar" → 3/4, "dedh sau" → 150), the stated
   steps ("25 divided by 200" → 25 ÷ 200), hedges ("I think", "shayad") and the final answer, using cue
   words on either side ("it's 25", "50 hoga").
3. **Classify** (`diagnosis.classify`), in this order:
   * request? (repeat, simpler, hint, why, example, language, new topic, stop)
   * unclear audio (confidence < 0.45) → ask to repeat
   * possible mishearing (key is in the alternatives, or the answer is a teen/ty confusion of the key,
     and no stated step corroborates it) → "Did you say fifteen or fifty?"
   * correct → but if a stated step follows a buggy rule, flag *shaky reasoning*
   * equals the output of one or more buggy rules → misconception evidence
   * slip signature (sign, power of ten, factor of 2, off by one, within 15 %) → slip
   * a stated step equals a step of a buggy rule → misconception evidence
   * otherwise unexplained → "walk me through how you got it"
4. **Update hypotheses.** Two-hypothesis Bayes per rule, prior 0.12:

   | Observation | P(obs \| holds) | P(obs \| does not hold) |
   |---|---|---|
   | answer = rule's output | 0.75 | 0.04 |
   | stated step = rule's step | 0.60 | 0.03 |
   | correct on an item where the rule differs | 0.12 | 0.80 |
   | wrong some other way | 0.13 | 0.16 |

   Hedged answers count with weight 0.7. Status: *suspected* ≥ 0.30; *confirmed* ≥ 0.85 **and** ≥ 2
   different items; *ruled out* < 0.08; a confirmed rule becomes *resolved* below 0.20.
5. **Update mastery** with the shared BKT: correct 1.0, misconception 1.0, unexplained 0.8, slip 0.35,
   don't know 0.5, cognitive-conflict answers 0.3; misheard numbers are not counted at all.
6. **Choose the move** (`diagnosis.next_move`) and say it:

   | Move | What Guru does |
   |---|---|
   | advance | Praise; after a bare first correct answer ask "How did you get that?"; next item at the right difficulty; next concept at mastery ≥ 0.85, two in a row, no open misconception |
   | probe | Reflect the step back without judging ("You divided 25 by 200."), ask a cognitive-conflict question ("If I gave you 200 rupees and asked for 25%…"), then a **discriminating item**: one where the suspected rule, every other rule and the truth all give different answers, and none is a recogniser confusion of another |
   | remediate | Conflict question, then the explanation on the student's own numbers, then a simpler re-check that still discriminates; second failure → a different context and an alert to the teacher |
   | recheck_arithmetic | "Your method looks right; check this step", same item once more, then the worked solution |
   | confirm_number | "Did you say 15 or 50?" |
   | scaffold | A hint that does not reveal the answer, then the worked solution and an easier item |

The brief's example runs exactly like this (it is a unit test, `test_the_briefs_percentage_example`):

> **Guru:** What is 25% of 200?
> **Student:** I think it's 25 because 25 divided by 200 is something like…
> **Guru:** Interesting! You divided 25 by 200. Tell me, if I gave you 200 rupees and asked for 25% of it, that is the same as cutting the 200 rupees into 4 equal parts and taking one. How much is one part?
> **Student:** I would divide 200 into four equal parts. 50 rupees.
> **Guru:** Correct! So 25% of 200 is 50. Per cent means 'out of every hundred', so we multiply by 25 and divide by 100, not divide 25 by 200. Let's try another example. *(a follow-up item that separates "reversed division" from every other rule)*

## 4. The misconception library

| Concept | Misconceptions (buggy rule) |
|---|---|
| Fraction addition | add-across (a+c)/(b+d) · add-keep-den (a+c)/b · add-den-multiply-only (a+c)/(b·d) |
| Fraction multiplication | mul-cross (a·d)/(b·c) · mul-keep-den (a·c)/b |
| Fraction division | div-no-flip (a·c)/(b·d) · div-flip-first (b/a)·(c/d) |
| Percentage of a quantity | pct-reverse-division p/N · pct-is-amount p · pct-forget-100 p·N · pct-divide-by-p N/p |
| Profit and loss | profit-on-sp (on selling price) · profit-amount (rupees, not %) |
| Linear equations | eq-no-sign-change (c+b)/a · eq-subtract-coefficient (c−b)−a · eq-divide-wrong-way a/(c−b) · eq-stop-early c−b |
| Word problems | word-no-sign-change · word-ignore-extra c/a |
| Equivalent fractions, meaning | equiv-add · frac-part-to-rest a/(b−a) |

Each entry also carries a category (incorrect rule, conceptual misunderstanding, operation confusion,
application error), an English and Hinglish explanation filled with the problem's own numbers, a
cognitive-conflict question, and a classroom activity for the teacher. Adding a misconception is one
entry in `LIBRARY`; the tests check automatically that a discriminating follow-up exists for it.

## 5. Evaluation

`python eval/guru_benchmark.py` (offline, deterministic, about a minute) writes
`eval/results/guru_benchmark.json` and `guru_benchmark.png`.

**Reading spoken answers:** 34 utterances in English, Hinglish, Devanagari and code-mixed speech,
including hedged answers and reasoning before or after the answer: 34/34.

**Diagnosis through full lessons:** 206 simulated students take real lessons through `session.turn`:
6 per misconception (126), 40 with no misconception, and 40 with no misconception but heavy noise
(25 % slips, 35 % chance a teen/ty number is misheard). The baseline labels a misconception the first
time an answer matches a rule, as a one-shot grader would.

| | Guru (probe, then confirm) | Naive (label on first match) |
|---|---|---|
| Precision | **1.00** | 0.88 |
| Recall | 0.93 | 0.96 |
| Students without a misconception wrongly labelled | **0 %** | 7.5 % |
| Same, with noisy speech and slips | **0 %** | 20 % |
| Diagnoses made without a follow-up | **0** | all |
| Median Guru turns to confirm | 3 | – |

Guru gives up a little recall (it stops probing after two follow-ups and teaches instead) to never
label a student wrongly, which is the failure the brief warns "would undermine the entire product".

Caveats, stated plainly: these are simulated students whose errors follow the library's rules exactly,
so this measures the engine's logic, not real children. Real-learner testing, with consent, is the next
step (§7). The recall per misconception and every student's transcript are in the JSON.

`tests/test_guru.py` adds 49 unit tests: parsing, that every key differs from every buggy answer, that
every misconception has a discriminating follow-up, slip signatures, the speech rule, the brief's
example, intents, number-lock, memory revisits and the teacher analytics.

## 6. What was borrowed from the reference project (yy5652-hash/pramana)

| Idea | How it is used here |
|---|---|
| Slip signatures for wrong numbers (sign, power of ten, factor of 2) | `diagnosis.slip_signature`, extended with off-by-one and near-miss, so slips are not mistaken for misconceptions |
| Keys reproduced by arithmetic, never trusted from a model | Every Guru key is computed with `fractions.Fraction`; distractors are executable rules |
| Grounding enforced by code, not by prompt | Textbook lane only if the quote is found again; LLM rewording only if numbers are unchanged (number-lock) |
| Works without an API key | The whole Guru path, including the benchmark and demo class, runs with no key and no network |
| Report results from result files, with honest caveats | Benchmark JSON + figure, synthetic-data labels in the figure and the studio |

## 7. Roadmap

| Phase | Deliverable | Status |
|---|---|---|
| 1 | Reuse Pramāṇa RAG and quote-lock for teacher chapters | done (lexical search; hybrid index used when embeddings are available) |
| 2 | Voice tutor: browser STT/TTS, Hindi/English/Hinglish, barge-in, hands-free | done (browser speech); streaming server STT/TTS (e.g. Whisper / IndicTTS) next |
| 3 | Diagnostic questioning and misconception engine | done, 21 rules |
| 4 | Learner model and BKT, memory across lessons | done |
| 5 | Teacher dashboard and class analytics | done |
| 6 | Evaluation on synthetic cases | done; **real learner testing with consent** next |
| 7 | More topics (ratio, area/perimeter, integers), Devanagari replies, regional languages, LLM-written free-text reasoning analysis behind the same verification gates | planned |

## 8. Hackathon category

**Inclusive education.** Guru is designed for students conventional systems underserve: learners who
think in Hindi or Hinglish, students who find reading heavy (everything can be done by voice), low-literacy
households, and children without access to an individual tutor. The teacher stays in control of the
material and sees every diagnosis with the student's own words as evidence. If the category is read
narrowly as disability access, the relevant parts are voice-only use, read-aloud of every reply, and
"simpler" and "repeat" on request; screen-reader and captioning support would need to be added and
tested explicitly rather than assumed.
