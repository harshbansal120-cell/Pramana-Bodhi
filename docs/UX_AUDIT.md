# Pramāṇa Bodhi: UI/UX audit (checkpoint, before any redesign)

## How this audit was done

- **The real app** was run against an isolated, realistic classroom:
  - teacher Sunita with Class 8B of 6 students, 4 of whom have real simulated lesson history (including a fractions misconception);
  - attendance, published homework and a scheduled unit test;
  - parent Meena linked to Asha.
- **Screens were captured** by headless Chrome, driven over the DevTools protocol, signed in as each role: 15 screens at 360 px, 768 px and 1366 px. For every screen the console, layout width, small text, unlabelled inputs and touch-target sizes were recorded.
- **Code reviewed:** `App.jsx`, every file in `pages/`, `voice/`, and `styles.css`, `school.css`, `lab.css`.
- **Not changed:** nothing. This document is the only output.

Screenshots: session scratchpad `ux/shots/` (01–15).

**Console errors on all 15 screens: none.**

---

## 1. Existing UI architecture

- **Stack:** React 18 and Vite, with no router. `App.jsx` holds `page` state, with `NAV`, `VIEW_PAGE` and `PAGE_VIEW` maps per role. Navigation by voice (`navigate.view`) uses the same maps.
- **Layout:** a 220 px dark sidebar (`#211d3f`), a scrolling main area, and a voice dock pinned to the bottom of the main column. Below 980 px the sidebar becomes a wrapped row of links, and the shell height becomes `auto`.
- **Styling:** three hand-written stylesheets (`styles.css` 421 lines, `school.css`, `lab.css`).
  - CSS variables exist (`--accent` indigo `#3f3a9c`, `--good`, `--bad`, `--saffron`, `--paper`, `--line`), but there are **120 distinct hex colours** and **46 inline `style={{}}`** objects.
  - Headings use Georgia (serif), body text Inter or Segoe UI.
  - **The palette predates the brand.** Indigo and purple dominate; the logo's navy, green and gold appear only in the logo.
- **Shared pieces:**
  - **Already shared:** `VoiceDock`, `useVoiceAgent`, `useAction` (busy and error), the `.card` / `.stat` / `.chip` / `.note` classes, `Listen` buttons, and the modal `.modal-backdrop`.
  - **Missing:** a shared Button/Empty-state/Loading component (each page hand-rolls its own); a shared Page header; a shared metric tile with an explanation.
- **Roles and pages (all functional, none are mock-ups):**

| Role | Pages in the sidebar (in order) |
|---|---|
| Student (9) | Guru (lesson chat, the home page) · Today · My journey · Mind Lab · My progress · Speaking · Modes · Practice · Doubts (textbook tutor) |
| Teacher (9) | Assistant (home) · Classroom · Copilot · My voice · Teacher Studio · Classroom mode · Low-resource modes · Library · Evaluation |
| Parent (9) | Overview · Ask Pramāṇa · Learning journey · Attendance & homework · Home learning · Teacher communication · Achievements · Child report · Profile & settings |

---

## 2. Current user journeys (as observed)

**Student.**
1. Sign in by voice or a role card, then pick a profile.
2. Land directly in the **Guru lesson chat**.
3. Today's homework and plan, progress and practice are each one or more sidebar items away.
4. Asking a question means using the bottom voice dock (or typing in it).

**Teacher.**
1. Sign in and land in the **Assistant chat** with a "class at a glance" box.
2. Classroom management (classes, roster, attendance, material, homework, interventions) is one long page.
3. Insights are split across **Teacher Studio** (heat map, misconceptions), **Copilot** (plans, reports, recommendations) and the Assistant.

**Parent.**
1. Sign in and land on the **Overview**: summary, four tiles, the weekly briefing, support areas and teacher updates.
2. The other eight sections are reachable from the sidebar.
3. With no child linked, a guided linking step is shown first.

---

## 3. Problems found (prioritised; screenshot ids in brackets)

### Critical: the experience on phones and small tablets

1. **The voice dock is not pinned on screens ≤ 980 px [04, 14].** The shell becomes `height: auto`, so the dock sits after all the content. On a 360 px phone the student's talk button is about 6,000 px down the page. Yet voice is meant to be the main way students act.
2. **The sidebar becomes a block of 9 wrapped links plus the profile [04, 10, 14].** On a 360 px phone it fills the first ~250 px of the screen before any content.
3. **The student lesson is reordered so the mastery panel comes first [04].** `.guru-side { order: -1 }` puts "Guru's thinking" (empty) and the 10-row mastery list above the conversation.

