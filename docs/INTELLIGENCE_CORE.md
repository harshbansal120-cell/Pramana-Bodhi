# Pramana Intelligence Core

One shared understanding of every student, read by the student, teacher and parent apps and by the voice brain.
Every answer from every source (lesson, homework, Classroom Mode, group practice, offline sync, phone call, written
working, transfer test, memory check, debate, mixed revision) is recorded once in `guru_attempts`. From there it flows
through `core/events.py`, which updates milestones and logs class sessions. All views below read those same tables.

| # | System | Where | Notes |
|---|---|---|---|
| 1 | Student intelligence | `core/state.py`, `learner.py`, `guru/twin.py`, `guru/radar.py` | Concept mastery with forgetting and a prerequisite graph. Gaps: never understood, forgetting, missing prerequisites for what comes next, repeated mistakes, rapid improvement |
| 2 | Adaptive teaching | `guru/teach.py`, `guru/interventions.py`, `guru/session.py` (`explain`) | Visual, analogy, step-by-step and Socratic styles. Each "I don't get it" tries a different approach (analogy, then picture, then worked example and guided practice, then an experiment). The next unseen question measures what actually helped |
| 2C | Teach-back | `core/teachback.py` | Asked after mastery, or on request. Checked against each concept's key ideas and misconception phrases |
| 3 | Misconception and reasoning | `guru/misconceptions.py`, `guru/diagnosis.py` | Executable wrong-answer rules, discriminating follow-up questions, slip vs conceptual error, the student's stated steps, hedges |
| 4 | Assessment | oral, transfer, retrieval, working, debate, experiments; stated confidence in `session._stated_confidence` | Every third lesson question asks how sure the student is. Confidence is evidence, never mastery |
| 5 | Revision and memory | `core/revision.py`, `guru/radar.py` | Staged spaced plan scaled by memory stability. Interleaved (mixed) practice |
| 6 | Learning materials | `core/materials.py` | Notes, concept map, flashcards, three-level worksheets, real-life examples, summary, oral quiz, revision sheet. "Explain at my level" |
| 7 | Classroom intelligence | `core/copilot.py`, `school/live_class.py`, `guru/teacher.py` | Recommendations, participation, teaching effectiveness (not for ranking teachers), differentiated worksheets |
| 8 | Motivation | `core/motivation.py` | Journey, genuine-progress milestones, disengagement signals (activity only). No leaderboards |
| 9 | Multimodal | voice, photo, drawing, read-aloud, explainer pictures, experiments | "Show me instead of telling me": the third explanation request opens an interactive experiment |
| 10 | Early intervention and recovery | `core/recovery.py`, `school/insight.py` | Remedial paths back to earlier-class foundations, recovery checks, weekly progress, teacher alerts |
| 11 | Lesson planning | `core/lesson_plan.py` | Built from the class's mastery and resources. `adapt()` advises during Classroom Mode |
| 12 | Evidence ledger | `core/ledger.py` | Demonstrated, difficulty, suspected (unverified), not assessed; every entry dated and observed |
| 13 | Question quality | `core/questions.py` | Six-level Bloom ladder with full metadata, grading, and difficulty calibration from real answers |
| 14 | Learning path compiler | `core/paths.py` | Concept becomes objectives, explanations, activities, questions, assessments and remediation; personal paths; teacher-approved paths from uploaded material |
| 15 | Peer learning | `core/peer.py`, `school/groups.py` | Pairing and Teach Your Friend (assessed for the teacher); group turns on shared tablets |
| 16 | Continuity and catch-up | `core/recovery.catch_up` | Lessons and homework missed during absence, what they matter for, and the plan back |
| 17 | Content QA | `core/qa.py` | Maths recomputed, keys checked, numbers grounded, readability, age-appropriateness, citations |
| 18 | Teacher workload | `core/copilot.py`, `school/*` | Homework, auto-marking, rubric review, voice attendance, weekly report, parent drafts, revision drafts. Sending and publishing always need confirmation |
| 19 | Parent bridge | `core/parent.py` | "Mera bachcha is hafte kya seekha?" with no-device home activities |
| 20 | Outcome analytics | `core/outcomes.py` | Mastery improvement, delayed retention, transfer, misconception resolution, independence, recovery, participation equity. Pilot cohorts |

API: `/api/core/*` (see `core/routes.py`). Screens: student **My journey**, teacher **Copilot**, and the parent report's
**This week**. Voice: every system is reachable by speech through the agent brain (`core/voice.py`).
