# Demo video transcript (about 7 minutes)

Narration is written to be read aloud at a normal pace, roughly 140 words a minute. **SCREEN**
lines say what to show; **SAY** lines are the voiceover. Items in `[brackets]` must be filled in
from your own run before recording.

## Before you record

The concept map, question bank and RAGAS results do not exist yet in this repository, and several
scenes depend on them. Run these first, from `backend` with the virtual environment active, and
check each finishes without errors:

1. `python -m pramana.cli enrich` (figures and concept map; the Dashboard and Practice scenes need it)
2. `python -m pramana.cli bank --per-concept 2` (so quizzes start instantly on camera)
3. From the project root: `python eval/run_ragas.py` and `python eval/simulate.py`
4. `python -m pramana.cli serve`, then delete any test students so the onboarding scene starts clean

Then try every question in this script once. A model's answer will differ from the wording
below, so adjust the narration to what is actually on screen. Never narrate a result the screen
does not show.

Recording setup: browser at about 1440 px wide, zoom 110%, notifications off.

---

## Scene 1: The problem (0:00 to 0:30)

**SCREEN:** Title card: "Pramāṇa: a study companion that proves every claim". Then a quick
montage: a YouTube lecture, a slide PDF, a textbook PDF.

**SAY:**
> Students study from lecture videos, slide decks and textbooks scattered across different places.
> AI chatbots can help, but their answers aren't tied to the course, and you can't check them.
> Pramāṇa, Sanskrit for "a means of valid knowledge", is built on one rule: nothing reaches the
> student unless a mechanical check has passed.

## Scene 2: One knowledge base from three kinds of source (0:30 to 1:20)

**SCREEN:** Library page. Point at the stat tiles.

**SAY:**
> This is the Library. We loaded MIT's 6.041 probability course, eight lectures with their videos
> and slides, plus a free textbook. Pramāṇa fetched all of it automatically and split it into
> about a thousand citable units. Every unit remembers exactly where it came from: a page number,
> a slide number, or a video timestamp.

**SCREEN:** Expand "Lecture 2 slides". Click Slide 7. The viewer opens on the right.

**SAY:**
> These slides were published four to a page. Pramāṇa detected that layout and split them into
> individual slides on its own, with no manual preprocessing.

**SCREEN:** Scroll the viewer to "Same moment in other sources" and click the video link. The
lecture plays at 40:31.

**SAY:**
> And because slides are shown in order during a lecture, Pramāṇa aligns each slide to the moment
> the professor discusses it. One click takes you from the slide to that exact point in the video.

## Scene 3: Adding new material (1:20 to 1:45)

**SCREEN:** In "Add material", choose Lecture video, paste a YouTube URL, click Ingest. Let the
log scroll for a few seconds.

**SAY:**
> Adding material is the same for anything new: a PDF or a YouTube link. You can watch the
> pipeline work: transcripts with timestamps, diagrams read by a vision model, slide-to-video
> alignment, and tagging to the concept map.

## Scene 4: A new student (1:45 to 2:00)

**SCREEN:** Click New student. Fill in a name, "Seen it before, rusty", English, and an exam date
two weeks out. Click Start.

**SAY:**
> A new student has no history, so Pramāṇa starts with three intake questions. Their self-rated
> level sets a starting estimate, which a short diagnostic will replace with measured mastery.

## Scene 5: Grounded answers (2:00 to 3:00)

**SCREEN:** Tutor page. Type: "What is the total probability theorem?"

**SAY:**
> Let's ask the tutor something. Notice the answer comes in segments, and each statement backed by
> the course carries citations.

**SCREEN:** Click the first citation. The slide opens with the quote highlighted.

**SAY:**
> Every citation includes a quote, and before the answer is shown, code checks that the quote
> really exists in that slide. If the model invents a quote, it's discarded, and the statement is
> marked unverified. A citation here can't be fabricated.

**SCREEN:** Click a second citation that opens a textbook page or a video timestamp.

**SAY:**
> The same answer can cite the textbook page or the lecture moment, so you can check it in
> whichever form you learn best.

**SCREEN:** Ask: "What does the tree diagram for three tosses of a biased coin show?" Open the
figure citation and point at the warning under the image.

**SAY:**
> Diagrams count too. A vision model read every figure in the slides, so the tutor can answer
> about them. Since that description is the AI's reading rather than the author's words,
> Pramāṇa labels it and shows the original image right above it.

## Scene 6: Declining what the course doesn't cover (3:00 to 3:40)

**SCREEN:** Ask: "How does a transformer neural network work?" The decline card appears.

**SAY:**
> Now something completely off-topic. Pramāṇa declines before even calling a model, and shows how
> close the nearest course material came.

**SCREEN:** Click "Answer from general knowledge anyway". The answer appears in the amber
"Outside your material" box.

