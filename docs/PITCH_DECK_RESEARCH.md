# Pitch deck research register

This register backs every external fact in `Pramana_Bodhi_Pitch_Deck.pdf`. All sources were accessed on 30 Nov 2026.

**Labels:**
- **DR** — the figure appears directly in the source.
- **Derived** — calculated by us.
- **Secondary** — taken from a news or analysis site, because the primary document could not be opened.

**Regenerating the deck:** the source is in `scripts/pitch_deck/`.
1. Copy `frontend/public/logo.png` into that folder.
2. Run `node build_html.js`.
3. Print `deck.html` to PDF with headless Chrome, using `--virtual-time-budget=8000` so the auto-fit script runs first.
4. For the PPTX, run `node build_pptx.js`. It needs `pptxgenjs`.

## 1. Hackathon (hackos.scaler.com/wispr/ and /wispr/dashboard.html)

- **Name and track:** "India Runs on Voice", described as "A Scaler × Wispr Flow hackathon". Education is one of five tracks.
- **Round 2 deliverables (dashboard):**
  - codebase, on the Docker template;
  - live link, working until 2 Dec;
  - public video walkthrough;
  - idea deck, on your theme.
- **Deadlines conflict:** the landing page says the build is due 29 Nov; the dashboard says Round 2 runs 27–30 Nov. **The team should confirm the deadline.**
- **Deck format rules:** the public pages do not state PDF format, a 30-page limit, a 10 MB limit, or that judges read the text. The deck follows the team's stated constraints. Judging criteria are not public; they are shared per round, probably behind login.
- **Wispr Flow:** required to take part ("Get Wispr Flow to take part"). It can be used with any editor or AI tool.

## 2. Indian education context

| Figure in deck | Value | Definition, year | Source | Label |
|---|---|---|---|---|
| Students | 24.72 crore | School enrolment, UDISE+ 2025-26 | PIB backgrounder "Beyond the Numbers", 17 Aug 2026 (static.pib.gov.in/…/doc2026817960201.pdf) | DR |
| Schools | 14.67 lakh | UDISE+ 2025-26 | same | DR |
| Teachers | 1.03 crore | UDISE+ 2025-26 | same | DR |
| Schools with computers / internet | 69.9% / 67.4% | UDISE+ 2025-26 | same | DR |
| Single-teacher schools | 1,04,125 | UDISE+ 2024-25 | PIB release 28 Aug 2025 (ID 2161543) | DR |
| Government-school enrolment | ≈11.89 crore (≈48.1%) | 2025-26 | MoE data reported by ThePrint, 8 Jul 2026 | Secondary; share Derived (11.89 ÷ 24.72) |
| Government schools | ≈10,05,245 | 2025-26 | Careers360 | Secondary |
| Class 5 can divide | 26.5% | ASER 2024 Rural, government schools | ASER Centre, India tables (Jan 2025) | DR |
| Class 8 can divide | 41.9% | same | same | DR |
| Class 3 can read a Class 2 text | 23.4% | same | same | DR |
| Children seen using a computer | 11.1% of visited government schools | ASER 2024 | same | DR |
| Smartphone at home / owns one (14–16) | 89.1% / 31.4% of users (girls 26.9%) | ASER 2024 | same | DR |
| Class 9 maths average | 37% | PARAKH Rashtriya Sarvekshan 2024 | ThePrint, 8 Jul 2025 (the official page returned a 404) | Secondary |
| Mother tongue | 40% of learners worldwide not taught in their mother tongue | UNESCO, Mar 2025 | unesco.org/en/languages-education/need-know | DR (global) |
| NEP 2020 | Home language to at least Grade 5 | para 4.11 | NEP 2020 (via PRS India) | DR |
| Seeing disability | ≈50 lakh (18.8% × 2.68 crore) | Census 2011, all ages | ORGI presentation at the UN, 2017 (Table C-20) | Derived (exact count 50,33,431 is Secondary) |
| CWSN enrolled | 22.1 lakh | 2025-26 | Analyses of UDISE+ data | Secondary |
| Smart classrooms / ICT labs | ~1.3 lakh / ~1.4 lakh sanctioned | Samagra Shiksha, Dec 2024–Feb 2025 | Rajya Sabha 4 Dec 2024; Lok Sabha 3 Feb 2025 replies | Secondary, approximate |
| DIKSHA | 2.25 crore registered users | As of 27 Jun 2026 | PIB backgrounder, 28 Jun 2026 | DR |

**Not verified, so not used:**
- a rural share of schools;
- a national count of first-generation learners;
- India-specific figures on children not taught in their mother tongue;
- NFHS parental-education figures (primary fact sheets unavailable).

## 3. Market calculation (slide 12)

- **TAM** = all school students = 24.72 crore. This is directly reported. Teachers (1.03 crore) and schools (14.67 lakh) are shown alongside, not added, to avoid double counting.
- **SAM** = students in government schools ≈ 11.89 crore.
  - **Rationale:** the product is designed for shared devices, Indian languages and teacher-led classrooms.
  - **Further narrowing:** not computed. Narrowing to Classes 6–8 and Hindi-belt states would need class-wise and state-wise UDISE+ tables, which we did not verify. It is described in words only.
- **SOM, year 1** = 10 schools × 2 classes × 45 students ≈ 900 students and 20 teachers. **Assumption:** our pilot plan.
- **SOM, year 2** = 200 schools × 2 × 45 ≈ 18,000 students and 400 teachers. **Assumption:** reached through 2–3 NGO/CSR partners, and conditional on pilot results.
- **Class size of 45:** a planning assumption for upper-primary government classes. It is not a sourced national average (the national pupil–teacher ratio is 24:1).
- **No market-share percentages and no revenue figures are claimed.**

## 4. Dependency pricing (slide 15)

| Dependency | Public price (30 Nov 2026) | Source |
|---|---|---|
| Gnani Prisma / Timbre | No public price list; demo or API-key request only | gnani.ai/pricing |
| Gemini 3.5 Flash-Lite (voice brain) | $0.30 input / $2.50 output per 1M tokens | aistudio.google.com/docs/pricing |
| Gemini 3.8 Flash (generation) | $0.75 / $3.75 per 1M until 31 Dec 2026; $1.50 / $7.50 from 1 Jan 2027 | same |
| Gemini Live (3.8 Live) | Audio $3.00 input (≈$0.005/min) / $12.00 output (≈$0.018/min) per 1M | same |
| Anthropic Claude Haiku 5.5 / Sonnet 5.5 | $0.10 / $0.50 and $2 / $10 per 1M | platform.claude.com pricing |
| Twilio India | Outbound $0.0496/min to mobile, $0.0699/min to local; inbound PSTN rate not published | twilio.com/en-us/voice/pricing/in |
| Render | Free: 512 MB, sleeps after 15 min, no persistent disk. Paid from $7/month; disk $0.25/GB/month | render.com/pricing, /docs/free |

**Model names** come from the app's configuration (`/api/agent/status` reports `google:gemini-3.5-flash-lite` for the brain, `gemini-3.8-flash` for generation and `gemini-3.8-live` for Live).

**Illustrative cost per voice turn:**
- (1,500 × $0.30 + 150 × $2.50) ÷ 1,000,000 ≈ **$0.0008**.
- The token counts are an assumption, not a measurement.
- Gnani voice cost is excluded, pending a quote.

## 5. Product facts

These are taken from the repository, not from external research; see `docs/PITCH_DECK_EVIDENCE_MAP.md`.
