# Pramāṇa Bodhi design system

**One rule:** design for the person using the screen. Use plain words, say what each number means, show each person's next step first, and treat a learning mistake as "not yet", not as a failure.

**Where it lives:**
- tokens: `frontend/src/styles.css` (the `:root` block);
- shared components: `frontend/src/components/ui.jsx`;
- accessibility helpers: `frontend/src/a11y.js`.

## Colour (semantic: use by meaning, never for decoration)

| Token | Value | Use for | Never for |
|---|---|---|---|
| `--navy-900` / `--navy-800` | `#102a5c` / `#14306b` | Navigation, headings, primary buttons (`--accent`), the student "Ask" card | Large decorative fills |
| `--navy-50` | `#e9eef8` | Selected tab or nav background, "info" chips | Text |
| `--green-700` / `--green-50` | `#22703a` / `#e6f4ea` | Progress, done, understood (`--good`) | Anything that isn't positive progress |
| `--gold-500` / `--gold-50` | `#f2b134` / `#fdf3dc` | The mic button, focus ring, achievements, the active-tab underline | Body text; big areas |
| `--try` / `--try-soft` | `#8a5300` / `#fff4e0` | A **learning** mistake ("Not yet", "Let's try another way") | Real errors |
| `--bad` / `--bad-soft` | `#b3372b` / `#fbe9e6` | Real errors: a failed save, the network, a refused action | Wrong answers in learning |
| `--paper`, `--surface-2`, `--card`, `--line` | `#f6f7fb`, `#eef1f7`, `#fff`, `#dfe4ee` | Page, inset areas, cards, borders | — |
| `--ink` / `--muted` | `#16213a` / `#545e73` | Text / secondary text (both ≥ 7:1 on white) | — |

**Colour never carries meaning alone.** Status chips (`ProgressChip`) always show an icon and words. Attendance buttons show "✓ present" and expose `aria-pressed`.

Mind Lab keeps its own dark analytical theme (`lab.css`) by design.

## Typography

**Font:** `Noto Sans` and `Noto Sans Devanagari`, loaded from Google Fonts with `display=swap`, so text appears at once in the system font. The fallback stack is `Segoe UI, system-ui, Roboto`. One family covers Latin and Devanagari and handles mixed Hinglish lines.

| Element | Size and weight |
|---|---|
| Body | 16 px, line-height 1.55 |
| Secondary text (`small`) | 13.5 px (nothing below 12 px on core screens) |
| `h1` | 26 px / 700 (22 px on phones) |
| `h3` | 15 px / 600 |
| Numbers in tiles | 24 px / 700 (20 px on phones) |

Headings and body use the same family (no serif). Labels are short; long Hindi labels wrap rather than truncate.

## Spacing, shape, elevation

- **Spacing:** a 4 px scale; card padding 18 px (14–16 px on phones); gaps between cards 14 px.
- **Shape:** radius 10 px for cards and inputs, 16 px for the Ask card and sheets, 999 px for chips.
- **Elevation:** one shadow level for cards (`0 1px 2px`), none on nested elements.

## Interaction

**Touch:** on coarse pointers, buttons, inputs, selects, chips and nav items are at least **44 px** tall (38 px for `.small`). Bottom tabs are 52 px.

**Focus:** a 3 px gold `:focus-visible` ring on everything.

**Motion:** subtle; everything is disabled under `prefers-reduced-motion`.

**Confirmation:**
- Outward or irreversible actions use the existing patterns: a voice read-back, then yes; buttons that show busy and ignore a double click (`useAction`); voice clicks on Publish/Send/Delete ask first.
- Esc closes the topmost dialog or sheet.

**Language:** the conversation follows the language spoken. Students and parents change it in the profile sheet on phones, or in the dock on desktop.

## Layout and navigation

- **Desktop (> 980 px):** a navy sidebar with the role's everyday items (4–5), then a collapsible **More** group, with the profile at the bottom. The voice dock is pinned under the content.
- **Phones and small tablets (≤ 980 px):**
  - a navy top bar: emblem, name, and ☰ for the profile sheet;
  - the content scrolls;
  - the compact one-row voice dock is pinned above the **bottom tabs** (4 items + More, which opens a sheet).
  - On the student Home the dock is hidden, because the "Ask Bodhi" card is the same control.

| Role | Everyday items | More |
|---|---|---|
| Student | Home · Learn · Homework · My progress | Practice · Mastery map · Mind Lab · Speaking · Doubts · Modes |
| Teacher | Home · My classes · Insights · Plans & reports · Assistant | My voice · Classroom mode · Low-resource modes · Library · Evaluation |
| Parent | Overview · Learning · Home learning · School · Messages | Ask Pramāṇa · Achievements · Child report · Profile & settings |

Every page id from before the redesign is kept, and voice navigation (`VIEW_PAGE`) maps onto it. `frontend/src/ux.test.jsx` checks this.

## Components (`components/ui.jsx`)

| Component | Purpose |
|---|---|
| `Icon` | 20 inline SVG icons (no icon library), `aria-hidden` unless titled |
| `PageHeader` | Title + one plain sentence of purpose + page actions |
| `EmptyState` | What to do next, instead of "No data found" (an icon, a title, one sentence, optionally one action) |
| `Tabs` | `role=tablist`; arrow keys move between tabs; `aria-selected` |
| `ProgressChip` | `good` / `try` / `info` / `gold`: icon + words, never colour alone |
| `Metric` | A number with its label and an explanation; shows "—" and why, never a misleading 0 |
| `niceDate` | `2026-12-10` → "Thu, 10 Dec" |

Existing patterns that stay: `VoiceDock` + `useVoiceAgent` (voice behaviour unchanged), `useAction` (busy, error, no double submit), `Listen` buttons, `.card`, `.note`, `.chip`, and the modal backdrop.

## Writing

**For students:**
- "Not yet", "Let's try another way", "You're getting closer", "What may have happened".
- Never "Wrong" or ✗ for a learning mistake.

**For parents:**
- Explain every number ("1 of 2 topics understood · of the topics practised with Guru").
- No week codes or ISO dates.
- No teacher diagnostics: support reasons are rewritten by `core/family.parent_reasons`.

**For teachers:**
- Precise, and still plain. Each insight says *who*, *why* (the evidence) and *what to do*.
