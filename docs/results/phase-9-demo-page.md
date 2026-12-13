# Phase 9: demo page

Date: 2026-12-12. Design: `docs/superpowers/specs/2026-12-12-demo-page-design.md`. Plan:
`docs/superpowers/plans/2026-12-12-phase-9-demo-page.md`.

**Done when: the public page is live.** The page is built and checked locally against the live API's recorded runs;
it goes live when this branch is merged and pushed (`deploy-app` publishes `web/`; no API change).

## What was built

- **Routes.** The demo page is the front page, `/`. The app moved under `/app` (`/app`, `/app/runs/:id`,
  `/app/schemas`, `/app/report`); the old links (`/runs/:id`, `/schemas`, `/report`) redirect there. The demo page
  never calls the API: it reads only static files.
- **Recorded runs.** `scripts/export_demo.py` starts each of the seven samples on the live API, waits for it, and
  saves the run, its document and its page images under `web/public/demo/`. It refuses a run that failed, reports an
  error, or carries a note about a failed or capped AI call; it strips internal fields (idempotency key, lease and
  retry times). Export: 2026-12-12 17:15 UTC, engine hash `faa4e9ab6e4a`. The cloud AI ledger did not move (the runs
  were replays). Counts match the phase 8 samples table.
- **Sizes.** `web/public/demo/` is 3.0 MB: page images as WebP (quality 80, at most 1200 px wide) and compact JSON
  (2.8 MB), plus the architecture diagram (200 KB, with its fonts embedded). The page's own code adds to the app
  bundle that already loads.
- **The page, top to bottom.** The claim and three numbers (2 of 1,012 green values wrong; 85–93% accuracy; $0.0003
  AI cost per document), each linking to its results file. A replay of a recorded run in one dark band: the engine's
  steps light up in order, each value arrives at the step that produced it with a margin note in plain words, and
  colours appear at the end; click a value for its evidence on the page, its checks and every reading. Tabs for four
  samples. "Try to break it": four planted documents (a prompt injection, a loan that does not add up, a receipt
  photo, a custom question), each card's decisive value and check read from the saved run, with "See it read" opening
  it in the replay. "How it's built": an archify architecture diagram and four design rules linking to the code.
  "How we know": the layer chart, the AI-on-every-page baseline, phase 5 to phase 8, the green rule with the false
  greens, gpt-6-luna against Gemini 4 Hydrogen. Known limits, engineering notes, and the way to the app and GitHub.
- **Numbers.** Every number on the page comes from `web/src/app/demo/numbers.ts` (each with its results-file link)
  or from the saved runs.
- **Sharing.** `og.png` (1200×630, the page's top) with Open Graph and Twitter card tags; `docs/media/demo.gif`
  (19 s, 960 px wide, 278 KB) at the top of the README.

## How it was checked

- Build passes; `scripts/check_public.py --all` clean.
- Screenshots at 1440 and 390 px wide of every section, read against the design; no sideways scroll at 390 (the
  diagram and the layer chart scroll inside their own boxes).
- No request to `/api` from the demo page (browser network log).
- The old links redirect; "See it read" adds the sample's tab, selects it and scrolls to the replay.
- Reduced motion: the replay shows its end state and does not play.
- The XML sample (no page image) shows its text paragraphs; the lease shows its four pages and both questions.
- Every margin note on the scanned pay stub was read against its run.

## Rulings made while building

- Page images as WebP and JSON compact: PNG came to 10.6 MB.
- The replay's time comes from each value's own path (a run's events time only "read" and "extract"); steps get equal
  beats, stretched for steps that bring many values.
- One dark band holds the replay (mockup B); autoplay starts at 30% in view, since on a phone the band is taller than
  the screen.
- The diagram sits full width above the design rules: side by side its labels were about 7 px.
- In the exported SVG, a third-party notice's npm package-at-version string is written with a space for the at
  sign: the public check reads it as an email address. A re-export needs the same edit.
- The archify source is kept at `docs/media/architecture.archify.json` so the diagram can be regenerated.

## Left for later

- The page is checked against a local build; after the merge, check it live at https://docparser.vectorlab.me.
- The recorded runs are a snapshot: a later engine change needs `uv run python scripts/export_demo.py` again.