### High: the content doesn't answer each person's first question

4. **The student home is a chat transcript [03].** Nothing shows *what to learn today*, *where I left off*, or *what's pending*. That information exists, but on other pages (Today, My journey).
5. **The teacher home is a chat with large empty space [08].** Classes, pending work, attendance and "who needs attention" live on other pages. Quick actions appear only as example sentences.
6. **The same thing is counted differently in two places [08 vs 09].** "Your class at a glance: 4 students" on the Assistant, but "6 students" on Classroom. The first counts students with lessons, the second the roster. Neither label says which.
7. **Some metrics read as failure when nothing is due [09].** "0% homework completion" and "0% average quiz score" show on a class whose homework was only just published.
8. **Technical text reaches parents [14]:**
   - "a misconception persisted after re-teaching: Adds numerators and adds denominators: persisted after 1 remediation(s)";
   - a week code ("2026-W49");
   - an ISO date ("2026-12-10");
   - a "1/2 topics understood / practised" tile that needs decoding.
   The wording comes from the backend's teacher-facing risk reasons.
9. **Developer status is shown to everyone in the dock [03, 08, 10]:** "Browser speech · basic rules only ⚠ no AI key configured: using basic rules", in red. It's useful to a developer and alarming to a student or parent.
10. **Jargon and empty panels:** "Bayesian knowledge tracing" and an empty "Guru's thinking" box on the student home [03]; "confirmed misconceptions", "alerts" and "heat map" on the teacher home [08].

### Medium: information architecture

11. **Nine sidebar items per role, with overlaps:**
    - *Student:* "My journey" vs "My progress"; "Guru" vs "Doubts" (two tutors); "Mind Lab" and "Speaking" are advanced.
    - *Teacher:* "Assistant", "Copilot" and "Teacher Studio" overlap; "Library" and "Evaluation" are admin or developer tools; "Classroom mode" and "Low-resource modes" are similar.
12. **The Classroom page is one long scroll [09].** Classes, stats, students, bulk add, attendance, material, homework, exams and interventions are all on one page, with no tabs or sections.
13. **There's no contextual navigation.** For example, a student row in Classroom doesn't open that student, and a lesson has no "practise this" link to Practice.

### Medium: accessibility (measured)

14. **Unlabelled inputs:** Classroom 20, Teacher Studio 12, Journey 6, Copilot 6.
15. **Text smaller than 12 px:** Journey 26 elements, Studio 25, Classroom 13.
16. **Touch targets under 32 px tall:** up to 36 per page (Classroom). The target should be ≥ 44 px on touch screens.
17. **Emoji- or icon-only buttons:** 8 on the sign-in screen, including the microphone orb, which has an aria-label but whose icon is an emoji. Clickable `div`s and SVG nodes can't be reached by keyboard. No visible focus style beyond the browser default.
18. **Colour alone carries meaning** in mastery bars and attendance chips.

### Lower: visual consistency and performance

19. **Palette:** indigo and purple instead of the brand's navy, green and gold; 120 hard-coded colours; serif headings next to a sans-serif logo wordmark.
20. **One 441 kB JavaScript bundle** (no code splitting). On 3G that's a slow first load. The logo is already compressed (98 kB).

### What works well (keep)

- **Sign-in [01, 02]:** voice first, language chips in native scripts, three clear role cards.
- **Language reach:** the voice dock is on every page, there's a 12-language picker, and 🔊 Listen buttons on parent content.
- **Teacher Classroom content [09]:** per-student explanations in plain words ("not enough evidence about Meera yet"), one-tap attendance, intervention flags.
- **Parent Overview structure [13, 14]:** summary first, weekly briefing, "Needs support → how to help at home", an evidence note.
- **No fake data:** every number on screen came from the seeded records.

---

## 4. Recommended design direction

**"Calm classroom":** light, readable surfaces; the brand's navy for structure; green only for growth or done; gold only for highlights or achievements; one serif-free type system that renders Devanagari well.

### Proposed design tokens

