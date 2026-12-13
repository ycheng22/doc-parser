# Phase 9: the demo page, implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A front page at `/` on docparser.vectorlab.me that convinces an expert reader, alone, in about 90 seconds,
that doc-parser is a production-grade parser built by someone who knows engineering and applied AI.

**Architecture:** A new lazy-loaded demo page in the existing Angular app, built only from static files: saved runs
exported from the live service into `web/public/demo/`, and one TypeScript file of numbers with their sources. The
current app moves under `/app` unchanged; the run view is split so the demo reuses its document view and value
detail. The replay is computed from each value's own path.

**Tech stack:** Angular 21 (standalone components, signals), Tailwind 4, Python 3.12 with httpx and Pillow for the
export script (both already installed), archify for the architecture diagram, Playwright for the GIF.

**Spec:** `docs/superpowers/specs/2026-12-12-demo-page-design.md` (sections 5 and 6 are binding). Parent spec:
`docs/superpowers/specs/2026-11-30-doc-parser-design.md`.

## Global constraints

- No automated tests (owner's rule). Every task is verified by `npm run build` in `web/` and a look in a browser
  (Playwright screenshots at 1440 and 390 pixels wide where the task changes what is seen).
- `uv` for Python. `uv run ruff check` and `uv run ruff format --check` clean for any Python touched.
- Public repo, made-up names only; `uv run python scripts/check_public.py --all` clean before every commit.
- No paid AI. The export script only reads runs the live service replays from bundled recordings; it stops on a
  failure and never retries into paid AI. Cloud ledger must stay at $0.0001 (check `GET /api/health` before and
  after).
- No new running cost; no new services. The demo page makes no request to the API.
- No document text in logs (the samples are made up, but the export script prints names and counts only).
- Push only while the owner is in the session; merging is the owner's call.
- Copy: sentence case, one sentence per idea, no all-caps labels, no "→" appended to links, numbers only from
  `docs/results/`.
- Branch `phase-9` (already holds the design commits).

## Review focus

1. A sample with no page images (transactions XML, `media_type` not PDF or image): the document view shows its text
   blocks, and the replay still runs. Checked in Task 5 by opening that sample's run in `/app/runs/:id` and in the
   "break it" section link.
2. A value with no evidence box (unread, or a custom question answered from text): it appears in the ledger with its
   note and no box is drawn, no error. Checked in Task 5 on the receipt photo (tip unread) and the lease question.
3. `prefers-reduced-motion`: the replay shows the final state at once and never autoplays. Checked in Task 5 with
   Playwright's `emulateMedia({ reducedMotion: 'reduce' })`.
4. Phone width (390 px): stations wrap or scroll, the page sits above the ledger, nothing overflows horizontally.
   Checked in Tasks 5 and 6 with a full-page screenshot.
5. Old links (`/runs/:id`, `/report`, `/schemas`) still land on the right page under `/app`. Checked in Task 1.

---

### Task 1: Move the app under `/app`

**Files:**
- Create: `web/src/app/app-shell.ts` (the current header, banners and health polling, around a `<router-outlet />`)
- Modify: `web/src/app/app.ts` (root becomes a bare `<router-outlet />`), `web/src/app/app.routes.ts`,
  `web/src/app/run.page.ts`, `web/src/app/runs.page.ts`, `web/src/app/schemas.page.ts`, `web/src/app/report.page.ts`
  (every `routerLink` and `router.navigate` to app pages)

**Interfaces:**
- Produces: `AppShell` (selector `app-shell`), the route tree below, and the path prefix `/app` for every app link.

Routes:

```ts
export const routes: Routes = [
  { path: '', loadComponent: () => import('./demo/demo.page').then((m) => m.DemoPage), title: 'doc-parser' },
  {
    path: 'app',
    loadComponent: () => import('./app-shell').then((m) => m.AppShell),
    children: [
      { path: '', loadComponent: …RunsPage, title: 'Runs · doc-parser' },
      { path: 'runs/:id', loadComponent: …RunPage, title: 'Run · doc-parser' },
      { path: 'schemas', loadComponent: …SchemasPage, title: 'Document types · doc-parser' },
      { path: 'report', loadComponent: …ReportPage, title: 'Accuracy · doc-parser' },
    ],
  },
  { path: 'runs/:id', redirectTo: 'app/runs/:id' },
  { path: 'schemas', redirectTo: 'app/schemas' },
  { path: 'report', redirectTo: 'app/report' },
  { path: '**', redirectTo: '' },
];
```

- [ ] **Step 1:** Create `AppShell` by moving the template and class body of `App` (banners, header, `<main>`,
  health polling, `ngOnDestroy`) into it. The shell's links become `/app`, `/app/schemas`, `/app/report`; the brand
  link goes to `/` (the demo), and add a nav link "Demo" to `/`. `exact` matching applies to `/app`.
- [ ] **Step 2:** `App` keeps only `imports: [RouterOutlet]` and `template: '<router-outlet />'`.
- [ ] **Step 3:** Create a placeholder `web/src/app/demo/demo.page.ts` (`DemoPage`, a heading and a link to `/app`)
  so the route resolves; Task 5 replaces its body.
- [ ] **Step 4:** Update every app link: `routerLink="/"` to `/app`; `['/runs', id]` to `['/app/runs', id]` (in
  `runs.page.ts` lines 105, 175, 184 and `run.page.ts` lines 43, 246, 424); check `schemas.page.ts` and
  `report.page.ts` with `grep -n "routerLink\|navigate" web/src/app/*.ts`.
- [ ] **Step 5:** Check `web/public/_redirects` (or the Pages SPA setting) still sends every path to `index.html`;
  if a `_redirects` file exists, keep `/* /index.html 200`.
- [ ] **Step 6: Verify.** `npm run build` in `web/` passes. `npm start` (proxying `/api` to a local service is not
  needed for routing): open `/` (placeholder), `/app`, `/app/report`, and `/runs/x`, `/report`, `/schemas`; each old
  path lands under `/app`. The health banner and polling appear only under `/app` (no `/api/health` request on `/`,
  seen in the browser's network list).
- [ ] **Step 7: Commit** `feat: the app moves under /app`.

### Task 2: Split the run view into shared parts

**Files:**
- Create: `web/src/app/run-view/words.ts`, `web/src/app/run-view/document-view.ts`,
  `web/src/app/run-view/field-detail.ts`
- Modify: `web/src/app/run.page.ts`

**Interfaces:**
- Produces:
  - `words.ts`: `ALL_STEPS: string[]` (unchanged list), `RULE`, `TEXT`, `BOX: Record<Colour, string>`,
    `interface Box { page: number; x0: number; y0: number; x1: number; y1: number }`,
    `evidenceBoxes(f: FieldResult | null, blocks: Map<string, Block>): Box[]` (the body of today's `boxes` computed),
    `pathOf(f: FieldResult): { step: string; word: string; status: string; detail: string | null }[]` (today's
    `path()`), `stepWord(name: string): string`, `colourWord(c: Colour | null): string`,
    `reasonWord(r: string | null): string`.
  - `DocumentView` (selector `dp-document`): inputs `doc: SavedDocument | null`, `pageSrc: (page: number) => string`,
    `boxes: Box[]`, `marked: Set<string>`, `colour: Colour | null`, `empty: string` (message when there is no
    document). Renders today's left column: page images with boxes, or visible text blocks with marked ones outlined.
  - `FieldDetail` (selector `dp-field-detail`): inputs `field: FieldResult`, `blocks: Map<string, Block>`. Renders
    today's expanded detail: evidence, checks, every reading, path.
- Consumes: types from `api.service.ts`.

- [ ] **Step 1:** Move the constants and helpers into `words.ts`; `RunPage` imports them.
- [ ] **Step 2:** Create `DocumentView` and `FieldDetail` from the matching template blocks of `run.page.ts`
  (lines 92–120 and 163–204), keeping the same classes so the app looks the same.
- [ ] **Step 3:** `RunPage` uses `<dp-document>` with `[pageSrc]="pageSrc"` where `pageSrc = (p) =>
  this.api.pageUrl(this.run()!.file_id, p)`, and `<dp-field-detail>` for the selected field.
- [ ] **Step 4: Verify.** Build passes. Run a local service (`docker compose up` with the replay-only settings used
  in phase 8, or `uv run docparser serve` if that is how phase 6 runs it locally), open a sample run in `/app/runs/:id`,
  click two values: the boxes, evidence, checks and path look as they did before the split (compare with a
  screenshot taken on `main` before Step 1).
- [ ] **Step 5: Commit** `refactor: the run view's document and value detail are shared parts`.

### Task 3: Export the sample runs

**Files:**
- Create: `scripts/export_demo.py`, `web/public/demo/` (generated, committed)

**Interfaces:**
- Produces, under `web/public/demo/`:
  - `index.json`: `{ "exported_at": "<ISO date>", "engine": "<config/rates.json fingerprint.code>",
    "api": "<base URL used>", "samples": [{ "name", "title", "note", "media_type", "pages": n }] }` in
    `samples/samples.yaml` order.
  - `<name>/run.json`: the API's `GET /runs/{id}` body (a `Run`, with `file`).
  - `<name>/document.json`: the API's `GET /runs/{id}/document` body (a `SavedDocument`).
  - `<name>/pages/<n>.png` for PDF and image samples.
- CLI: `uv run python scripts/export_demo.py [--api URL] [--out web/public/demo]`; default API
  `https://docparser-api-958182037132.us-east1.run.app/api`.

- [ ] **Step 1:** Write the script with httpx (sync client, timeout 180 s). For each sample from `GET /samples`:
  `POST /samples/{name}/run` with an empty JSON body (an existing run is served without counting); on HTTP 429 wait
  the `Retry-After` seconds (or 100 s) and try again, for at most 15 minutes in all; poll `GET /runs/{id}` every 5 s
  until `state` is `done` or `failed`. Stop with a non-zero exit if a run is `failed`, has `result.error`, or any
  field's path has a step whose detail is "not recorded". Then save `run.json`, `document.json`, and the page images.
- [ ] **Step 2:** Re-encode any page PNG wider than 1400 px down to 1400 px wide with Pillow (optimize on); report
  total size. Before and after, print the health `ledger_usd`; stop if it changed.
- [ ] **Step 3: Run it** against the live API. Expected: 7 samples, `ledger_usd` unchanged at 0.0001, total under
  3 MB. Spot-check the counts in `run.json` against the phase 8 "Samples" table: pay stub 5 green 7 yellow;
  bank statement 5 green, 121 rows; scanned pay stub 11 yellow 1 unread; receipt photo 7 yellow 1 unread; loan
  5 yellow 4 red; XML 4 yellow; lease 11 yellow plus the question. A mismatch is recorded in the ledger as a ruling,
  not fixed here.
- [ ] **Step 4:** ruff check and format; public check.
- [ ] **Step 5: Commit** `feat: the sample runs exported for the demo page` (script and generated files).

### Task 4: The demo's data, replay and notes

**Files:**
- Create: `web/src/app/demo/demo-data.ts`, `web/src/app/demo/replay.ts`, `web/src/app/demo/notes.ts`,
  `web/src/app/demo/numbers.ts`

**Interfaces:**
- Produces:
  - `demo-data.ts`: `interface DemoIndex` (the `index.json` shape), `interface DemoSample { name: string; title:
    string; note: string; run: Run & { file?: { name: string } }; doc: SavedDocument; pageSrc: (p: number) =>
    string }`, and an injectable `DemoData` with `index(): Observable<DemoIndex>` and `sample(name: string):
    Observable<DemoSample>` (cached with `shareReplay(1)`), reading `/demo/...` with `HttpClient`.
  - `replay.ts`:
    - `STATIONS = [...ALL_STEPS, 'colour']`;
    - `ENGINE_STATION: Record<string, string> = { native: 'native', rules: 'rules', column_map: 'column_map',
      text_ai: 'ai_text', vision_ai: 'ai_vision' }`;
    - `stationOf(f: FieldResult): string`: the station of the engine of the first unrejected candidate whose value
      equals `f.value` (JSON comparison); `'checks'` when there is none (an unread value appears when checks settle);
    - `stationStates(run: RunResult): Record<string, 'used' | 'skipped'>`: a station is used if any field's path has
      that step `used` (`colour` and `checks` always used; `classify` used if `classification` is set);
    - `timeline(run: RunResult): { station: string; at: number }[]` and `REPLAY_MS`: equal beats of 1500 ms per used
      station, 400 ms per skipped one;
    - `visibleAt(f, t, timeline)` and `colourAt(f, t, timeline)`: a value is visible once its station's beat has
      started; its colour shows from the `checks` beat on (before that it is drawn neutral).
  - `notes.ts`: `noteFor(f: FieldResult, blocks: Map<string, Block>): { lead: string; body: string; tail: string }`
    built only from the field's own data, in C's voice. Templates, in priority:
    - a passing check: body "`<check detail>`, the check passes", and if `confidence` is set, tail "Right at least
      `<rate>`% of the time on `<support>` measured values. Green.";
    - a failing check: body "`<check detail>`", tail "Red: the document doesn't add up." (or the reason word);
    - engine `text_ai` or `vision_ai` with a quote: body "AI read it and quoted “`<quote, at most 60 chars>`”; code
      found the quote on the page.", tail from the colour (yellow: "Yellow: no check covers it.");
    - a rejected AI candidate: add "An AI reading was set aside: `<rejected_reason>`.";
    - engine `native`, `rules`, `column_map`: body "Read by `<stepWord>` from the page. No AI.";
    - no value: body "No engine found it.", tail "Not found." or the reason word.
    `lead` is the field's label. Notes never invent a number: every number in a note comes from the field.
  - `numbers.ts`: `interface Sourced { value: string; note: string; source: string }` (source = GitHub URL of the
    results file and section anchor), and a `NUMBERS` object with exactly these entries:

| Key | Value | Source |
|---|---|---|
| `greenWrong` | 2 of 1,012 (406 + 475 + 131) | phase-8-engine-gaps.md, Test set |
| `accuracy` | 85–93% (generated 90.2, hard 85.0, breadth 92.6) | phase-8-engine-gaps.md, Test set |
| `aiCost` | about $0.0003 per document (0.00027 / 0.00031 / 0.00029) | model-comparison.md, Results |
| `costShare` | 15–58% of an AI-on-every-page pass | phase-5-confidence.md, Against the AI baseline |
| `layers` | the "Layers on test" accuracy rows (plain, hard, phase 4 types × native, + rules, + OCR, + text AI, + vision) | phase-5-confidence.md, Layers on test |
| `baseline` | system 83.0 / 83.9 / 84.5%, baseline 99.0 / 97.9 / 96.8%, wrong shown as right 0 vs 2 / 11 / 12, cost share 58 / 15 / 49% | phase-5-confidence.md, Against the AI baseline |
| `phase5to8` | accuracy 84.5→90.2, 83.5→85.0, 84.8→92.6; green 514→1,012 | phase-8-engine-gaps.md, Test set |
| `falseGreens` | 0 of 406 (0.74%), 2 of 475 (1.32%), 0 of 131 (2.26%) upper bounds | phase-8-engine-gaps.md, Test set |
| `greenRule` | a check passed and the 95% lower bound ≥ 99% on ≥ 30 examples | phase-8-engine-gaps.md / spec |
| `gemini` | 33 vs 13 fields (p = 0.005); 90.2% vs 89.5% pooled; about 58× the cost | model-comparison.md |
| `cord` | 34.6% (type given), 0 green | phase-8-engine-gaps.md, Real set |

- [ ] **Step 1:** Write the four files. Confirm each number in the table against its results file while writing;
  a number that does not match is corrected from the file, and the ledger notes it.
- [ ] **Step 2: Verify.** Build passes. In the placeholder demo page, temporarily print, for the scanned pay stub,
  each field's `stationOf`, `noteFor(...).body` and the timeline; read them against the run: every note's numbers
  appear in the field's data. Remove the temporary output.
- [ ] **Step 3: Commit** `feat: the demo's data, replay timeline and margin notes`.

### Task 5: The top of the page and the replay

**Files:**
- Modify: `web/src/app/demo/demo.page.ts`
- Create: `web/src/app/demo/replay.view.ts` (selector `dp-replay`), `web/src/app/demo/demo.css` if Tailwind
  utilities are not enough; fonts linked in `web/src/index.html`

**Interfaces:**
- Consumes: `DemoData`, `replay.ts`, `noteFor`, `NUMBERS`, `DocumentView`, `FieldDetail`, `evidenceBoxes`.
- Produces: `ReplayView` with inputs `sample: DemoSample`, `autoplay: boolean`; outputs nothing.

Look (binding, from the spec's "Look"): page `#fbfcfd`, ink `#102031`, muted `#4d5c6b`, rule `#c9d3dd`, band
`#13283d`, unlit station `#1d3a56` (label `#7f97ad`), lit station `#e9f0f6` (label `#13283d`); value colours from the
app theme. IBM Plex Sans (page), IBM Plex Sans Condensed (station labels), Source Serif 4 (notes), all via Google
Fonts with `display=swap`; tabular figures. Reference mockup:
`.superpowers/brainstorm/1758-1797094231/content/directions.html`, option B.

- [ ] **Step 1: Header and top.** Demo header: "doc-parser" and links Watch it read, Break it, How it's built,
  Proof, Limits (in-page anchors), GitHub, Open the app (`/app`). Top: the claim "A document parser that tells you
  which of its values to trust." (owner may change copy), one supporting sentence, and the three numbers
  (`greenWrong`, `accuracy`, `aiCost`) in one bordered strip; each number links to its `source` and shows its
  `note` on hover and focus (a `title` plus a visible tooltip on focus).
- [ ] **Step 2: Replay view.** Inside the dark band: the row of stations (`STATIONS`, words from `stepWord`, plus
  "Colour"); used stations light in timeline order, skipped ones are struck through and dimmed with their reason as
  a tooltip. Below, two columns: `<dp-document>` showing boxes for every visible value (each box in its value's
  colour once coloured, neutral before), and the ledger: one row per visible value (dot, label, value, the station
  word), with the newest value's margin note under it in Source Serif 4. Tapping a row pins its note and expands
  `<dp-field-detail>` (styled for the dark band). Controls: back, play/pause, forward, restart (buttons with
  `aria-label`s); a time bar.
- [ ] **Step 3: Playback.** A signal `t` driven by `requestAnimationFrame` while playing; stops at `REPLAY_MS` and
  holds. Autoplay starts when the band is at least half in view (`IntersectionObserver`) and only once per sample.
  With `matchMedia('(prefers-reduced-motion: reduce)')` true, `t` starts at the end and never autoplays. Pausing when
  the tab is hidden.
- [ ] **Step 4: Tabs.** Above the band: pay stub, scanned pay stub, receipt photo, bank statement. The hero shows the
  scanned pay stub. Switching a tab resets `t` and plays. Under the band: "Recorded run, `<exported_at date>`, engine
  `<engine>`" and "Run it live" linking to `/app`.
- [ ] **Step 5: Phone.** Below 768 px the stations scroll sideways in one line, the document sits above the ledger,
  and the ledger rows wrap; nothing overflows the page width.
- [ ] **Step 6: Verify.** Build passes. With `npm start`, Playwright screenshots at 1440 and 390 wide: mid-replay
  (about 6 s after load) and at the end. Check Review focus 1 to 4: open the XML and lease samples in the replay by
  temporarily adding them to the tabs (then remove), emulate reduced motion, and confirm in the network list that no
  request goes to the API.
- [ ] **Step 7: Commit** `feat: the demo page's top and the replay`.

### Task 6: Break it, how it's built, proof, limits, engineering

**Files:**
- Modify: `web/src/app/demo/demo.page.ts` (or one component per section under `web/src/app/demo/` if the file passes
  about 400 lines)
- Create: `web/public/demo/architecture.svg` (archify export)

**Interfaces:**
- Consumes: `DemoData`, `NUMBERS`, `noteFor`.

- [ ] **Step 1: Break it.** Four cards in a light section: bank statement with a planted instruction (show that no
  field took the planted 0.00 and the statement totals' green), loan whose payment does not add up (the failing
  check's detail, red values), receipt photo (items read, the sum check passing), lease with a custom question (the
  answer, its quote, yellow). Each card: what was planted, what the engine did (one sentence plus the decisive value
  or check taken from the saved run), and "See it read" which switches the replay tab (adding that sample to the
  tabs) and scrolls to it. A one-line note under the cards: the XML export is read from its structure with no AI.
- [ ] **Step 2: How it's built.** Invoke the archify skill to make the architecture diagram: intake and classify;
  code readers (native text, rules, tables, column map); OCR; the AI engines (text AI with quotes, table fallback,
  vision crops) visually in focus; resolver and checks; colour from measured rates; recordings and ledgers beside
  the AI engines. Export it as SVG to `web/public/demo/architecture.svg` and show it in the dark band with the four
  design rules from spec 5.3, each linking to its code on GitHub (`src/docparser/...` paths). If archify cannot
  export SVG here, draw the same diagram as inline SVG and record the ruling.
- [ ] **Step 3: Proof.** Plain SVG charts, no chart library:
  - the layer chart: for each test set, accuracy as layers are added (`NUMBERS.layers`), with the phase 8 result as
    a final marker (`NUMBERS.phase5to8`), labelled with the phase each number is from;
  - against the AI-on-every-page baseline: a small table from `NUMBERS.baseline` and the sentence "A single AI pass
    reads more, and cannot tell you which of its values are wrong.";
  - phase 5 → phase 8 on the same test sets, and the green rule with the false-green table;
  - gpt-6-luna against Gemini 4 Hydrogen: accuracy against cost per document, with the one-line conclusion.
  Every number links to its source.
- [ ] **Step 4: Known limits.** CORD 34.6% and 0 green; the 2 false greens and their cause; what is next (the bullet
  strip, a receipt layout or vision-first path, a Gemini escalation for values that stay yellow).
- [ ] **Step 5: Engineering notes and end.** Replay-first recordings and the idempotency key; OpenAI and Gemini
  ledgers with caps; Cloud Run scaling to zero (at most 1 instance) with Neon free and Cloudflare Pages; the public
  limit of 3 AI runs per 5 minutes; CI and the public check; no document text in logs. Each links to code or a doc.
  Then "Open the app" and GitHub.
- [ ] **Step 6: Verify.** Build passes; full-page screenshots at 1440 and 390 wide read by eye against spec section
  5; every number checked against `numbers.ts`; no API request; public check clean.
- [ ] **Step 7: Commit** `feat: the demo page's proof, limits and engineering sections`.

### Task 7: GIF, preview image, docs

**Files:**
- Create: `docs/media/demo.gif`, `web/public/og.png`, `docs/results/phase-9-demo-page.md`
- Modify: `web/src/index.html` (title, description, Open Graph and Twitter card tags), `README.md`,
  `docs/working-rules.md` (phase 10 or "after phase 9" line), `docs/superpowers/specs/2026-11-30-doc-parser-design.md`
  (phase table: phase 9 as built)

- [ ] **Step 1: GIF.** With Playwright against `npm start` (or the deployed preview), record the demo page's replay
  of the scanned pay stub and a click on the net pay value, about 10 s at 1280×720; convert to GIF under 3 MB
  (ffmpeg if installed, otherwise Pillow from the frames). Save `docs/media/demo.gif`.
- [ ] **Step 2: Preview image.** A 1200×630 screenshot of the demo page's top: `web/public/og.png`. Add `og:title`,
  `og:description`, `og:image` (absolute URL on docparser.vectorlab.me), `twitter:card=summary_large_image`.
- [ ] **Step 3: Docs.** README: the GIF at the top and a link to the demo; the results doc for phase 9 (what was
  built, the routes, the export date and engine hash, sizes, the verification screenshots' findings, rulings);
  phase table and working rules updated.
- [ ] **Step 4: Verify.** Build passes; public check clean; README renders the GIF (open the file in VS Code preview).
- [ ] **Step 5: Commit** `docs: phase 9 GIF, preview image and results`.

### Final

- [ ] Whole-branch review (self-review unless the owner asks for a reviewer agent), deferred minors to the ledger.
- [ ] Hand-off document and the next-chat prompt; memory updated.
- [ ] The owner decides on merging; pushing `main` deploys the page through `deploy-app` (no API change, so
  `deploy-api` runs only if `src/` or `config/` changed).
