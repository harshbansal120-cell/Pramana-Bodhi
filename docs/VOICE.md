# Voice-first Pramāṇa: teacher voices, family messages, speaking coach, voice-only use

Voice is the primary interface for all three roles (student, teacher, parent). The dashboards are secondary.
There are no trigger phrases. Every utterance is turned into a structured action by the agent model (`agent/brain.py`),
or by multilingual rules when no LLM key is set. Speech in is Gnani Prisma v3.0 and speech out is Timbre v3.0,
with the browser's own speech as the fallback.

## 1. Teacher voice personas (`voice/persona.py`)

| What | How |
|---|---|
| Record by voice | Say "meri awaaz record karo". Guru reads 4 lines aloud, and the teacher repeats each one (`/api/agent/take`). Each take is checked for noise, clipping, volume and length. Gnani then transcribes it, so "ruko" said mid-recording is treated as a command, not saved as a take. |
| Consent | Line 1 is a consent statement in the teacher's own voice. Its text and time are stored. Students always see the label "X's voice (AI)". "meri awaaz hata do" asks for a spoken yes, then deletes the recording, the embedding and the phrases. |
| Cloning | Gnani `POST /api/v1/tts/voice-clone/embeddings` takes 8–30 s of the takes and returns an embedding. Each synthesis then sends that `speaker_embedding`, which uses model `vachana-vc-v1`. Without a key the persona uses a stand-in Timbre voice. |
| Per subject | One active persona per subject: maths, science, english and so on. "Meri awaaz science ke liye lagao" switches it. |
| Phrases | "Yeh phrase jodo, taareef ke liye: Shabaash mere sher". Each phrase is tagged with a moment: greeting, praise, encourage, hint, goodbye or any. Code, not a model, adds the phrase around a reply at that moment (`flavour`). Phrases may not contain digits, so the number-lock and the no-answer-leak checks still hold. |

## 2. Parent ↔ teacher messages (`agent/messages.py`)

- **The parent speaks.** For example: "Teacher ko bata dijiye ki kal bimaar tha…". The app reads the message back and asks "Bhej doon?". Nothing is sent without a spoken yes. "aur yeh bhi…" adds to the same message.
- **What is stored.** The parent's own words, verbatim. A category (complaint, feedback, concern, question, praise or information) and an urgency are also stored; urgent is used only for health, safety or bullying.
- **The teacher hears it.** The greeting announces new messages, and "message sunao" reads them aloud, urgent first. The teacher replies with "Aarav ke papa ko bolo ki…", which also asks for a yes before sending.
- **The parent hears the reply.** The greeting announces it, or the parent asks "jawab aaya kya?".
- **Privacy.** A parent only ever sees their own thread, and only for their own children.

## 3. Speaking coach (`speech/`)

Prisma returns no word timestamps, confidences or pronunciation scores. So the scores are measured here.

| Dimension | How it is measured |
|---|---|
| Pronunciation | Share of the target line's words that were heard as those words. The comparison is phonetic, so Devanagari and Roman spellings match. |
| Articulation (clarity) | Agreement between Prisma's two passes, speech level over noise, and pace. |
| Fluency | Words per minute, long pauses, fillers ("umm", "matlab") and repeated words. |
| Expressiveness | Pitch movement in semitones (autocorrelation F0) plus loudness variation. |
| Coherence | Only for explain-in-your-own-words tasks. Scored by an LLM rubric, or by counted signals without one. |

- **Tasks.** Reading aloud, tongue twisters, reading with feeling, and explaining in your own words.
- **Coaching.** Each attempt gets one strength and one thing to work on. Missed words are modelled back ("Suno: denominator. Ab aap boliye.") and become the next task.
- **Lesson speech.** Longer things a student says in lessons are also scored quietly, for trends.
- **Who sees it.** Teachers ("kaun saaf nahi bolta?") and parents ("bolne mein kaisa hai?") hear it by voice.

## 4. For teachers and parents who prefer not to type or tap

- **Sign in by voice.** On the welcome screen, say "Main Sunita, teacher hoon" or "Main Asha ki mummy hoon" (`agent/onboard.py`). It asks only for what is missing and waits for "haan". The conversation then starts hands-free.
- **Speed.** "Thoda dheere boliye" slows the voice for that user and is remembered.
- **Confirmations.** Anything outward-facing or destructive asks for a spoken yes.
- **The screen.** One large microphone. While recording, the line to read is shown in large type. Every screen action also works by voice.
