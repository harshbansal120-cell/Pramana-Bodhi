# Demo Mode: scenarios

## The fictional school

**School:** Gyan Jyoti Government School (fictional). **Class:** 8 Maths B.

| Person | Role | Story |
|---|---|---|
| Asha Verma | Student (Hinglish) | Learns percentages; at first treats the percentage as the amount ("p% of N = p") and fixes it in the lesson |
| Sunita Sharma | Teacher | Her maths teacher |
| Meena Verma | Parent | Asha's mother |
| Kabir, Diya, Rohan, Meera, Arjun, Fatima, Ishaan | Classmates | Diya and Meera add fractions "across"; Rohan missed 2 of the last 7 school days; Fatima and Ishaan have not started yet |

## The conversations (real engine replies)

Only the visitor's words are scripted. Every reply is what the real agent said with no AI model, captured by `scripts/build_demo_data.py`. The exact text is in `frontend/src/demo/data.json` under `conversations`. The numbers in the lesson are the engine's own.

**Student** (Learn page):
1. "Guruji, mujhe percentage samjhao." Guru starts the topic: the meaning ("per hundred"), a worked example, and a question.
2. "Cricket wala example do." The same idea told with cricket, and a cricket question.
3. Asha answers with the percentage itself. Guru suspects the "treats the percentage as the amount" misconception (P ≈ 0.72, *suspected*, not labelled). It asks a cognitive-conflict question: "200 rupees in 2 equal parts: one part?"
4. Asha works it out. "Sahi hai!" Guru explains why ("multiply by the percent, divide by 100") and asks a new question.
5. Another correct answer. Guru tells her the mistake is fixed.
6. A transfer question in a new setting (a shop discount); correct.
7. Teach-back: "explain it in your own words". Asha explains. Guru names what she left out and says she has learned the topic.

**Teacher** (Assistant page):
1. "Kamzor bachche kaun hain?" The reply names Rohan Yadav, the evidence (attendance 71% over 7 days) and a suggestion, says these are estimates to review, and opens My classes.
2. "Percentage ka homework banao." Pramāṇa drafts 10 questions and asks "Abhi class ko bhej doon?"
3. "Haan." "…ko bhej diya." In the demo, the homework appears in the class list only in this tab.

**Parent** (Ask Pramāṇa page):
1. "Is hafte Asha ne kya seekha?" What she worked on, what is going well, where she needs help, and a home activity.
2. "Teacher ko bata dijiye ki Asha shukravaar ko school nahi aa payegi." The message is read back with "Bhej doon?"
3. "Haan." "Bhej diya." The message appears on the Messages page and in the teacher's messages, in this tab only.

**Enrolment:** Enrolling students *by voice* needs the AI model, so the demo does not fake it. The teacher tour shows enrolment on the real Classroom screen instead: two names are typed into "Students to add", then Enrol is pressed.

## The tour (18 steps, about 6–9 minutes with sound)

| # | Section | Screen | What happens |
|---|---|---|---|
| 1 | Intro | Student Home | Narration: what the demo is |
| 2 | Student | Home, Ask card | Narration: meet Asha |
| 3 | Student | Learn | Voice turns 1–2 |
| 4 | Student | Learn | Voice turn 3; "How Guru read your answer" is highlighted |
| 5 | Student | Learn | Voice turns 4–5 |
| 6 | Student | Learn | Voice turns 6–7 (transfer, teach-back) |
| 7 | Student | My progress | The same evidence on her progress page |
| 8 | Teacher | Teacher Home | Narration: meet Sunita |
| 9 | Teacher | Assistant, then My classes | Voice turn 1 |
| 10 | Teacher | My classes | Students tab: Nikhil Rao and Pooja Nair are enrolled (a demo change) |
| 11 | Teacher | Assistant | Voice turns 2–3 (homework, then "haan") |
| 12 | Teacher | Insights | The class mastery map and misconceptions |
| 13 | Parent | Overview | Narration: meet Meena |
| 14 | Parent | Ask Pramāṇa | Voice turn 1 |
| 15 | Parent | Home learning | Activities with things at home |
| 16 | Parent | Ask Pramāṇa | Voice turns 2–3 (message, then "haan") |
| 17 | Parent | Messages | The sent message in the conversation |
| 18 | Finale | — | Narration and completion summary: Restart tour, Explore on my own, Exit demo |

**Short tours:** choosing Student, Teacher or Parent on the Welcome screen runs only that section, plus the finale.

**Exploring freely:**
- After "Explore on my own" (or Exit tour), the visitor can use every screen on the demo data.
- **Resume tour** in the banner returns to the step they left.
- The microphone plays the next scripted line, and typing a scripted line works too.
- Other writes say "Not available in the demo".

## Changing the story

1. Edit `ROSTER` / `seed()` or `conversations()` in `scripts/build_demo_data.py`.
2. Run `python scripts/build_demo_data.py`, then `python scripts/build_demo_audio.py`.
3. Update the step text in `frontend/src/demo/tours.js` if what happens changed.
4. Run `npm test`: it checks that the tour's claims match the captured replies, for example that the teacher's reply names Rohan and that turn 3 is a misconception.
5. Then run `python scripts/demo_smoke.py`.
