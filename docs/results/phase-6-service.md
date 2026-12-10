# Phase 6: the service

Date: 2026-12-10. Design: `docs/superpowers/specs/2026-12-10-phase-6-service-design.md`.

**Done when: a clone runs with one command. It does.** A fresh `git clone` with no `.env` and no override file ran
`docker compose up -d --build`; the API was healthy in 32 s (warm Docker build cache), and all seven bundled samples
ran end to end with their AI answers replayed at $0.

## What was built

- **API** (FastAPI, under `/api`): upload, runs, run events (also as server-sent events), the canonical document,
  page images, add a question, retry, bundled samples, schemas and drafts with approve, the evaluation report, health.
- **Worker and queue**: Postgres with `FOR UPDATE SKIP LOCKED`, a 5-minute lease renewed while running, `LISTEN/NOTIFY`
  plus a short poll. A step that raises is retried after 10 s and 60 s, then the run is `failed` with its error code.
  Rejected files and "AI unavailable" are results, not failures.
- **Resume**: two steps, `read` and `extract`. `read` saves the canonical document, keyed by the file and the engine
  code; a retry or a new question loads it and skips the read, and a parser or OCR change reads the file again. A new
  question is asked alongside the run's earlier ones. Running out of memory while reading is a retryable failure, not
  a damaged file.
- **Limits**: a request body is refused from its `Content-Length` before it is read: 25 MB for an upload (plus the
  form's headers), 1 MB for anything else. The run page follows a run live and falls back to checking every 2 s
  if the live connection drops.
- **Idempotency**: the same file with the same options, engine code and rates gives the existing run, unless the
  caller asks for a fresh one.
- **Logs and traces**: JSON lines with allow-listed fields only; an exception is logged by its type name. The events
  table is the trace (step, kind, time, cost, AI calls), drawn in the app as a strip of steps.
- **Docker**: one backend image for the API and the worker (OCR and CPU-only PyTorch included), Postgres 17, and the
  Angular dev server from the stock Node 22 image. No port is published except 127.0.0.1:8000 and 127.0.0.1:8080
  (both can be changed in `.env`).
- **App**: Angular 21 with Tailwind 4: runs (upload, samples, list), run (document left with evidence boxes, fields
  right with colour, measured rate, evidence and path), document types (registered and drafts), accuracy report.
- **Cloud-ready parts** for phase 7: saved documents, Postgres ledger and recordings stores, inline jobs
  (`DOCPARSER_INLINE_JOBS=on`, no worker), and samples with recordings inside the image.
- **Seven bundled samples** (made-up documents) with 17 recorded AI answers in `samples/`.

## Engine backlog

The rates fingerprint now holds a hash of the engine source files, the prompt text and each schema's contents, so
an edit that changes results turns green off until the rates are rebuilt. Two bugs were fixed: an XML export whose
sign attribute is not a direction (`type="POS"`) no longer drops its transaction table, and "UNKNOWN cites no line
means source none" now applies to yes/no fields only.

Rates were rebuilt by replay at $0 after each change. **Results did not move:**

| Check | Phase 5 | After phase 6 fixes |
|---|---|---|
| Rate levels / values counted | 250 / 17,477 | 250 / 17,477 |
| Test, cross-file and real-set results that differ | – | 0 of 1,740 |
| Frozen test set, green values wrong | 0 of 514 | 0 of 514 |

## Measurements

| What | Result |
|---|---|
| Backend image | 1.52 GB (CPU-only torch 2.15.0, docTR weights baked in) |
| Fresh clone to healthy API | 32 s with a warm build cache |
| Samples in the containers (Linux) | 0.5 to 2.1 s each; the scanned pay stub 10.2 s (OCR) |
| Resume | worker killed during `read`; after the lease ran out the run restarted `read` and finished |
| Logs | 0 of 12 words taken from a document found in 111 log lines and 37 events |
| Neon (free project, API on the owner's PC, us-east-2) | migrations on an empty database, 7 samples done in 1.0 to 12.1 s, `/api/runs` about 56 ms, `/api/health` about 100 ms; project deleted |

**Linux vision crops.** Recording keys hash the request, crop bytes included. pdfium renders the scanned sample's
crops with different bytes on Linux than on Windows, so four vision answers missed on replay in the container. They
were recorded once in the container (about $0.00002) and both sets ship in `samples/`; both platforms now replay with no
miss. OCR words did not differ. The scanned sample's colours still differ by platform (Windows shows one red, Linux
none), because the OCR boxes feed different crops.

**Neon.** The migration lock is now a transaction-level advisory lock inside one transaction, because a session lock
and its unlock can reach different server connections through Neon's pooler. The Postgres ledger and recordings
check passed through the pooled URL. A separate worker needs Neon's direct URL, since `LISTEN` does not pass through
the pooler; inline jobs do not need it.

## Spend

Ledger before the phase $1.91417928, after $1.91464728: **$0.00047** of the $0.05 phase budget: the lease sample's two questions
($0.00037), one paid question through the app ($0.00008) and the four Linux vision crops (about $0.00002).

## Left for later

- Cross-file checks in the service (the CLI keeps them).
- Phase 7, live server: Cloud Run, Neon, Cloudflare Pages, two GitHub Actions deploys, a per-IP limit.
- Phase 8: the demo page.
