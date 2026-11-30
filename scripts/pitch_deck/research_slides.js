// The four research-backed slides, merged into slides.js by fill.js. Every figure has a source on the slide;
// the full register with URLs and calculations is docs/PITCH_DECK_RESEARCH.md.
module.exports = {
  PROBLEM: { type: 'stats', kicker: 'The problem', title: 'India got children into school; the gap now is understanding, and it is invisible in marks',
    lead: '24.72 crore students (247 million) in 14.67 lakh schools, taught by 1.03 crore teachers (UDISE+ 2025-26), including 1.04 lakh single-teacher schools (UDISE+ 2024-25). Yet in rural government schools:',
    stats: [
      { value: '26.5%', label: 'of Class 5 children can do a division sum', src: 'ASER 2024 (rural, govt schools)' },
      { value: '41.9%', label: 'of Class 8 children can do a division sum', src: 'ASER 2024 (rural, govt schools)' },
      { value: '23.4%', label: 'of Class 3 children can read a Class 2 text', src: 'ASER 2024 (rural, govt schools)' },
      { value: '37%', label: 'national average maths score, Class 9', src: 'PARAKH Rashtriya Sarvekshan 2024 (as reported)' },
    ],
    blocks: [
      { title: 'Why existing tools miss it', bullets: [
        'A wrong answer is marked wrong; the **belief behind it** (“p% of N is p”) is never found, so it returns in the next chapter.',
        'Many children learn in a language they do not speak at home: UNESCO estimates **40% of learners worldwide** are not taught in their mother tongue; NEP 2020 asks for home-language instruction to at least Grade 5.',
        'Reading and typing are themselves barriers when a child cannot yet read a Class 2 text.'] },
      { title: 'Devices exist, but are shared and under-used', bullets: [
        '**67.4%** of schools have internet and **69.9%** have computers (UDISE+ 2025-26), but in 2024 children were seen using a computer in only **11.1%** of visited government schools (ASER).',
        '**89.1%** of rural 14–16 year-olds have a smartphone at home, but only **31.4%** of users own one (girls 26.9%) (ASER 2024): learning must work on **shared** devices.'] },
    ],
    sources: 'UDISE+ 2025-26 via PIB backgrounder (17 Aug 2026); UDISE+ 2024-25 (PIB, 28 Aug 2025); ASER 2024 Rural, Pratham/ASER Centre (Jan 2025); PARAKH Rashtriya Sarvekshan 2024 as reported by ThePrint (8 Jul 2025); UNESCO “Multilingual education” (Mar 2025); NEP 2020 para 4.11. Register: docs/PITCH_DECK_RESEARCH.md.' },

  MARKET: { type: 'table', kicker: 'Who it is for · how many', title: 'Built for government-school classrooms first: a focused start inside a very large market',
    lead: 'Three user groups share one system: students, their teachers and their parents. Sizing is in students; teachers and parents follow from the same classes. No market-share percentages are assumed.',
    compact: true,
    columns: ['Layer', 'Definition', 'Size', 'Basis'],
    rows: [
      ['TAM', 'All school students in India (and their teachers)', '24.72 crore students · 1.03 crore teachers · 14.67 lakh schools', 'UDISE+ 2025-26, directly reported'],
      ['SAM', 'Students in government schools: the setting the product is designed for (shared devices, Hinglish/Indian languages, teacher-led)', '≈11.89 crore students (≈48% of enrolment) in ≈10.05 lakh government schools', 'MoE data as reported (ThePrint, Careers360), 2025-26; share derived 11.89 ÷ 24.72'],
      ['SOM, year 1', 'Design-partner pilot: 10 schools × 2 classes (Classes 6–8) × ~45 students', '≈900 students · ≈20 teachers · their parents', 'Our plan (assumption), not a forecast of share'],
      ['SOM, year 2', 'Through 2–3 NGO/CSR partners already running school tablet or smart-class programmes: ~200 schools × 2 classes × ~45', '≈18,000 students · ≈400 teachers', 'Our plan (assumption), conditional on pilot results'],
      ['Inclusion lens', 'Persons with a seeing disability (all ages); children with special needs enrolled', '≈50 lakh (Census 2011, derived 18.8% × 2.68 crore) · 22.1 lakh CWSN enrolled (2025-26)', 'Census 2011 (C-20); UDISE+ analyses (secondary)'],
    ],
    blocks: [
      { title: 'First users, specifically', text: 'Classes 6–8 maths in Hindi-belt government and low-fee schools, where Hinglish is the classroom language and the 10 concepts Guru covers (fractions, percentages, equations) are taught.' },
      { title: 'Why the SAM is reachable', text: 'Government schools already have hardware to run on: 69.9% of schools have computers (UDISE+ 2025-26) and Samagra Shiksha has sanctioned ~1.3 lakh smart classrooms and ~1.4 lakh ICT labs (parliamentary replies, Dec 2024–Feb 2025). Pramāṇa Bodhi needs a browser, not a device per child.' },
    ],
    sources: 'UDISE+ 2025-26 (PIB backgrounder, Aug 2026); ThePrint 8 Jul 2026 and Careers360 (government-school enrolment and count, secondary); Census 2011 Table C-20 (ORGI presentation, UN 2017); Rajya Sabha 4 Dec 2024 / Lok Sabha 3 Feb 2025 replies (secondary). Calculations: docs/PITCH_DECK_RESEARCH.md.' },

  DEPENDENCIES: { type: 'table', kicker: 'Dependencies, cost and resilience', title: 'Every paid dependency has a working fallback, and the learning core needs none',
    compact: true,
    columns: ['Dependency', 'Purpose', 'Cost model (public, 30 Nov 2026)', 'Risk', 'Mitigation (implemented unless marked)'],
    rows: [
      ['Gnani Prisma + Timbre', 'Primary STT, TTS, voice clone', 'No public price list; quote needed from Gnani', 'Price, quota; 429 bursts observed', 'Retry; auto-fallback to Gemini Live, then browser speech; TTS cache. Planned: Bhashini / open-source adapter'],
      ['Google Gemini', 'Voice brain (3.5 Flash-Lite), generation (3.8 Flash), Live fallback', 'Per 1M tokens: 3.5 Flash-Lite $0.30 / $2.50; 3.8 Flash $0.75 / $3.75 (to $1.50 / $7.50 from 1 Jan 2027); Live audio ≈$0.005 / $0.018 per min', 'Overload (503/504 observed), limits, price changes', 'Retry on another model; 15 s cap, then rules brain; response cache'],
      ['Anthropic Claude', 'Optional alternative LLM', 'Per token: e.g. Haiku 5.5 $0.10 / $0.50 per 1M', 'Optional', 'Swap by configuration'],
      ['Twilio', 'Basic-phone (IVR) mode', 'India outbound $0.0496/min to mobile; inbound rate not published', 'Per-minute cost at scale', 'Optional feature; in-app phone simulator'],
      ['Hosting (Render) + SQLite', 'Demo hosting; storage', 'Free tier sleeps, no disk; from $7/month + $0.25/GB disk', 'Data loss on free tier', 'One Docker image runs on any server'],
    ],
    blocks: [
      { title: 'If a provider fails or gets expensive', bullets: [
        '**Gnani down or costly:** voice continues on Gemini Live, then the browser. Diagnosis and records are unaffected.',
        '**LLM limits or slow:** the rules brain answers common intents with no key.',
        '**No network:** downloaded practice continues and syncs later; voice pauses.'] },
      { title: 'Runtime vs development vs optional', bullets: [
        '**Runtime:** Gnani, Gemini, browser speech. **Optional:** Anthropic, Gnani Evon, Twilio, streaming.',
        '**Open source, local, no fee:** fastembed, BM25, React, FastAPI, SQLite.',
        '**Development only:** Wispr Flow, an AI coding assistant (never called by the product).'] },
    ],
    sources: 'aistudio.google.com/docs/pricing; platform.claude.com pricing; twilio.com voice pricing (India); render.com/pricing; gnani.ai/pricing (on request). Accessed 30 Nov 2026. Behaviour: docs/KNOWN_ISSUES.md.' },

  LAUNCH: { type: 'cards', kicker: 'Launch plan', title: 'From ten design-partner schools to state programmes, one measured step at a time',
    cols: 4,
    cards: [
      { label: 'Stage 1 · months 0–6', title: 'Design partners', tag: 'Planned', blocks: [{ bullets: [
        'Recruit **10 schools** through education NGOs and CSR programmes that already run tablets or smart classes, plus teacher communities.',
        'Offer a free, consented pilot on one chapter; the teacher co-designs.',
        'Bring the no-key demo to the first meeting: a teacher hears Asha’s lesson in 5 minutes.'] }] },
      { label: 'Stage 2 · one term', title: 'Validate outcomes', tag: 'Planned', blocks: [{ bullets: [
        'Parent consent, age-appropriate use, data kept in the school deployment.',
        'Baseline and end-of-term tests vs a comparison class; teacher review of flagged misconceptions.',
        'Weekly feedback loop on voice quality per language.'] }] },
      { label: 'Stage 3 · year 2', title: 'Expand distribution', tag: 'Planned', blocks: [{ bullets: [
        '**2–3 NGO/CSR partners**, ~200 schools.',
        'Approach state programmes and teacher-training institutes with pilot evidence.',
        'Explore interoperability with DIKSHA content (2.25 crore registered users) where feasible. No partnership exists today.'] }] },
      { label: 'Stage 4 · sustain', title: 'Sustainable model', tag: 'Planned', blocks: [{ bullets: [
        'Per-school or per-class subscription; CSR-sponsored access for government schools; state procurement later.',
        'No device per child: shared tablets, projector and basic phones.',
        'Main cost drivers are voice minutes and LLM calls; the deterministic core and caching keep them low. Prices are not set yet.',
        'Illustrative: one voice turn ≈1,500 input + 150 output tokens on Gemini 3.5 Flash-Lite ≈ $0.0008 (token counts assumed); Gnani voice cost needs a quote.'] }] },
    ],
    foot: 'Nothing here is a claimed partnership, endorsement, user or revenue figure: all stages are plans. DIKSHA figure: PIB backgrounder, 28 Jun 2026.' },
}
