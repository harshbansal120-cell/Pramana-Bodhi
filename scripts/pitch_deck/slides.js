// Pramāṇa Bodhi pitch deck: the single source of slide content (rendered to HTML/PDF and to PPTX).
// Status tags: Built (implemented and tested), Partial (works with stated limits), Planned (not built),
// Synthetic (simulated-learner evaluation), Illustrative (an example scenario, not a real person or interview).
const R = require('./research_slides.js')
const META = { event: 'Scaler × Wispr Flow · India Runs on Voice · Education track', team: 'Team Pramāṇa' }

const SLIDES = [
  // 1 ─────────────────────────────────────────────────────────────── cover
  { type: 'cover', title: 'Pramāṇa Bodhi: a voice-first learning companion for India’s classrooms',
    lead: 'A child should not have to master software before they can learn from it. Students talk to a maths teacher that finds out _why_ they got it wrong; teachers ask about their class by voice; parents hear about their child’s week in their own language.',
    meta: ['Team Pramāṇa', 'Education track', 'Live: pramana-5rue.onrender.com', 'Runtime voice: Gnani Prisma + Timbre'] },

  // 2 ─────────────────────────────────────────────────────────────── problem (research)
  R.PROBLEM,

  // 3 ─────────────────────────────────────────────────────────────── human reality
  { type: 'cards', kicker: 'The people behind the numbers', title: 'Three people, one learning gap that nobody can see clearly',
    lead: 'Illustrative scenarios (composites, not real interviews). They are the same three people the product demo uses.',
    cols: 3,
    cards: [
      { label: 'Student · Class 8 · Hinglish', title: 'Asha answers “50”', tag: 'Illustrative',
        blocks: ['Asked for 50% of 200 runs, Asha says “50”. Her worksheet gets a red cross. Nobody sees the reason: she believes **“p% of N is p”**.',
          'She will not raise her hand to say she is confused in a class of 45. Typing an English question into an app is harder still.'] },
      { label: 'Teacher · Government school', title: 'Sunita has 45 students and one period', tag: 'Illustrative',
        blocks: ['She knows some students are “weak in percentages”, but not **who holds which wrong idea**, or whether it is a gap in fractions underneath.',
          'Dashboards that need many clicks are one more job, not help.'] },
      { label: 'Parent · Home', title: 'Meena wants to help but can’t read the report', tag: 'Illustrative',
        blocks: ['Marks and English jargon do not tell her what to do tonight. Messaging the teacher means typing.',
          'She would happily **talk** to someone in Hinglish about Asha’s week, and do an activity at home with coins or rotis.'] },
    ],
    foot: 'What all three lack is the same thing: a shared, trustworthy picture of what the child understands, in a form they can use by voice.' },

  // 4 ─────────────────────────────────────────────────────────────── solution
  { type: 'split', kicker: 'The solution', title: 'One connected system: the student learns, the teacher understands, the parent supports',
    ratio: '1.15fr 1fr',
    leftTitle: 'Three voice-first experiences on one evidence store',
    left: [
      { title: 'Students: Guru, a Socratic maths teacher', tag: 'Built', text: 'Talk in English, Hindi, Hinglish or another Indian language. Guru reads the reasoning, probes a suspected misconception before naming it, and adapts to how the child talks.' },
      { title: 'Teachers: a class assistant and Insights', tag: 'Built', text: '“Kamzor bachche kaun hain?” is answered from recorded answers: who, which misconception, their own words, what to do next. Plus attendance, homework, materials, messages.' },
      { title: 'Parents: a plain-language window and a voice line', tag: 'Built', text: 'The week in simple Hinglish, a home activity that needs no device, and messages to the teacher by voice, read back and sent only after “haan”.' },
    ],
    rightDark: true,
    rightTitle: 'Why it is more than a chatbot',
    right: [
      { bullets: [
        '**Diagnosis, not just grading.** 21 misconceptions are executable “buggy rules”; a match is only a hypothesis until a discriminating question confirms it.',
        '**Numbers you can trust.** Mastery, answer keys and class analytics are computed by code; language models only understand and phrase.',
        '**The same truth everywhere.** Student, teacher and parent screens read one learner model, so a child’s mastery is identical on all three.',
        '**Built for the real India.** Shared tablets, a projector, offline packs, a basic-phone line, and voice for those who cannot read the screen.'] },
      { callout: '_Pramāṇa_ (प्रमाण): a valid means of knowledge. _Bodhi_ (बोधि): the moment of understanding. The name is the design rule: decide only from evidence, aim for real understanding.' },
    ] },

  // 5 ─────────────────────────────────────────────────────────────── how it works (captured transcript)
  { type: 'flow', kicker: 'How it works · one real lesson', title: 'Asha’s percentage lesson: Guru finds the wrong idea, tests it, and fixes it',
    lead: 'Replies below are from the real engine (rules mode, no AI key), captured for the demo. Only Asha’s words were scripted; the numbers are the engine’s own.',
    steps: [
      { who: 'Asha', say: '“Guruji, mujhe percentage samjhao… cricket wala example do.”', what: 'Guru explains “per hundred”, then retells it with cricket and asks: _200 runs, captain made 50%. How many?_' },
      { who: 'Asha', say: '“50”', what: 'Matches the buggy rule “p% of N = p”. Guru marks it **suspected** (P ≈ 0.72), not wrong, and does not label her yet.' },
      { who: 'Guru', say: '“200 rupaye ko 2 barabar hisson mein baanto. Ek hissa?”', what: 'A cognitive-conflict question where her rule and the true rule give different answers.' },
      { who: 'Asha', say: '“100” … “24”', what: 'Right twice. Guru explains why (×p ÷100) and says, in plain words, that the mistake is fixed.' },
      { who: 'Guru', say: '“Shirt ₹500, 75% discount?”', what: 'Transfer to a new setting, then teach-back: “explain it to a friend”. Guru notes what her explanation missed.' },
      { who: 'Teacher & parent', say: 'Same evidence, two views', what: 'Sunita sees the misconception and Asha’s exact words; Meena hears “percentages are going well” and gets a home activity.' },
    ],
    blocks: [
      { title: 'What a typical chatbot does', text: 'Marks “50” wrong, explains the method again, moves on. The belief behind the answer is never found, so it returns in the next chapter.' },
      { title: 'What Pramāṇa Bodhi does', text: 'Treats the answer as evidence about a belief, tests that belief, updates mastery (Bayesian Knowledge Tracing) and remembers it for revision before dependent topics.' },
    ] },

  // 6 ─────────────────────────────────────────────────────────────── voice stack
  { type: 'table', kicker: 'Voice-first innovation', title: 'Voice is the interface, not a feature: a Gnani-first pipeline with automatic fallbacks',
    compact: true,
    columns: ['Layer', 'Primary (runtime)', 'Our engineering around it', 'If it fails'],
    rows: [
      ['Capture', 'Browser mic with noise suppression + echo cancellation', 'Voice-activity detector with an **adaptive noise floor**; echo gate so Guru’s own voice from the speaker is ignored; utterances cut at pauses', '—'],
      ['Speech → text', '**Gnani Prisma v3.0** (code-mix output)', 'Language hints from the conversation; maths key terms; previous Guru line as context; optional **dual pass** (code-mix + digits) for numbers', 'Gemini Live → browser recognition'],
      ['Understanding', 'LLM brain (Gemini; Anthropic or Gnani Evon optional)', 'Intent + tool routing, 15 s cap, **numbers checked against data**; multilingual **rules brain** works with no key', 'Another model → rules brain'],
      ['Text → speech', '**Gnani Timbre v3.0** (11 language settings; speed 0.8/1.0/1.2)', 'A verbaliser speaks maths naturally (3/4 → “teen bata chaar”); disk cache; teacher’s cloned voice', 'Gemini Live → browser voice'],
      ['Conversation', '—', '**Barge-in** (“ruko”), repeat/simpler/hint, “did you say 15 or 50?”, language follows the speaker, hands-free turn-taking', '—'],
      ['Streaming', 'Gnani WebSocket STT/TTS (off by default)', 'Same pipeline; verified manually by the team', 'REST'],
    ],
    blocks: [
      { title: 'Why an Indian voice stack', text: 'Gnani is built for Indian languages, accents and code-mixed speech (“percentage ka matlab kya hai?”), with Indian voices and voice cloning. Using its Hinglish code-mix output avoids forcing children into “pure” Hindi or English.' },
      { title: 'Honest limits', text: 'No claim of universal language or accent coverage. Odia has no Timbre setting (sent as auto-detect). Noise handling reduces, not removes, classroom noise. We have not published latency benchmarks; fallbacks change voice quality.' },
    ],
    sources: 'backend/pramana/voice/gnani.py, frontend/src/voice/recorder.js, useVoiceAgent.js, agent/brain.py; docs/AI_VOICE_ARCHITECTURE.md. Live provider verification: docs/KNOWN_ISSUES.md (30 Nov 2026).' },

  // 7 ─────────────────────────────────────────────────────────────── personalised voice
  { type: 'cards', kicker: 'Personalised voice', title: 'The class hears its own teacher, and Guru talks the way each child talks',
    cols: 3,
    cards: [
      { label: 'Teacher voice', title: 'A cloned teacher voice, consent first', tag: 'Built',
        blocks: [{ bullets: [
          '**Mechanism:** the teacher reads ~25 s of lines; Gnani makes a **voice-clone embedding** (`vachana-vc-v1`) used for Guru’s speech in that class.',
          'Until a clone exists: a stand-in Timbre voice at the teacher’s preferred speed (**voice selection**, not cloning).',
          '**Consent:** the first line read aloud is a consent statement, stored with its time. Students see it is an AI version of the teacher. “Meri awaaz hata do” deletes recording and embedding.'] }] },
      { label: 'Teacher phrases', title: '“Shabaash mere sher!” in her own words', tag: 'Built',
        blocks: [{ bullets: [
          'Teachers add phrases tagged by moment: greeting, praise, encourage, hint, goodbye.',
          '**Code, not a model**, places them **around** Guru’s reply, never inside it. Phrases may not contain digits, so the answer-leak and number checks stay intact.',
          'Not prosody transfer or style imitation: the words are the teacher’s, the voice is the clone or stand-in.'] }] },
      { label: 'Student style', title: 'Talks like a friend, never imitates badly', tag: 'Built',
        blocks: [{ bullets: [
          '**Observed per utterance** (moving average): tum/aap formality, friendly fillers (yaar, arre, achha), energy, sentence length, code-mix ratio, humour.',
          '**Used for:** pronoun forms, praise words, an occasional filler from a safe list, shorter sentences. Never below “tum”; never words outside the list.',
          '**Never changed:** teaching content, numbers, corrections. The child can say “formal raho” or “normal”. No model is trained or fine-tuned.'] }] },
    ],
    foot: 'Also built: speaking practice with pronunciation and expression feedback from acoustic features (speech/acoustics.py), and a read-aloud mode triggered by “mujhe padhna nahi aata”.' ,
    sources: 'backend/pramana/voice/persona.py, guru/style.py, core/student_voice.py, speech/acoustics.py.' },

  // 8 ─────────────────────────────────────────────────────────────── learning intelligence
  { type: 'split', kicker: 'Pramāṇa: the learning intelligence', title: 'It models what a child knows and why they are stuck; language models only phrase it',
    ratio: '1.25fr 1fr',
    leftTitle: 'Mechanisms (all implemented, deterministic code)',
    left: [
      { bullets: [
        '**Executable misconceptions:** 21 buggy rules across 10 concepts (fractions, percentages, linear equations), e.g. “adds across”: a/b + c/d = (a+c)/(b+d).',
        '**Diagnostic reasoning:** an answer that matches a rule raises a Bayesian posterior; Guru generates a **discriminating item** where the buggy and correct rules disagree; confirmation only after that probe. Slips and mishearings are separate hypotheses.',
        '**Bayesian Knowledge Tracing:** slip/guess by question type, noisy-AND credit to prerequisites, prerequisite consistency, **forgetting** via per-concept stability; drives question selection and a ~70%-success difficulty target.',
        '**Learning DNA:** explanation styles (visual, analogy, procedural, Socratic, real-world) are small experiments; the one that led to a correct next answer is preferred. No “how do you like to learn?” survey.',
        '**Memory:** an old misconception triggers a quick revisit before dependent topics; a forgetting radar schedules revision.',
        '**Grounded answers:** hybrid retrieval (local embeddings + BM25); quotes must match the source text or the answer is labelled “unverified”; NCERT chapters quoted with page numbers.'] },
    ],
    rightDark: true,
    rightTitle: 'Evidence, kept separate from guesses',
    right: [
      { bullets: [
        '**Conversation history** (what was said) ≠ **evidence** (scored attempts) ≠ **learner model** (mastery, posteriors) ≠ **classroom records** (attendance, homework).',
        'Model-generated text never writes a number: replies whose numbers do not match the data are rejected (`numbers_locked`).',
        'Teachers get estimates labelled as estimates (“please review”); parents get no diagnostic jargon.'] },
      { title: 'Benchmark', tag: 'Synthetic', text: '206 simulated students, 22-turn lessons: Guru precision **1.00**, recall 0.93, false labels **0%** (clean and noisy speech) vs a naive one-shot grader at 0.88 precision and 7.5% / 20% false labels. Spoken-answer reading 34/34. Synthetic learners, not classroom outcomes.' },
    ],
    sources: 'backend/pramana/guru/misconceptions.py, diagnosis.py, problems.py, dna.py, memory.py, radar.py; learner.py; grounding.py; eval/guru_benchmark.py → eval/results/guru_benchmark.json.' },

  // 9 ─────────────────────────────────────────────────────────────── ecosystem workflows
  { type: 'table', kicker: 'The classroom ecosystem', title: 'Every role can do its daily work by voice, and every action feeds the same picture',
    compact: true,
    columns: ['Role', 'Says (examples)', 'What happens', 'Status'],
    rows: [
      ['Student', '“Mujhe fractions samjhao” · “ek hint do” · “thoda aasaan karo” · “Main Diya hoon” (shared tablet)', 'Guru lesson; hints, simpler, cricket/market examples; homework, practice, mock exams; Mind Lab (why am I stuck, forgetting radar, debate, working checker, visual experiments); speaking practice', 'Built'],
      ['Teacher', '“Kamzor bachche kaun hain?” · “Percentage ka homework banao” → “haan” · “haziri lagao”', 'Insights: misconceptions with students’ words, mastery heat map, prerequisite gaps, groups, “what if” simulator; homework drafted and sent after a spoken yes; lesson plans, reports, oral tests with computed keys', 'Built'],
      ['Teacher', 'Records 25 s · “Shabaash mere sher!”', 'Cloned teacher voice and phrases in Guru’s lessons for her class; classroom (projector) mode', 'Built'],
      ['Parent', '“Is hafte Asha ne kya seekha?” · “Teacher ko bata dijiye ki…” → “haan”', 'Plain-language week, home activity, achievements, attendance, tests; message read back and sent after confirmation; phone line (IVR)', 'Built'],
      ['Everyone', '“Main Sunita, teacher hoon”', 'Voice sign-in in any supported language; server sessions limit each role to its own data', 'Partial: no PIN yet'],
    ],
    blocks: [
      { title: 'Teachers stay in charge', text: 'Insights explain who, why (evidence) and what to do; nothing reaches students or parents without the teacher’s or parent’s spoken confirmation. The system supports teaching, it does not grade teachers.' },
      { title: 'Home and school connected', text: 'A teacher note, a homework, a misconception resolved: each appears for the parent in plain words, with an activity using coins, rotis or a weighing scale.' },
    ],
    sources: 'agent/brain.py, agent/intents.py, school/, core/family.py, voice/persona.py, auth.py; docs/PARENT_PORTAL.md.' },

  // 10 ────────────────────────────────────────────────────────────── India access (required title)
  { type: 'split', kicker: 'Inclusive access', title: 'Designed for the India that digital education often leaves out',
    lead: '“Access to education should not depend on owning the right device, having the right internet connection, or being able to read the right interface.”',
    ratio: '1.2fr 1fr',
    leftTitle: 'Access modes',
    left: [
      { title: 'Shared tablet instead of one phone per child', tag: 'Built', text: '“Ab Kabir ki baari” switches the learner; each child’s progress is kept separately on the class device.' },
      { title: 'Teacher-led classroom mode', tag: 'Built', text: 'One projected screen; the whole class answers together.' },
      { title: 'Low connectivity', tag: 'Partial', text: 'Lesson packs download for offline practice and quizzes; answers sync later. Voice and AI need the internet (browser speech may work offline on some devices).' },
      { title: 'Basic phones', tag: 'Built', text: 'Phone (IVR) mode for students and parents over Twilio, plus an in-app simulator. Verified manually by the team; not yet piloted.' },
      { title: 'Voice instead of reading and typing', tag: 'Built', text: 'Every core flow by voice; “mujhe padhna nahi aata” turns on read-everything-aloud with shorter, slower replies.' },
      { title: 'Blind and low-vision learners', tag: 'Partial', text: 'Lessons and questions work fully by voice; screens have labels, keyboard support and focus rings. No screen-reader-first mode yet; visual tools need sight.' },
    ],
    rightTitle: 'Two scenarios',
    right: [
      { title: 'A government-school classroom', tag: 'Illustrative', text: 'Two tablets, one projector, patchy internet. Sunita projects classroom mode; children take turns on the tablets by saying their names; lessons downloaded in the morning run offline in the afternoon and sync after school. Meena hears the weekly update on a basic phone.' },
      { title: 'Ravi, a blind Class 7 student', tag: 'Illustrative', text: 'Ravi says “Guruji, fractions samjhao”, answers aloud (“teen bata chaar”), says “repeat” or “ruko” any time, and hears every reply. Today he needs help to open the app; a screen-reader-first mode is on the roadmap.' },
    ] },

  // 11 ────────────────────────────────────────────────────────────── use cases beyond
  { type: 'cards', kicker: 'Use cases', title: 'Voice changes who can ask, and what they dare to ask',
    cols: 3,
    cards: [
      { title: 'Children who struggle to read or write', tag: 'Built', text: 'Speaking is another way to show understanding: “I think 25 because 25 divided by 200” is read as a method, so the child gets credit for reasoning, not handwriting.' },
      { title: 'Revision and oral tests beyond school hours', tag: 'Built', text: 'Conversational revision before exams, mock exams, and teacher oral tests with computed answer keys, whenever the child has a device and connection.' },
      { title: 'Learning through familiar contexts', tag: 'Built', text: 'The same numbers retold as cricket overs, a sabzi market, a farm or a kitchen; home activities with coins and rotis for parent and child together.' },
      { title: 'Teachers improving their teaching', tag: 'Built', text: 'Which topics students repeatedly miss, which wrong ideas persist after re-teaching, which explanation styles worked: evidence for the teacher, never a judgement of the teacher.' },
      { title: 'Private questions on sensitive topics', tag: 'Planned', text: 'Puberty and reproductive-health questions students won’t ask aloud. The grounded tutor could answer only from a school-approved document and decline everything else. Needs age-appropriate content review, safeguarding, and teacher/parent policy first; it would not replace trained health educators.' },
      { title: 'Philosophy and exploratory dialogue', tag: 'Planned', text: '“What is freedom?” Guru’s Socratic debate exists today for maths claims (Mind Lab); extending it to open-ended philosophy discussion grounded in set texts is future work and has not been evaluated.' },
    ] },

  // 12 ────────────────────────────────────────────────────────────── market (research)
  R.MARKET,

  // 13 ────────────────────────────────────────────────────────────── architecture
  { type: 'layers', kicker: 'Technical architecture', title: 'A real engineered system: deterministic learning core, AI and voice at the edges',
    layers: [
      { name: 'Browser · React 18 + Vite', boxes: [['Student · teacher · parent screens', 'one app, role-based navigation, 320 px+'], ['Voice agent', 'VAD, barge-in, echo gate, provider fallback'], ['Offline + Demo Mode', 'service worker, lesson packs; in-browser demo']] },
      { name: 'API · FastAPI', boxes: [['auth.py', 'server sessions, role rules'], ['agent/brain.py', 'intent routing, LLM → rules fallback, number lock'], ['voice/', 'Gnani proxy, Live token, personas']] },
      { name: 'Learning core (ours)', kind: 'ours', boxes: [['guru/', 'lessons, diagnosis, 21 buggy rules, BKT, Mind Lab'], ['school/ + core/', 'classes, homework, family, IVR, offline, devices'], ['RAG: ingest, embed, grounding, assess', 'hybrid retrieval, quote-lock, verified questions']] },
      { name: 'Storage', boxes: [['SQLite (single file)', 'learner model, evidence, school records, caches'], ['Disk caches', 'TTS audio, LLM responses, embeddings model']] },
      { name: 'Third-party', kind: 'ext', boxes: [['Gnani', 'Prisma STT, Timbre TTS, voice clone'], ['Google Gemini', 'LLM roles, Gemini Live'], ['Anthropic (optional)', 'LLM roles'], ['Twilio', 'phone calls'], ['fastembed', 'local embedding model']] },
    ],
    blocks: [
      { title: 'Data flow in one turn', text: 'Speech → Gnani Prisma → text → auth (session, role) → brain picks an intent → Guru / school / family code computes the answer from SQLite → reply phrased (numbers locked) → Gnani Timbre → speaker. Every step has a fallback.' },
      { title: 'Engineering evidence', text: '378 backend tests and 53 frontend tests pass; a headless smoke test runs the whole demo with zero backend calls; security, UX and engineering audits are in docs/.' },
    ],
    sources: 'Repository layout (backend/pramana/*, frontend/src/*); README.md; docs/ARCHITECTURE.md, docs/FINAL_ENGINEERING_REPORT.md, docs/SECURITY_AUDIT.md.' },

  // 13b ───────────────────────────────────────────────────────────── engineering decisions
  { type: 'table', kicker: 'Engineering decisions', title: 'Each design choice trades fluency or scale for trust, cost and reach',
    lead: 'Alternatives are design comparisons we weighed, not a claim that every option was prototyped.',
    compact: true,
    columns: ['Problem', 'Choice', 'Why it fits', 'Alternative', 'Trade-off'],
    rows: [
      ['Diagnoses and numbers must be trustworthy', 'Deterministic core: buggy rules, computed keys, BKT; LLM only understands and phrases', 'Checkable, testable, works with no key; no hallucinated marks', 'All-LLM tutor', 'Hand-encoded curriculum (10 concepts so far)'],
      ['Tracking mastery from few answers', 'Bayesian Knowledge Tracing + prerequisites + forgetting', 'Interpretable, cheap, well studied; same code in product and simulation', 'Deep knowledge tracing', 'Needs per-concept parameters; simpler model of learning'],
      ['Indian, code-mixed speech', 'Gnani Prisma/Timbre, with Gemini Live and browser fallback', 'Indian languages and voices, code-mix output, voice cloning', 'Single global speech API', 'Rate limits; quality varies on fallback'],
      ['Provider risk', '`provider:model` per role; rules brain last', 'Swap Gemini/Anthropic/Evon by config; never fully down', 'Hard-wired provider', 'Rules brain understands less'],
      ['Grounded answers at low cost', 'Local embeddings + BM25, reciprocal-rank fusion, quote-lock', 'No per-query fee; offline; exact citations', 'Hosted vector DB', 'English-centred; in-memory index'],
      ['Deploy anywhere a school can', 'FastAPI + SQLite, one Docker image', 'Zero-ops; runs on a school server or free host', 'Postgres + microservices', 'Single instance; scaling needs a DB change'],
      ['Low-end devices', 'React + Vite, no UI framework, one design system', 'Small bundle, 320 px layouts, 44 px touch targets', 'Component library', 'More hand-written CSS'],
    ],
    sources: 'README.md “Key technical decisions”; docs/ARCHITECTURE.md; backend/pramana/llm.py, learner.py, embed.py; Dockerfile.' },
  // 14 ────────────────────────────────────────────────────────────── dependencies (research)
  R.DEPENDENCIES,

  // 15 ────────────────────────────────────────────────────────────── built by voice
  { type: 'split', kicker: 'India runs on voice, and so did our build', title: 'Built by voice with Wispr Flow; runs on voice with Gnani',
    ratio: '1fr 1fr',
    leftTitle: 'Development time: Wispr Flow (not part of the app)',
    left: [
      { bullets: [
        'We **dictated our prompts and coding instructions** to the AI coding assistant with Wispr Flow.',
        'We **dictated documentation, requirements and feature descriptions**: the voice-first spec was itself spoken.',
        'We used it while **testing voice flows**, describing barge-in, echo and mishearing behaviour as we heard it.'] },
      { callout: 'Speaking our requirements surfaced the same problems our users face: code-mixed sentences, numbers said as words, interruptions. Many of Guru’s behaviours (“did you say 15 or 50?”) came from hearing them first.' },
    ],
    rightDark: true,
    rightTitle: 'Runtime: the app’s own voice stack',
    right: [
      { bullets: [
        '**Gnani Prisma v3.0** (speech to text) and **Timbre v3.0** (text to speech) are the primary runtime voice.',
        '**Gemini Live** takes over automatically if Gnani fails mid-conversation; the **browser’s** speech is the last resort.',
        'Wispr Flow is **not** a runtime dependency: nothing in the shipped product calls it.'] },
      { title: 'What we do not claim', text: 'That the whole codebase was written hands-free, or any dictation metrics: we did not measure them.' },
    ] },

  // 16 ────────────────────────────────────────────────────────────── differentiation
  { type: 'table', kicker: 'Differentiation', title: 'The difference is the combination: voice, diagnosis and three connected roles',
    lead: 'Compared with product categories in general, not specific competitors; individual products vary.',
    compact: true,
    columns: ['Category', 'Typically built for', 'What Pramāṇa Bodhi adds'],
    rows: [
      ['School LMS / management systems', 'Content, attendance, grades; screen-and-form workflows', 'A learning model behind every record; voice workflows with spoken confirmation; parent views in plain language'],
      ['General AI chatbots', 'Answering questions fluently', 'Decides from evidence: misconception hypotheses tested by probes; numbers computed by code and locked; teacher and parent loop'],
      ['AI tutoring apps', 'Individual learners with their own device, often text-first', 'Shared-tablet, classroom and phone modes; Hinglish/code-mixed speech; teacher’s own voice; teacher Insights'],
      ['Speech-to-text tools', 'Turning speech into text', 'Understanding maths in speech: “teen bata chaar”, method vs answer, “15 or 50?” confirmation, barge-in'],
      ['Content repositories', 'Access to videos and PDFs', 'Understanding over access: grounded, cited answers from those materials plus diagnosis of what was not understood'],
    ],
    blocks: [
      { title: 'Our original engineering', text: 'Diagnosis engine and buggy-rule library, computed-key problem generator, BKT with forgetting, Mind Lab models, rules brain, voice pipeline (VAD, barge-in, echo gate, verbaliser, style adaptation, fallback), quote-lock grounding, teacher simulator, parent wording, low-resource modes.' },
      { title: 'What we use from others', text: 'Gnani (STT, TTS, voice clone), Google Gemini and optionally Anthropic (understanding, phrasing), fastembed (embeddings), Twilio (telephony), React, FastAPI, SQLite.' },
    ] },

  // 17 ────────────────────────────────────────────────────────────── launch plan (research-informed)
  R.LAUNCH,

  // 18 ────────────────────────────────────────────────────────────── evidence & measurement
  { type: 'split', kicker: 'Evidence and impact measurement', title: 'What is proven today, and what a pilot must prove next',
    ratio: '1fr 1fr',
    leftTitle: 'Measured so far (no real-student data yet)',
    left: [
      { bullets: [
        '**Engineering:** 378 backend tests pass (7 skip without live keys); 53 frontend tests; a headless smoke test runs the full demo at 360/768/1366 px with 0 backend calls.',
        '**Synthetic diagnosis benchmark:** 206 simulated students; precision 1.00, recall 0.93, 0% false labels (see slide 8).',
        '**Spoken answers:** 34/34 utterances read correctly (English, Hinglish, Devanagari, code-mixed).',
        '**Retrieval:** 58 questions, hybrid hit@3 0.845, hit@8 1.00, MRR 0.757 (no LLM).',
        '**Live providers:** Gemini, Gemini Live, Gnani REST verified in our audit; Anthropic, Gnani Evon, streaming, Twilio verified manually by the team.'] },
      { callout: 'None of this is evidence of improved learning outcomes. That requires the pilot on the right.' },
    ],
    rightTitle: 'Pilot metrics (planned)',
    right: [
      { bullets: [
        '**Voice quality:** share of student utterances understood first time, per language; confirmation rate; fallback rate.',
        '**Diagnosis:** teacher agreement with flagged misconceptions (blind review of transcripts).',
        '**Learning:** pre/post test on the pilot chapters vs a comparison class; misconception persistence after 2 weeks.',
        '**Teacher time:** minutes for attendance, homework and “who needs help” with and without the assistant.',
        '**Parents:** share who listen to the weekly update and send at least one message.',
        '**Safety:** consent recorded, incidents, opt-outs; data stays within the school deployment.'] },
    ],
    sources: 'tests/, frontend/src/**/*.test.*, scripts/demo_smoke.py, eval/results/*.json, docs/KNOWN_ISSUES.md, docs/DEMO_MODE_TESTING.md.' },

  // 19 ────────────────────────────────────────────────────────────── roadmap & limitations
  { type: 'split', kicker: 'Limitations and roadmap', title: 'Honest about the gaps, with a focused order to close them',
    ratio: '1fr 1.15fr',
    leftTitle: 'Known limitations today',
    left: [
      { bullets: [
        '**Identity:** server sessions and role rules exist, but no PIN or school login yet.',
        '**Curriculum:** Guru covers 10 Class 7–9 maths concepts; other subjects only through the grounded tutor.',
        '**Scale:** SQLite, single instance; the free hosted demo resets data on restart.',
        '**Offline:** practice and quizzes yes; voice and AI need the internet.',
        '**Accessibility:** no screen-reader-first mode; visual tools need sight.',
        '**Rules mode:** some voice actions (e.g. enrolling students by voice) need an LLM.'] },
    ],
    rightTitle: 'Roadmap (planned, prioritised by impact × feasibility)',
    right: [
      { title: '1 · Before any pilot', tag: 'Planned', text: 'School PIN login, parent consent flows, persistent hosted database, data-retention policy.' },
      { title: '2 · Pilot scope', tag: 'Planned', text: 'More NCERT Class 6–8 maths chapters (the buggy-rule format extends chapter by chapter); richer oral assessment.' },
      { title: '3 · Reach', tag: 'Planned', text: 'More languages and voices as providers add them; screen-reader-first mode; lower-bandwidth voice; on-device STT option for offline voice.' },
      { title: '4 · Depth', tag: 'Planned', text: 'Science with the same diagnose-then-probe pattern; teacher professional-development insights; integrations with school systems where feasible.' },
    ] },

  // 20 ────────────────────────────────────────────────────────────── closing
  { type: 'closing', title: 'Every child should be understood, not just marked',
    lead: 'Pramāṇa Bodhi turns a spoken answer into evidence about a belief, and shares that evidence with the teacher and the family, in the language they speak, on the devices they actually have.',
    cards: [
      { title: 'What we built', text: 'A working voice-first system for students, teachers and parents, with a deterministic learning core and Gnani at its voice.' },
      { title: 'Why it matters', text: 'Foundational maths gaps are invisible in marks. Diagnosis plus voice makes them visible and fixable at scale.' },
      { title: 'What we ask', text: 'Design-partner schools and NGOs for a consented, measured pilot in one chapter, one term.' },
    ],
    meta: ['Team Pramāṇa', 'Try the no-key interactive demo in the app', 'Code, tests and docs in the repository'] },
]

module.exports = { SLIDES, META }
