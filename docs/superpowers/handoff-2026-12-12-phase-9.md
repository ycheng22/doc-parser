# Hand-off: where doc-parser stands (2026-12-12, phase 9)

## Status

| Phase | State |
|---|---|
| 0–8 | Squash-merged to `main` and pushed; the live site runs phase 8 (`0d3615a`) |
| 9: demo page | **Built and checked locally. On branch `phase-9` (13 commits from `0d3615a`), not merged, not pushed** |

**First thing to do:** the owner decides whether to merge `phase-9` and push. Pushing `main` runs `deploy-app` (the
page and the app under `/app`); `deploy-api` does not need to run (no `src/` or `config/` change). After the deploy,
open https://docparser.vectorlab.me: the demo page should load with no `/api` request, the replay should autoplay
when scrolled to, "See it read" should switch tabs, and `/runs/<id>` links should redirect to `/app/runs/<id>`.
Check the preview image by pasting the link into a chat app.

## Phase 9 in one paragraph

The front page is now a demo built from recorded runs of the seven samples (`scripts/export_demo.py` →
`web/public/demo/`, 3.0 MB, engine hash `faa4e9ab6e4a`). It never calls the API. From the top: the claim and three
numbers, each linking to its results file. A step-by-step replay in one dark band: steps light up, values arrive with
plain-word margin notes, colours land at the end, and a click shows the value's evidence and checks. "Try to break
it": four planted documents with their decisive value read from the run. "How it's built": an archify diagram and
four design rules linking to the code. "How we know": the layer chart, the AI-on-every-page baseline, phase 5 to 8,
the green rule and false greens, gpt-6-luna against Gemini. Known limits, engineering notes. The app moved under
`/app`. README opens with a GIF; `og.png` and card tags. Results: `docs/results/phase-9-demo-page.md`.

## Budget

No spend this phase. Local OpenAI $2.2525 of $4.50; local Gemini $4.9747 of $5.50; cloud ledger $0.0001 of $0.50
(the export runs were replays, checked before and after).

## Open items

- **Merging and pushing** (owner's call), then a live check.
- **The two test false greens** (a leading `→` bullet in header-less receipt item labels; one line in
  `engines/tables.py` `_item_line`) — the page lists them under known limits.
- **A re-export** (`uv run python scripts/export_demo.py`) is needed after any engine change the page shows; the
  architecture SVG, if regenerated from `docs/media/architecture.archify.json`, needs the at-sign edit again for
  the public check.
- **Deferred minors** from the self-review: a failed demo JSON load errors the section instead of showing a message;
  `links.ts` points at `blob/main` with line numbers that drift with edits; at 390 px the layer chart scrolls with
  small axis text (the table under it is readable); `run.page.ts` was reflowed by Prettier (noisy diff).
- Earlier open items still stand: the six development values lost over phase 8 (none green), phase 8's deferred
  minors, and whether Gemini should get an escalation path or a calibration run.