**SAY:**
> If you still want an answer, you can ask for one, but it's clearly marked as outside your
> material. Course-backed and general knowledge never blend together.

**SCREEN:** Ask: "State Chebyshev's inequality."

**SAY:**
> This one is harder: it sounds like a probability question, but this course material never
> covers it. Pramāṇa says so instead of answering as if the course did.

*(If it answers instead of declining, cut this question and keep only the off-topic one.)*

## Scene 7: Learning from conversation (3:40 to 3:55)

**SCREEN:** Scroll to a "Check yourself" question under an answer. Type a reply and send. Point at
the mastery chip.

**SAY:**
> The tutor ends with a quick check question. When I answer it, the learner model updates, so
> conversations count as evidence of understanding, not just quizzes.

## Scene 8: Adaptive diagnostic (3:55 to 4:30)

**SCREEN:** Practice page. Choose Diagnostic and start. Answer three or four questions.

**SAY:**
> For a new student, the diagnostic is adaptive: each answer changes which question comes next.
> Pramāṇa picks the question that tells it the most about the whole concept map. A correct answer
> on an advanced concept also raises its estimates for the prerequisites underneath it, which is
> why a handful of questions can say something about dozens of concepts.

## Scene 9: A verified quiz (4:30 to 5:20)

**SCREEN:** Start a Quiz scoped to one topic, such as Conditioning, with all three question
types. Point at the topic, concept and difficulty tags.

**SAY:**
> Now a quiz on a topic I choose. There are multiple-choice, numerical and short-answer
> questions, each tagged with its topic, concept and difficulty.

**SCREEN:** Deliberately pick a wrong option. The feedback panel appears.

**SAY:**
> I'll pick a wrong answer on purpose. The feedback names the misconception behind my choice,
> because every wrong option was written to match a specific mistaken belief. It cites the exact
> source to review.

**SCREEN:** Point at the "Verified before serving" line.

**SAY:**
> And this line shows the checks this question passed before I ever saw it. A second model solved
> it without seeing the answer key, and for numerical questions, code recomputed the answer, once
> exactly and once by simulation. Questions that fail are thrown away, and no student ever sees
> the same question twice.

## Scene 10: The report (5:20 to 5:50)

**SCREEN:** Finish the quiz. Show the report: mastery before and after, misconceptions, root
causes, then click a "Study" button.

**SAY:**
> The report shows mastery before and after for each concept and the likely misconceptions. It
> also shows root causes: if I'm struggling with one concept because a prerequisite is weak,
> Pramāṇa points me to the prerequisite, and opens the best place in the course to study it.

## Scene 11: Dashboard and revision tools (5:50 to 6:25)

**SCREEN:** Dashboard. Show the course flow map; click a node to open its panel.

**SAY:**
> The dashboard maps the whole course: prerequisites flow left to right, and colour shows mastery.
> Click any concept to see where it's taught.

**SCREEN:** Scroll to the study schedule, then generate flashcards and flip one. Press Listen.

**SAY:**
> From the same learner model, Pramāṇa builds a study plan up to the exam date, prioritising
> concepts I'm likely to forget, and creates flashcards for my weak areas. Every card cites its
> source, and can be read aloud.

**SCREEN:** Edit the student and switch the language to Hinglish. Ask one question in Hinglish.

**SAY:**
> It also explains in Hindi or Hinglish, while quotes stay in the original English, so citations
> still match the source exactly.

## Scene 12: How we measured it (6:25 to 7:00)

**SCREEN:** Evaluation page. Scroll through the retrieval table, the refusal table, the RAGAS
section and the simulation charts.

**SAY:**
> Finally, we measured the system. On 58 hand-written questions with known source locations, the
> right source was in the top eight results every time. On held-out questions, the refusal gate
> passed every answerable question and declined every off-topic one. RAGAS, run with a separate
> judge model, scored `[faithfulness X, answer relevancy Y]`. And in a simulation with 30
> students over 8 sessions, adaptive question selection raised mastery by 0.118, against 0.010
> for random questions.
>
> We also report what didn't work: modelling forgetting didn't make our estimates more accurate,
> and detecting misconceptions from answer choices alone wasn't reliable yet.
>
> That's Pramāṇa: a study companion that proves every claim.

**SCREEN:** End card with the project name and repository link.

---

## Notes

- **Length:** about 7 minutes of narration. To get nearer 5, cut Scenes 3, 7 and the Hinglish part
  of Scene 11.
- **Simulation numbers** in Scene 12 come from the hand-written stand-in concept map. If you
  re-run `eval/simulate.py` after `enrich`, use the new numbers.
- **If RAGAS has not run**, replace the RAGAS sentence with: "Generation quality is evaluated with
  RAGAS; the script is included in the repository."
