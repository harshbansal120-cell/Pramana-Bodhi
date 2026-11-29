# Parent Learning & Engagement Portal

Three purposes: **understand** how the child is doing, **participate** with the teacher, and **support** learning at home.
Every view is read from the same records as the student and teacher portals: mastery, the attempt log and evidence ledger,
misconception hypotheses, attendance, homework, exams, teacher notes, messages and milestones. There is no parent-side copy.

| Sidebar | What it answers | Voice examples |
|---|---|---|
| Overview (first screen) | How is my child doing right now? Includes the weekly briefing. | "Mera bachcha kaisa chal raha hai?", "Is hafte ki report sunao" |
| Ask Pramāṇa | Any question, by voice or text | — |
| Learning journey | Chapter-wise understanding, revision due, mistakes, progress compared with the child's own past | "Woh kya seekh raha hai?", "Maths mein mushkil kyun ho rahi hai?" |
| Attendance & homework | Attendance and trend, absences, late days, missed lessons; homework due today, pending, overdue, feedback; test comparison | "Kya woh roz school jaata hai?", "Jab woh absent tha tab kya hua?", "Pichhle do test ki tulna karo" |
| Home learning | No-device activities for the current difficulties, a plain explanation of each topic, weekly goals, tips for repeated mistakes | "Ghar par main kya karaun?" |
| Teacher communication | Messages, concerns, absence notes, meeting requests, announcements, history | "Teacher se milna hai", "Teacher ko bataiye ki…" |
| Achievements | Milestones, concepts mastered, improvements, homework consistency, teacher praise | "Usne kya achha kiya?" |
| Child report | The existing detailed report | "Report dikhao" |
| Profile & settings | Language, phone number for the phone line, linking another child, the parent phone line | — |

**Child linking comes first.** Until a child is linked, only the linking step is shown.
- With the child's 4-digit school code (the same code used in Basic Phone Mode), the link happens at once.
- With a name alone, the request waits for the teacher, who approves it on the Classroom screen or says "approve Meena".

**Wording rules.**
- Plain words, no jargon.
- Evidence ("seen in 3 answers"), possibilities ("might be; not confirmed") and unknowns ("too few answers") are kept apart.
- The child is never labelled (lazy, weak, a type of learner), and is never compared with other children.

**Messages wait for a yes.** A spoken message to the teacher is read back and sent only after the parent says yes. Pressing Send on the screen counts as that yes.

**Weekly Parent Briefing** covers:
- what the child learned and what improved;
- what is still difficult;
- homework pending;
- one home activity;
- whether talking to the teacher is recommended.

Briefings are stored each week and translated into the parent's language when a translation model is configured.

**Basic Phone Mode for parents** (`/api/ivr/parent/twilio`; simulator at `/api/ivr/parent/sim`):
1. The parent picks a language.
2. They are recognised by their saved phone number, or they type the child's code.
3. They choose from the menu: 1 report, 2 homework, 3 attendance, 4 home activity, 5 leave a message (read back, sent after pressing 1).

**Planned for later:** SMS and WhatsApp notifications, only with consent.

Code:
- `backend/pramana/core/family.py`: the data views.
- `core/family_voice.py`: the voice commands.
- `core/family_routes.py`: the `/api/family/...` routes.
- `school/ivr_parent.py`: the parent phone line.
- `frontend/src/pages/ParentPortal.jsx`: the pages.

## Talking style (students)

`backend/pramana/guru/style.py` learns how each student talks:
- "tum" or "aap" forms;
- their friendly words (yaar, bro, achha…);
- how energetic they are, whether they joke, and how long their sentences are.

Guru then answers in that register, like a friend rather than a strict teacher.
- Its praise and gentle corrections follow the student's style.
- It uses the student's own friendly words now and then.
- It never goes below "tum" and never copies rude words.
- It never changes numbers or maths.

The AI planner gets the same style description. Students can steer it by voice ("dost ki tarah baat karo", "formal raho", "jaise pehle baat karo") or with the buttons on the Journey page.
