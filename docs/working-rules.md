# Working rules

The standing rules and decisions for anyone (person or AI session) working on doc-parser. They hold until the owner
changes them. Where a rule came from a phase, the phase is named; the design is
`docs/superpowers/specs/2026-11-30-doc-parser-design.md`.

## How work is done

- **One phase at a time.** Each phase gets a design (brainstorm, then a written design the owner approves), then a
  plan the owner approves, then the build. No code before the plan is approved.
- **No automated tests** unless the owner asks for them. Checks are scripts under `.superpowers/` (git-ignored) and
  replay runs at $0. The accuracy evaluation is a product feature and stays.
- **Save tokens and time.** Keep the focus on the AI engine, not on the demo page or any one document type; a newly
  mentioned example is one item in the list, not a new theme.
- **Python with `uv`** for everything (install, add, lock, run). FastAPI for the backend; Angular (latest major minus
  one, so 21 now) with Tailwind for the frontend; Postgres, with Neon for the cloud.
- **Branches.** Work happens on a branch per phase (`phase-N`). Merging is the owner's decision; so far each phase was
  squash-merged into `main` locally and the branch kept.
- **Commits** end with the line `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` when an AI session made
  them. The pre-commit hooks (secret scan, ruff, personal-string check) must pass; never skip them.
- **Push** only while the owner is in the session. Before the first push, check that GitHub push protection is on.

## Cost

- **Zero or near-zero running cost.** Free tiers only (Cloud Run, Neon free, Cloudflare Pages, GitHub Actions). Set
  max-instance caps and budget alerts, and call out anything that could cost money before doing it.
- The hosted demo may cost at most about $1 a month (phase 6: about $0.20 a month of image storage is accepted).
- **OpenAI**: the project has a $5 hard limit; the code's ledger refuses calls at $4.50. Each phase gets its own
  budget from the owner (phase 6: $0.05; it spent $0.00047). Never pass `--yes` past an approved budget. The ledger
  stood at $1.91464728 after phase 6.
- **Replay first.** Every AI answer is recorded and replayed, so nothing is paid for twice. A miss on replay is "AI
  unavailable", never a silent paid call.
- **Paid AI in the service** is off unless `DOCPARSER_PAID_AI=on`. The service stops at a ledger total
  (`DOCPARSER_SERVICE_CEILING_USD`). Do not run paid CLI commands and the paid service at the same time.

## Privacy and the public repo

- The repository is public. **Use made-up names only** for people, employers, banks, merchants and places. Never put
  a real person, a real issuer from a public complaint set, or a real merchant from a public receipt set into git,
  docs, logs, commits or samples.
- Name no real company in the repo, demo, commits or diagrams except the tools and services the project uses.
- `uv run python scripts/check_public.py --all` must stay clean. It also runs as a pre-commit hook.
- `.env` holds the OpenAI key: never print it, show it or commit it, and never copy it into an image.
- `~/.docparser/` holds a private word list and the real documents (`~/.docparser/real/`). Never copy either into the
  repo or an image. The local override may mount recordings, the OCR cache, drafts and the ledger, never `real/`.
- **Logs never carry document text**: logs and events hold allow-listed fields only, and exceptions are logged by
  type name.
- Neon and other cloud tools that delete or overwrite anything run only when the owner's own message asks for that
  action on that target.

## Engine decisions that still bind

- Code reads first; OCR and AI are used only where they are measured to help.
- A value is **green** only when values with the same evidence pattern were measured right with a one-sided 95%
  lower bound of at least 99% on at least 30 examples, plus a passing check or independent agreement. Yellow and grey
  never look like success. Custom questions, drafted schemas and AI-picked types are at most yellow.
- `config/rates.json` is tied to a fingerprint (versions, engine code hash, prompt text hash, schema content hashes).
  Changing any of them turns green off until the rates are rebuilt by replay (`docparser calibrate`).
- The default model is Google `gemini-4-hydrogen` (key: `GEME_API_KEY`) for text and vision, since 2026-12-13. OpenAI `gpt-6-luna` stays supported via `--model` / `DOCPARSER_MODEL`. Recordings and calibrated rates are per model: Gemini needs its own recordings and a `docparser calibrate` before any value turns green.
- No local Claude agent provider (dropped in phase 6).
- Prompt injection in documents must fail; the bank-statement sample carries one.

## Service decisions (phase 6)

- **One full backend image** with OCR and CPU-only PyTorch, for local use and the cloud. It is exactly the image
  Cloud Run will run.
- **Local Postgres** in Docker is the default; **Neon** is for the cloud. A worker needs Neon's direct URL; inline jobs
  (`DOCPARSER_INLINE_JOBS=on`, used on Cloud Run) work with the pooled URL.
- The frontend has **no image of its own**: locally the stock Node image runs the Angular dev server; in the cloud
  the built app goes to Cloudflare Pages.
- `docker compose up` is the one command. The repo's samples replay at $0 with no key.

## Live server decisions (phase 7)

- **Where:** the app at https://docparser.vectorlab.me (Cloudflare Pages project `doc-parser`); the API on Cloud Run
  `docparser-api` (us-east1, max 1 instance, 2 GiB) in the owner's existing project `gcp-share-507118`, because the
  billing account is at its 5-project limit. Every Google resource there is named `docparser-*` and labelled
  `app=doc-parser`; the $1 monthly budget alert counts that label. Neon project `doc-parser` (AWS us-east-1, free).
- **Public mode** (`DOCPARSER_PUBLIC=on`, cloud only): no uploads, own-file runs or approvals; 3 questions per request
  and 10 per run; 3 new AI runs per address per 5 minutes and 200 a day; addresses stored only as a salted HMAC.
- **Cloud OpenAI ledger:** in Neon, ceiling **$0.50** (owner, 2026-12-10). It does not see the local ledger, so local
  plus cloud must stay under $4.50; record the cloud figure in each phase's results.
- **Secrets** live in Secret Manager (`docparser-database-url`, `docparser-openai-api-key`, `docparser-ip-salt`) and
  are added through a pipe, never printed (`.superpowers/p7_put_secret.py`). No Google key exists: deploys use
  Workload Identity Federation, accepted only for this repository's `main`.
- **Deploys** run from `main` only: `deploy-api.yml` (backend paths) and `deploy-app.yml` (`web/`). Cloudflare work
  uses the `cf` CLI except the Pages upload, which needs `wrangler pages deploy`.

## Next phases

- **After phase 9** (no phase planned; the owner decides): candidates from the demo page's known limits are stripping a
  leading bullet from header-less item labels (both false greens), a receipt layout model or vision-first path for
  real printed receipts (CORD 34.6%), and asking Gemini for a second reading on values that stay yellow. A re-export
  of the demo's recorded runs (`scripts/export_demo.py`) follows any engine change the page shows.
