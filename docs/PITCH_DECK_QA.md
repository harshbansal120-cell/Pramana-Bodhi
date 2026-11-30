# Pitch deck QA (30 Nov 2026)

## Files

| File | Result |
|---|---|
| `Pramana_Bodhi_Pitch_Deck.pdf` | 21 pages, 16:9 (13.33 × 7.5 in), 590 KB (limit 10 MB), 5,048 extractable words, one image (the logo), fonts embedded (Segoe UI, plus Nirmala UI for Devanagari) |
| `Pramana_Bodhi_Pitch_Deck.pptx` | 21 slides, 783 KB. Passes the OOXML validator (schema, relationships, content types). Generated from the same `slides.js` |
| Source | `scripts/pitch_deck/` (content, HTML and PPTX builders, CSS, fit checker) |

**PPTX:** this is an editable *source*, simplified in layout. It could not be rendered for visual checking, because neither LibreOffice nor PowerPoint is installed here. Text boxes use shrink-to-fit. **Submit the PDF**, and open the PPTX in PowerPoint before presenting from it.

## PDF compliance

- **Pages:** 21, under the 30-page limit.
- **Size:** 590 KB, under 10 MB.
- **Text:** all arguments, numbers, tables and diagrams are real text. The architecture diagram and the lesson flow are HTML boxes, not images.
- **Images:** the logo is the only image, and nothing depends on it.
- **Reading order:** checked by extracting each page with PyMuPDF. Each page starts with its kicker and headline, then the body in layout order.
- **Fit:** an automated check runs in headless Chrome on every slide. It confirmed no content past the page, no clipped boxes, nothing off the right edge, and no collision with the sources line.
- **Auto-fit:** each slide's content is enlarged until it fills the page, from 1.05× (densest) to 1.375×. The densest slides have body text of about 12 pt; most are 13–15 pt.
- **Visual review:** every page was rendered and reviewed. Fixes made along the way:
  - an architecture slide that overflowed was split in two (architecture, and engineering decisions);
  - the dependency and voice tables were tightened;
  - text blocks below tables now stay together;
  - empty space on sparse slides was removed.

## Slide-by-slide check

| # | Slide | Mandatory area | Checked |
|---|---|---|---|
| 1 | Cover | — | Team, track, live link, runtime voice named |
| 2 | Problem | Problem | Every figure sourced and dated; PARAKH marked "as reported" |
| 3 | Three people | Problem, users | Labelled illustrative composites |
| 4 | Solution | Solution | Every feature tagged Built |
| 5 | Asha's real lesson | Solution | Matches the captured engine replies in `frontend/src/demo/data.json` |
| 6 | Voice pipeline | Voice | Our engineering separated from Gnani's; limits stated |
| 7 | Personalised voice | Voice | Clone vs selection vs phrases distinguished; consent; no model training |
| 8 | Learning intelligence | Technical | Mechanisms match the code; benchmark labelled Synthetic |
| 9 | Ecosystem workflows | Users | Sign-in marked Partial (no PIN) |
| 10 | Designed for the India… | Users, access | Required title and statement; Built, Partial and Illustrative labels |
| 11 | Use cases | Users | Sensitive topics and philosophy marked Planned, with safeguards |
| 12 | Who it is for / market | **Who it is for** | TAM/SAM/SOM with basis; assumptions labelled; no share percentages |
| 13 | Architecture | Technical | Matches the repository layout |
| 14 | Engineering decisions | Technical | Alternatives framed as design comparisons |
| 15 | Dependencies | **Dependencies** | Public prices with dates; Gnani "quote needed"; runtime, optional and development tools separated |
| 16 | Built by voice | Voice | Wispr Flow uses as stated by the team; not a runtime dependency; no metrics |
| 17 | Differentiation | — | Compared with categories, not named competitors |
| 18 | Launch plan | **Launch plan** | All stages Planned; no partnerships claimed; illustrative cost labelled as an assumption |
| 19 | Evidence and measurement | Evidence | No outcome claims; pilot metrics listed |
| 20 | Limitations and roadmap | — | Limitations match docs/KNOWN_ISSUES.md |
| 21 | Closing | — | The ask is a pilot |

## Citation audit

- Every external number on slides 2, 12, 15 and 18 has a source on the slide and a row in `PITCH_DECK_RESEARCH.md`, with its year and label.
- Secondary sources are marked as such: government-school enrolment and count, PARAKH 2024, CWSN enrolment, Samagra Shiksha ICT figures.
- Product claims map to code or test evidence in `PITCH_DECK_EVIDENCE_MAP.md`.

## Independent judge simulation (strict, before the final fixes)

| Criterion | Score /10 | Note |
|---|---|---|
| Problem clarity | 8 | Strong, dated ASER and UDISE figures; human scenarios clearly labelled |
| Solution relevance | 9 | A real lesson transcript shows the mechanism |
| India-specific impact | 8 | Shared devices, phone, Hinglish; accessibility honestly marked Partial |
| User and market understanding | 7 | Transparent sizing, but the SAM is not narrowed to the target classes (no verified class-wise data) |
| Voice-first innovation | 9 | Pipeline, personalisation and fallbacks are specific and verifiable |
| Technical sophistication | 9 | Deterministic diagnosis, BKT, number lock, decisions table |
| Feasibility and resilience | 7 | Fallbacks implemented; Gnani cost unknown |
| Go-to-market | 6 | Credible but untested; no partner yet |
| Credibility and evidence | 8 | Honest labelling; no real-student data |
| Presentation quality | 8 | Consistent and readable; text-dense by design, since judges read the text |

**Five weakest areas and what was done:**
1. **Go-to-market:** added a concrete first-meeting tactic (the no-key demo) and an illustrative per-turn cost. The real fix is a signed design partner.
2. **Market:** kept the SAM honest instead of inventing a class-wise figure. The target classes are stated in words.
3. **Resilience cost:** stated "Gnani quote needed" and the planned Bhashini or open-source adapter, rather than guessing a price.
4. **Teacher burden evidence:** added 1.04 lakh single-teacher schools (UDISE+ 2024-25).
5. **Consistency:** unified "verified manually by the team" wording; clarified latency ("no published benchmarks").

## Open items for the team

- **Deadline:** the hackathon pages conflict on the Round 2 deadline (29 vs 30 Nov), and the deck rules are not public. Confirm both on the logged-in dashboard.
- **Live link:** the deck links `pramana-5rue.onrender.com`. Redeploy so it includes the Demo Mode and the latest UI fixes, and keep it running until 2 Dec as the dashboard requires.
- **Video:** the video walkthrough is a separate Round 2 deliverable and is not covered here.
