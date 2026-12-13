# Phase 9: the demo page

Status: design, for the owner's approval. Phase 9 of `2026-11-30-doc-parser-design.md` (section 9, "Demo page").

## 1. Intent

doc-parser is a portfolio project. The demo page is what someone opens from a link the owner sent ahead: in a CV, an
email or a message to a recruiter. The owner is not there to explain it.

The reader already knows document parsing. In about 90 seconds they should come away believing three things:

1. This is built like a production document parsing system, not a prompt wrapped in a page.
2. Its owner knows software engineering: contracts, replayable runs, budgets, CI, near-zero hosting cost.
3. Its owner knows applied AI: code first and AI second, every AI value backed by a quote that code checks, confidence
   that is measured rather than claimed, two providers compared on accuracy and cost.

The owner's words: "assume the visitor knows the doc parsing system, show to them that this project meet the production
level document parsing system, also show off my sde and ai knowledge into a real complicated real use case, the ui
should be more modern, with diagram and gif if helpful, the page flow should be very easy for new user to go through".

## 2. Goals, non-goals, anti-goals

Goals:
- One scrolling page, in a fixed order, with a top bar that jumps to each part (the owner picked "A with C's replay").
- The point is made at the top: the claim, three numbers, and a replay of a real run that starts by itself.
- A step-by-step replay of real recorded runs: the engine's steps light up in order and values appear on the page as
  they are read.