- **Navy:** `--navy-900` `#14306b` (sidebar, headings, primary buttons), `--navy-700`, `--navy-50`.
- **Green:** `--green-600` `#2e8b45` (progress, done), `--green-50`.
- **Gold:** `--gold-500` `#f2b134` (highlights, achievements; not for big areas), `--gold-50`.
- **Neutrals:** `--paper` `#f7f8fb`, `--ink` `#16213a`, `--muted` `#5b6478` (AA contrast on white).
- **Gentle "needs practice":** a warm amber note style instead of red for learning mistakes. Red is kept for real errors (failed save, network).
- **Type:** `"Noto Sans", "Noto Sans Devanagari", system-ui`.
  - Body 16 px, line-height 1.6; minimum 13 px for secondary text.
  - Headings in the same family at 600–700 weight (drop Georgia).
  - The fonts are **system-installed where available**. No web-font download unless approved, because of low bandwidth.
- **Spacing:** a 4 px scale; radius 10 px for cards, 999 px for chips; one shadow level.
- **Touch and focus:** controls ≥ 44 px tall on touch screens; a visible 2 px navy focus ring; `prefers-reduced-motion` respected.

---

## 5. Role-wise proposed improvements

Everything below uses existing routes and APIs.

### Student

- **A new home: "Aaj ka kaam / Today", composed from existing endpoints** (`/api/school/students/{id}/today`, `/api/core/students/{id}/journey`, `/api/guru/students/{id}/state`):
  - a greeting;
  - **Continue learning** (the current Guru topic and question);
  - **Due work** (homework and quizzes);
  - **Ask Bodhi**: a large, labelled voice button plus a text box;
  - 2–3 friendly progress chips (mastered, revise soon, next goal).
- **The Guru lesson becomes its own "Learn" screen.** The conversation is primary; mastery and "thinking" move into a collapsible "My progress" drawer.
  - Clear lanes: *Explanation* · *Your turn* · *Practice*.
  - Kind feedback copy ("Let's try another way", "You're getting closer") replaces red ✗.
- **Navigation: 9 → 5:** Home · Learn (Guru) · Homework & Practice (Today + Practice) · My progress (Journey + Progress) · More (Mind Lab, Speaking, Doubts, Modes). Nothing is removed; it's regrouped.
- **Phone layout:**
  - a bottom tab bar (5 items, icon + label);
  - the voice dock pinned above it, compact, with a big mic and a text field;
  - the "Listening / Thinking / Speaking" state shown clearly with text, not colour alone;
  - Stop and Replay as real buttons.
- **Dock status:** students see only the language and "Listening…". Provider and AI status move to a small teacher-only diagnostics line.

### Teacher

- **A new home:** "Today in your classes": class cards (students, today's attendance status, homework due or submitted, students needing attention). Below them, **"Needs your attention"** (from interventions and misconceptions, each with *why* and *what to do*) and **quick actions** (Take attendance · Add students · Add material · Give homework). The Assistant chat stays, beneath.
- **Class workspace:** Classroom keeps one page per class, split into **tabs**: Students · Attendance · Material · Homework & quizzes · Insights. Class-specific actions sit in the class header. Student rows open the existing student detail (Teacher Studio).
- **Insights:** one "Learning insights" area merging the Studio heat map and misconceptions with Copilot recommendations. Each insight shows *how many students*, *which concept*, *evidence count* and a *suggested next step* (existing data).
- **Navigation: 9 → 6:** Home · My classes · Insights · Assistant · Content & voice (Library, My voice) · More (Classroom mode, Low-resource modes, Evaluation).
- **Metric honesty:**
  - homework completion shows "—, nothing due yet" until something is due;
  - "4 students with lesson data" vs "6 enrolled" are labelled.

### Parent

- **Overview:** the child's name and class in the header.
  - Four plain tiles with explanations: "Understands 1 of 2 topics practised", "Attendance 100% (last 30 days)", "1 homework to do", "Unit test on 10 Dec".
  - Dates are formatted, and the week code is removed.
- **Briefing in plain language:** teacher-facing technical reasons are rewritten for parents ("Asha is still mixing up how to add fractions; the teacher may help her one-to-one").
  - This needs a **small backend copy change** in `core/family.py`, mapping risk reasons to parent wording. That is justified under the "must be understandable by a parent" requirement.
- **Navigation: 9 → 5:** Overview · Ask · Child's learning (Journey + Achievements + Report) · School (Attendance & homework + Teacher communication) · Settings.
- **Messages:** the existing preview → confirm → result flow, made visible (the recipient shown, the full text, "Sent ✓" or the error).

### All roles

- **Shared-device privacy:** "Switch user" clears in-memory conversation and page state, the session token and the voice transcript before the next person signs in. It's already partly done; to be verified with a test.

---

## 6. Components: reuse, improve, add

| Keep (reuse) | Improve | Add (small, shared) |
|---|---|---|
| `VoiceDock` + `useVoiceAgent` (behaviour unchanged) | `VoiceDock` layout on mobile, a clear state label, a teacher-only diagnostics line | `PageHeader` (title, one-line purpose, actions) |
| `useAction` (busy, error, no double submit) | `.stat` → a metric tile with an explanation line, and "—" for no data | `EmptyState` (message + one next action) |
| `Listen` buttons, `.chip`, `.card`, `.note` | Buttons: one primary, secondary, ghost and danger set with sizes; ≥ 44 px on touch | `Tabs` (Classroom), `BottomNav` (phone) |
| Modal pattern | Focus trap and Esc on modals; labelled form fields | `ProgressChip` (text + colour, never colour alone) |
| Sign-in screen | Sidebar: navy, grouped sections, fewer items | Design tokens in `styles.css :root` |

**No new dependencies are proposed:** no UI kit, no router, no icon library (inline SVG icons, ~10). Optional, with your approval: `React.lazy` code splitting for the secondary pages (no new package).

---

## 7. Implementation plan

Each step ends with the build, `npm test`, the backend suite and new screenshots at 360, 768 and 1366 px.

1. **Foundation:** design tokens and type, buttons, focus, touch targets; the mobile shell (pinned dock and bottom navigation); `PageHeader`, `EmptyState`, `Tabs`, `ProgressChip`. Low risk: visual only.
2. **Student:** the new Home, the Learn screen layout, kind feedback copy, 5-item navigation, the dock status line.
3. **Teacher:** the new Home (class cards, attention list, quick actions), Classroom tabs, merged insights entry, 6-item navigation, metric honesty.
4. **Parent:** the Overview header and tiles, plain-language briefing (with the backend copy mapping), 5-item navigation, message-flow clarity.
5. **Accessibility pass:** labels, focus traps, keyboard access for clickable rows, colour-independent states, reduced motion.
6. **Verification:** scripted workflows per role in the headless browser (sign in → key tasks), screenshots, console check, the existing test suites, plus Vitest tests for the new shared components and navigation maps. Then a UX report.

### Risks and mitigations

- **Voice navigation depends on page ids** (`VIEW_PAGE`, `PAGE_VIEW`, screen actions).
  - Keep every page id and voice view.
  - Regroup only in the menu, with old ids still reachable.
  - Add a test that every voice view maps to a page.
- **The Classroom page is large** (≈ 340 lines). Splitting it into tabs touches its state. Do it incrementally, keeping the existing handlers.
- **Fonts:** Noto may not be installed on every device. It falls back to the system font, so no network font is needed.
- **The parent wording change touches backend text** (`core/family.py` and the risk-reason mapping). It's copy only; tests are updated to the new wording.
- **Time:** steps 1–4 are the substance; step 5 can follow if time is short.

---

# Implementation results (all four approved steps)

**Approved decisions:** all four steps; the parent wording backend change; Noto Sans and Noto Sans Devanagari as web fonts. Design rules: [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md).

## Changes made, mapped to the problems above

| # | Problem | Change | Verified |
|---|---|---|---|
| 1 | Voice dock ~6,000 px down on phones | The phone shell keeps full height; the compact one-row dock is pinned above the bottom tabs; Home uses the Ask card | Screenshots at 320, 360 and 768 px; dock elements measured inside 360 px |
| 2 | 9 wrapped links on phones | A top bar with ☰ profile sheet, bottom tabs (4 + More sheet) | Flow f3: the More sheet opens Practice |
| 3 | Mastery above the lesson on phones | Conversation first; "What you know" after it; scrolls to the latest message | Screenshot r04 |
| 4 | Student home was a transcript | New **Home**: Ask Bodhi (voice + text), Continue learning (topic + current question), Work to do (friendly dates), progress chips | Flow f1: asking from Home opens Learn with the message |
| 5 | Teacher home was an empty chat | New **Home**: quick actions, class cards (attendance status, homework handed in, answers to check), "Needs your attention" with *what to do* and *why* | Flows f4 and f5: quick actions open the right Classroom tab |
| 6 | "4 students" vs "6 students" | Assistant tile now reads "students with lessons so far" | Code |
| 7 | "0%" when nothing is due | Classroom tiles: "0/6 homework handed in", average score "—, appears after the first answers are handed in" | Screenshot r07 |
| 8 | Teacher jargon reached parents | `core/family.parent_reasons` rewrites support reasons (briefing and overview); tiles explain themselves; friendly dates; week code removed | Backend tests; screenshot r10 |
| 9 | Developer status in the dock | Students and parents see "Speak or type in any language"; teachers keep the diagnostics line | Screenshots |
| 10 | Jargon and empty panels | "What you know · from your answers so far"; "How Guru read your answer" only appears when there is one | Code |
| 11 | 9 menu items with overlaps | 4–5 everyday items + More per role; all page ids kept | `ux.test.jsx` |
| 12 | One long Classroom scroll | Tabs: Students · Attendance · Homework & quizzes · Material · Insights (with counts); class actions in context | Flows f4 and f5 |
| 14–17 | Labels, small text, small targets, keyboard | Explicit labels on Classroom forms, plus a placeholder→name safety net; ≥ 44 px targets on touch; gold focus ring; Esc closes dialogs; keyboard-openable homework rows; `aria-pressed` attendance | Unlabelled inputs on core screens went from 20 to 0 |
| 18 | Colour alone | `ProgressChip` = icon + words; attendance "✓ present" | Component tests |
| 19 | Off-brand palette | Brand tokens (navy, green, gold, amber "try"); 19 hard-coded colours mapped to tokens; one font family | Screenshots |
| — | Found during verification | Developer text "Ingest a course … generator key" on the student Practice and Mastery map → a friendly empty state; tile labels invisible (white button text) → fixed; the font was lost with the old `:root` → restored on `body`; the dock Send button clipped at 360 px → fixed | Re-captured |

**Learning-mistake tone:** "Not yet", "Let's try another way", "You're getting closer" and "What may have happened" replace ✗ and "Not quite" in Practice, Today, Journey, Mind Lab and Offline practice. They use the amber "try" style, not red.

## Responsive report

| Width | Result |
|---|---|
| 320 px | No horizontal scroll; Home fits with bottom tabs |
| 360 px | Home, Learn, More sheet, parent Overview (2 tiles per row), profile sheet with language and speak-replies |
| 768 px | Phone shell with bottom tabs; Classroom tabs |
| 1366 px | Sidebar with More group; teacher Home; Classroom tabs; parent Overview |

## Accessibility report

**Addressed:**
- labels on all core form fields;
- focus ring;
- Esc for dialogs and sheets;
- arrow-key tabs;
- `aria-current` on nav;
- `aria-pressed` on toggles;
- `aria-live` voice state on Home;
- 44 px touch targets;
- reduced motion;
- status shown never by colour alone;
- AA-or-better text colours;
- the SVG mic replaces the emoji.

**Remaining:**
- small text and some unlabelled controls in **Teacher Studio (Insights)** and **Mind Lab** (not restructured in this phase);
- clickable SVG nodes in the mastery maps are not keyboard-reachable;
- the placeholder→label safety net is an interim measure for secondary panels.

## Functional verification (real app, headless Chrome, seeded classroom, keys off)

| Flow | Result |
|---|---|
| f1 Student asks from Home | Moves to Learn; the message is in the conversation |
| f2 Student opens Homework (bottom tab) | The real homework is listed |
| f3 Student: More sheet → Practice | Navigates, and the sheet closes |
| f4 Teacher: Add students → bulk enrol 2 | The roster went from 6 to 8 (saved) |
| f5 Teacher: Take attendance | Attendance tab with Save |
| f6 Parent sends a message from Messages | It appears in the history as "open" |
| f7 Switch user (phone) | Welcome screen; previous name not shown; token and session cleared |

**Console errors:** none on any captured screen or flow.

**Tests:**
- backend 378 passed (7 live tests skipped);
- frontend 23 passed (new: navigation integrity, shared components, label helper);
- production build passes.

**Not verified in this phase:** voice with a real microphone (unchanged logic, already verified earlier) and Gemini or Gnani audio (keys were off for the UI run).

## Remaining recommendations (separate phase)

1. Restructure **Teacher Studio** into the Insights pattern (who · why · what to do), and fix its small text.
2. **Code splitting** (`React.lazy`) for secondary pages. JavaScript is 470 kB; it was 441 kB before (+29 kB for the new pages).
3. Localise the remaining English-only interface labels; the home pages and voice already follow the student's language.
4. Keyboard access for the mastery-map SVG nodes.
5. A small browser end-to-end suite (Playwright) from the flows above, if a test dependency is acceptable.