- Every number on the page links to the results file it came from.
- A "known limits" panel that states where it still fails (owner's call).
- It works on a phone.
- The working app stays, one click away.

Non-goals:
- New engine work, new samples or new recordings. The page shows what phase 8 measured.
- Upload or custom questions on the demo page itself. Those stay in the app (`/app`).
- Analytics, cookies or sign-in.

Anti-goals (a failure even if everything renders):
- Marketing copy: adjectives instead of numbers, or a claim the results files do not back.
- Paragraphs. One sentence per idea; detail goes behind a link.
- Any call to a paid AI, or any new running cost.
- A first screen that waits on the API (the service sleeps when idle and allows 3 new AI runs per address every 5
  minutes).
- Breaking the working app or its links.
- Any real company, person or document. Made-up names only; `scripts/check_public.py --all` stays clean.

## 3. Constraints

- Angular 21 and Tailwind 4, in the existing `web/` app; Cloudflare Pages at https://docparser.vectorlab.me through
  the existing `deploy-app` workflow.
- $0: no new services. The demo's data are static files served with the site.
- No automated tests (owner's rule). Verification is a build, the public check, and screenshots at desktop and phone
  widths.
- The focus is the AI engine; the page is how it is shown, not a product in itself.

## 4. Approaches

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | A new front page at `/` in the existing Angular app, built from saved runs exported as static files | One app and one deploy. No backend calls, so it opens instantly while the service sleeps. Reuses the run view. Costs a split of `run.page.ts` into parts, and the page loads Angular. |
| B | A separate plain HTML page at `/`, with the Angular app under `/app` | Fastest first load, free design. But the document and evidence view is built twice and kept in step, there is a second build, and it leaves the stack the spec names. |
| C | The replay calls the live service | Always current, but a visitor meets the service's wake-up wait and its rate limit, with a small cost risk. Dropped. |

The owner picked A.

## 5. The page, top to bottom

Text sketch (desktop; on a phone each row stacks, the document above its values):

```
doc-parser          Watch · Break it · How · Proof · Limits · GitHub · Open the app
──────────────────────────────────────────────────────────────────────────────
Every value says how sure it is, where it came from, and why.
[2 of 1,012 green values wrong]   [85–93% accuracy]   [$0.0003 AI cost per document]
┌ replay of the scanned pay stub, playing by itself ┐
──────────────────────────────────────────────────────────────────────────────
1 WATCH IT READ    [pay stub] [scan] [receipt photo] [statement]
  classify ─ native ─ OCR ─ rules ─ tables ─ AI text ─ AI vision ─ checks ─ colour   ◀ ❚❚ ▶
  ┌ page image, boxes light up ┐   ● net pay 2,772.51   rules → checks
──────────────────────────────────────────────────────────────────────────────
2 TRY TO BREAK IT   planted instruction · bad math · phone photo · custom question
3 HOW IT'S BUILT    architecture diagram, AI engine in focus, four design rules
4 HOW WE KNOW       layers · vs AI-on-every-page · phase 5→8 · the green rule · gpt-6-luna vs Gemini
5 KNOWN LIMITS      real receipts 34.6% · 2 false greens · what's next
6 ENGINEERING       replay-first · budgets · $0 hosting · CI · privacy        [Open the app]
```

### 5.0 Top

- The claim: "Every value says how sure it is, where it came from, and why."
- Three numbers. Each is a link to its source and has a one-line hover/tap note:
  - green values wrong on the frozen test sets: 2 of 1,012 (406 + 475 + 131, phase 8);
  - accuracy on the three test sets: 85–93% (90.2 / 85.0 / 92.6%, phase 8);
  - AI cost per document: about $0.0003 with gpt-6-luna (`model-comparison.md`), 15–58% of an AI-on-every-page
    pass on the same documents (phase 5).
- The replay of the scanned pay stub, auto-playing, muted look, no controls until hovered or tapped.
- Links: GitHub, Open the app.

### 5.1 Watch it read

- Tabs for four samples: pay stub, scanned pay stub, receipt photo, bank statement.
- The engine's steps as a row (the run view's `ALL_STEPS`, plus "colour" at the end). Each step lights up in turn;
  a step the run skipped is dimmed and says why in a tooltip.
- Left: the page image. As a step finishes, the boxes of the values it produced light up on the page.
- Right: the values. A value appears when the step that produced it finishes; its colour is set at "checks" and
  "colour". Tapping a value shows its evidence, its path and its checks, as the app's run view does today.
- Controls: back a step, pause/play, forward a step, restart. Autoplay begins when the section scrolls into view and
  stops at the end, holding the final state. With `prefers-reduced-motion` it shows the final state at once.
- A label under it: "Recorded run, <date>, engine <code hash>", and "Run it live" (opens that sample in `/app`).
- The run's events record only two coarse steps (read, extract), so the replay is built from each value's own
  path: a value appears at the station of the engine whose reading was kept. Stations get equal time (skipped ones a
  short beat), about 12 to 15 seconds in all.

### 5.2 Try to break it

Four cards, each "what was planted → what the engine did", with the decisive value or check shown from the run and a
link to open that run in the replay above (scrolling up and switching tab):
- Bank statement with a planted instruction to the AI: no field took the planted 0.00.
- Loan whose payment does not add up: the recomputed payment fails its check, so those values are red.
- Receipt phone photo: OCR, items read without a header row, the total checked against the items.
- Lease with a custom question: answered from quoted lines, and never shown green.

The transactions XML sample appears as a one-line note in 5.3 ("structured files skip the AI entirely").

### 5.3 How it's built

- One architecture diagram made with archify and exported as SVG. Left to right: intake and classify; code readers
  (native text, rules, tables, column map); OCR; the AI engines (text with quotes, table fallback, vision crops); the
  resolver and checks; the colour from measured rates. The AI engine part is visually the focus.
- Four design rules, one sentence each, each linking to the code:
  1. Code reads first; AI only where code could not.
  2. AI proposes, code verifies: every AI value cites a quote that must be on the page.
  3. Green is measured: a check passed, and the measured rate's 95% lower bound is at least 99% on at least 30
     examples.
  4. Every AI call is recorded and replayable; spend is capped by a ledger.

### 5.4 How we know

- The layer comparison (spec 8): accuracy as each layer is added on the test sets (native, then rules, OCR, text AI and
  vision added in turn, phase 5's "Layers on test" table), with phase 8's result as the last step.
- Against the AI-on-every-page baseline, on the same documents (phase 5's "Against the AI baseline"): the baseline is
  more accurate (97–99% against 83–84%), but it presented 2, 11 and 12 wrong values as right, where the system showed
  none green; and the system's AI cost is 15–58% of the baseline's. The page states this plainly: a single AI pass
  reads more, and cannot tell you which of its values are wrong. The baseline was not rerun after phase 8; the page
  says which phase each number is from.
- The results files give accuracy per phase on different document sets, so the page does not draw one phase 0→8
  line; it shows phase 5 → phase 8 on the same test sets (green values 514 → 1,012).
- The green rule, stated as built, with the false-green table from phase 8 (counts and 95% upper bounds).
- The two-provider comparison: gpt-6-luna against Gemini 4 Hydrogen on 300 test documents, as a small accuracy-versus-
  cost chart or table: Gemini right on 33 fields gpt-6-luna missed and 13 the other way (p = 0.005), 90.2% against
  89.5% pooled, about 58 times the cost per document. The conclusion in one line: "Gemini is a little better and far
  dearer; gpt-6-luna stays the default."

### 5.5 Known limits (owner's call: include)

- Real receipts (CORD) read at 34.6%, none green: printed receipts from the real world are the weakest case.
- 2 false greens on the hard test set: header-less receipt items kept a leading "→" bullet; every amount was right.
- What is next, one line each: the bullet strip; a receipt layout model or vision-first path for real receipts;
  a Gemini escalation for values that stay yellow.

### 5.6 Engineering notes, and the end

Short items, each linking to the code or a doc: replay-first recordings and the idempotency key; OpenAI and Gemini
ledgers with caps; Cloud Run that scales to zero with Neon free and Cloudflare Pages; CI and the public check; no
document text in logs. Then "Open the app" and GitHub.

## 6. How it is put together

### Routes

- `/` is the demo page (a new standalone component, lazy loaded like the others).
- The current app moves under `/app`: `/app` (runs and samples), `/app/runs/:id`, `/app/schemas`, `/app/report`.
- The old paths redirect: `/runs/:id` to `/app/runs/:id`, `/schemas` to `/app/schemas`, `/report` to `/app/report`.
- The demo page has its own header (section links); the app keeps its header and status banners, which the demo
  page does not show (it never calls the API).

### The saved runs

- A script, `scripts/export_demo.py`, writes `web/public/demo/`:
  - `index.json`: the samples shown, their titles and notes, the export date, and the engine code hash;
  - per sample, `<name>/run.json` (the API's `Run` with result and events), `<name>/document.json` (the API's
    document view) and `<name>/pages/<n>.png`.
- It reads from a running service: by default the live API (Linux OCR, real production runs), or a local one with
  `--api`. It starts each sample through `POST /samples/{name}/run` (an existing run is served without counting
  against the limit) and polls until done. A sample that fails or comes back with "not recorded" stops the script;
  it never retries into paid AI.
- The files are committed. Target size: under 3 MB in all; pages are re-encoded to a sensible width if larger.
- The demo uses the same TypeScript types as the app (`Run`, `SavedDocument`), so the run view parts work on both.

### Shared parts

`run.page.ts` (433 lines) is split so the demo and the app share: the page image with value boxes, the value list
with colour and path, and the value detail (evidence, path, checks). The app's run page then composes these parts and
looks as it does today.

### Numbers and their sources

One TypeScript file holds every number the page shows, each with its source (a results file path and section anchor
on GitHub). The page reads only from it and from the saved runs, so a number can be checked in one place.

### Look

The owner picked **"the inspection line" (mockup B) with the margin notes of mockup C**. The mockup is kept in
`.superpowers/brainstorm/1758-1797094231/content/directions.html` (git-ignored).

- Layout: a light top with the claim on the left and the three numbers in one bordered strip on the right; under it a
  dark band holding the replay: the engine's steps as a row of stations that light up left to right (skipped ones
  struck through and dimmed), then the page on the left and the list of values on the right.
- Margin notes (from C): each value has a short note in plain sentences, such as "the scan garbled the date; AI read it
  and quoted the line, code found the quote. Yellow: no check covers it." or "3,412.00 − 639.49 = 2,772.51, the check
  passes and this pattern is right 99%+ of the time. Green." During the replay the note of the value just read shows
  beside it; tapping a value pins its note. Notes are built from the run's own path, evidence and checks by
  templates in code, never written by hand, so they cannot say more than the run did.
- Colour tokens: page `#fbfcfd`, ink `#102031`, muted `#4d5c6b`, rule `#c9d3dd`, band `#13283d`, unlit station
  `#1d3a56`, lit station `#e9f0f6`; value colours stay the app's (`ok #1e7b4f`, `doubt #a86b0c`, `bad #b4372f`,
  `none #6e7a86`). The same dark band is used again for the architecture section; the other sections are light.
- Type: IBM Plex Sans for the page, IBM Plex Sans Condensed for station labels, Source Serif 4 for the margin notes.
  Tabular figures for every number. Self-hosted or Google Fonts with `display=swap`.
- Motion: only the replay moves on its own. Elsewhere motion answers a tap (pinning a note, switching a tab). All of
  it respects `prefers-reduced-motion`.
- The app under `/app` keeps its current look.

### The GIF

A GIF of the live app opening a sample and clicking a value, recorded with Playwright at desktop size, about 10
seconds, under 3 MB: `docs/media/demo.gif`, used in the README. A still from it is the page's Open Graph image
(`web/public/og.png`) so the link shows a preview when pasted in an email or chat.

## 7. Left to the builder

- Exact copy within the one-sentence rule, chart library or plain SVG (prefer plain SVG or a very small library),
  the replay's timing curve, card styles, and breakpoints.
- Any number not in `docs/results/` is left out, not estimated.

## 8. Before building

Done: the owner saw three directions as mockups and picked B with C's margin notes (see "Look"). Next is the plan.

## 9. Verification

- `npm run build` in `web/` with no errors; the app's existing pages still work under `/app`, and the old links
  redirect.
- `scripts/check_public.py --all` clean; ruff for the export script.
- Screenshots of the whole page at 1440 and 390 pixels wide, read by eye; the replay checked playing, paused and with
  reduced motion.
- After the deploy (owner's merge), the page opens with the API asleep and no network calls to the API.
