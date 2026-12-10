# Phase 6, the service: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** wrap the engine in a FastAPI service with a Postgres queue, a worker, logs and traces, Docker Compose and a
local Angular app, so a fresh clone runs with `docker compose up`; carry the phase 5 engine backlog.

**Architecture:** one backend image (FastAPI API and worker, OCR and CPU-only PyTorch included) that is exactly the
image Cloud Run will run in phase 7; Postgres in Docker as database and job queue; the Angular app runs from the stock
Node image. A run has two steps, *read* (saves the canonical document) and *extract*; events are the trace.

**Tech stack:** Python 3.12, uv, FastAPI, uvicorn, psycopg 3 with psycopg_pool, Postgres 17, Docker Compose,
Angular 21, Tailwind 4.3, Node 22.

**Spec:** `docs/superpowers/specs/2026-12-10-phase-6-service-design.md` (parent:
`docs/superpowers/specs/2026-11-30-doc-parser-design.md`). Read both before starting.

## Global Constraints

- **No automated tests** (owner's rule). Verify with check scripts in `.superpowers/` (git-ignored) and replay runs at
  $0. Where a step says "check", write or run a script there; never add a `tests/` folder.
- `uv` for every Python command (`uv add`, `uv run`); never pip.
- New OpenAI spend in this phase at most **$0.05**. Never pass `--yes` beyond it. Ledger at start: $1.9142; cap $4.50.
  The service's ceiling for this phase: `DOCPARSER_SERVICE_CEILING_USD=1.9642`.
- `.env` holds the OpenAI key: never print, cat, copy into an image, or commit it.
- `~/.docparser/real/` and `~/.docparser/private_words.txt` never go into the repo, an image or a mounted volume of
  the stack.
- Logs, events, error codes and traces never carry document text.
- Public repo: made-up names only; never name a CFPB issuer, CORD merchant or real person. `uv run python
  scripts/check_public.py --all` stays clean before every commit.
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Work on branch `phase-6`. Do
  not push. Do not merge.
- Angular **21** (not 22), Tailwind **4.3.x**, Node 22 image `node:22-alpine`, Postgres image `postgres:17-alpine`.
- Ports bind to `127.0.0.1` only: app 8080, API 8000, Postgres 5432.
- After Task 3, no file inside the engine code hash (Task 3's list) changes except in Task 4, which rebuilds rates.

## Review Focus

1. **A replay miss with paid AI off** must mark AI unavailable and never call OpenAI: the ledger file does not change.
   Check owned by Task 6.
2. **An exception that carries document text** (a pydantic `ValidationError` echoes its input; a parser error may
   quote a line) must not reach logs, events or `runs.error`. Check owned by Task 5.
3. **The same file uploaded twice at once** gives one run (unique idempotency key, `INSERT … ON CONFLICT`), not two.
   Check owned by Task 6.
4. **A file intake rejects** (an empty file, a renamed `.exe`, an oversize PDF) ends as a `done` run with the rejected
   result shown, not `failed` and not retried. Check owned by Task 6.
5. **A worker killed in the middle of OCR** leaves a run whose lease expires and is resumed by the next worker, with
   no duplicate result and a visible second `started` event. Check owned by Task 11.

---

### Task 1: Split the pipeline into read and extract

**Files:**
- Modify: `src/docparser/pipeline.py` (`parse_document`, lines 141 onward)
- Check: `.superpowers/p6_split_check.py`

**Interfaces:**
- Produces:
  - `read_document(path: Path, *, ocr: bool = True) -> CanonicalDocument`: intake plus parse; raises `Rejected`
    as `inspect`/`parse` do, and wraps any other exception as
    `Rejected(Reason.corrupt, "the file is damaged or too complex to read")`, so the message never carries text.
  - `extract(document: CanonicalDocument, path: Path, schema: DocSchema | None, *, engines, ocr, ai, registry,
    questions, rates, thresholds, started: float | None = None) -> RunResult`: everything `parse_document` does
    after parsing (same keyword names and defaults as `parse_document`). `path` is the original file, still needed
    for vision crops. `started` is `time.perf_counter()` from before the read; `None` means "now".
  - `parse_document(...)` unchanged in signature and results: `read_document` then `extract`, turning `Rejected`
    into `_rejected(...)` as today.

- [ ] **Step 1: Make the split.** Move the body, keep the docstring on `parse_document`, and give the two new
  functions one-line docstrings. No behaviour change.
- [ ] **Step 2: Check identical results.** Replay the three phase 5 test runs and one calibration run with the same
  options as their report headers (`runs/p5-fix-test-*/report.json`, `runs/p5-fix-cal-hard/report.json`), into
  `runs/p6-split-*`. `p6_split_check.py` compares each `results.jsonl` with the `p5-fix-*` one, ignoring `ms` and
  `run_id`. Expected: 0 differences; ledger unchanged.
- [ ] **Step 3: Commit** `refactor: split parse_document into read_document and extract`.

### Task 2: Engine-side hooks for the service's stores

**Files:**
- Modify: `src/docparser/ai/recording.py`
- Check: `.superpowers/p6_store_check.py`

**Interfaces:**
- Produces:
  - `class RecordingStore(Protocol)`: `read(key: str) -> dict | None`, `write(key: str, saved: dict) -> None`.
  - `class FileRecordings`: `__init__(self, folder: Path, fallbacks: list[Path] = [])`. Reads the first folder that
    has `key[:2]/key.json`, writes only to `folder`.
  - `RecordingProvider.__init__(self, inner: Provider | None, folder: Path | None = None, store: RecordingStore |
    None = None)`: `store` wins; otherwise `FileRecordings(folder or home()/"recordings")`. `has()` and `complete()`
    go through the store. Recorded JSON shape unchanged.
  - `RecordingProvider.used: set[str]`: keys read or written during its life (Task 8 copies them into the samples).
  - The ledger needs no change: the service passes `Ledger(cap=...)` and its own Postgres ledger with the same
    `reserve`/`settle`/`spent` methods (Task 5).

- [ ] **Step 1: Implement the store interface.**
- [ ] **Step 2: Check** with a replay of `runs/p5-fix-cal-hard`'s options into `runs/p6-store-cal-hard`: results
  equal to Task 1's run, and `len(provider.used)` equals the run's `ai_calls` total for distinct requests.
- [ ] **Step 3: Commit** `feat: recording store interface with read fallbacks`.

### Task 3: Rates fingerprint covers engine code, schema contents and prompt text

**Files:**
- Modify: `src/docparser/confidence/rates.py` (`fingerprint`, `merge_fingerprints`, `differences`)
- Modify: `config/rates.json` (rebuilt)
- Check: `.superpowers/p6_fingerprint_check.py`

**Interfaces:**
- Produces:
  - `ENGINE_CODE: tuple[str, ...]`: paths under `src/docparser/` whose source is hashed: `parsers/`, `ocr/`,
    `intake/`, `classify/`, `engines/`, `resolve/`, `checks/`, `confidence/`, `registry/`, `contracts/`, `pdfium.py`,
    `pipeline.py`, `privacy.py`, `ai/types.py`, `ai/runtime.py`, `ai/openai_provider.py`, `ai/prices.py`. Not
    hashed: `ai/recording.py`, `ai/ledger.py`, `cli.py`, `evaluation/`, `generator/`, `realset/`, `baseline/`,
    `service/`.
  - `code_hash() -> str`: the first 12 hex characters of SHA-256 over each hashed `.py` file's relative path and
    bytes, in sorted path order. Line endings are normalised to `\n` first, so Windows and Linux agree.
  - `fingerprint(...)` adds `"code": code_hash()`, `"prompts": <12-hex hash of every prompts/*.md, path and
    normalised text>`, and for each schema key `schema_sha:<id>` -> 12-hex hash of the schema file's normalised text.
  - `merge_fingerprints` and `differences` treat `schema_sha:<id>` exactly as they treat `schema:<id>` (only shared
    schemas must agree).

- [ ] **Step 1: Implement the hashes.**
- [ ] **Step 2: Check** the old `config/rates.json` now gives `rates_fingerprint_differs` on one replayed sample
  (rates are off, as they should be), and `code_hash()` is the same from `uv run` on Windows and inside
  `python:3.12-slim` with the repo mounted read-only (`docker run --rm -v …:/r:ro -w /r python:3.12-slim python -c …`).
- [ ] **Step 3: Rebuild the rates by replay.** Replay the six calibration runs listed in `config/rates.json` `runs`
  with their headers' options into `runs/p6-cal-<corpus>` (`--rates none`), then `uv run docparser calibrate
  runs/p6-cal-*`. Expected: pattern levels and counts identical to the current file; only the fingerprint changes.
- [ ] **Step 4: Check the test numbers did not move.** Replay the three test runs into `runs/p6-fp-test-*`:
  514 green, 0 wrong green, 0 colour changes against `runs/p5-fix-test-*`.
- [ ] **Step 5: Commit** `feat: rates fingerprint hashes engine code, schemas and prompts`.

### Task 4: Two engine fixes, then re-measure

**Files:**
- Modify: `src/docparser/engines/native.py` (`_table`, the `signs is not None` branch near line 194)
- Modify: `src/docparser/resolve/patterns.py:83`
- Modify: `config/rates.json` (rebuilt)
- Check: `.superpowers/p6_fixes_check.py`

**Interfaces:**
- Consumes: Task 3's fingerprint and calibrate flow.

- [ ] **Step 1: XML sign attribute.** Before the row loop, read every row's usable sign-attribute value. If all are
  direction labels, use them as today. If none is (such as `type="POS"`, `type="ATM"`), treat the attribute as not a
  sign: `signs = None`, the amount keeps its own sign, and add one note
  `native: {field.name} attribute '{header}' is not a sign`. If some are and some are not, keep today's behaviour
  (note, table not read): that is ambiguous.
- [ ] **Step 2: UNKNOWN gate.** In `source_of`, the `"none"` rule applies only when `result.type is FieldType.yes_no`.
- [ ] **Step 3: Check** with a made-up XML export in `.superpowers/` (header `@type` with values `POS` and `ATM`,
  negative amounts): the table is read, with the amounts' own signs and the note; a mixed file (`debit`, `POS`)
  is not read. A text-type UNKNOWN with no citation now gets source `native` or `ocr`, not `none`.
- [ ] **Step 4: Re-measure by replay.** Rebuild the calibration runs into `runs/p6-fix-cal-*`, `calibrate`, then
  replay the test runs, the real-set runs (`runs/p5-fix-real-*` options) and the cross-file runs into
  `runs/p6-fix-*`. Any replay miss is paid only within the $0.05 (print the miss count first; stop and report if
  it is over 50 requests). Record every number the phase 5 "After review fixes" table has.
- [ ] **Step 5: Commit** `fix: XML non-direction sign attribute; UNKNOWN source rule only for yes/no`.

### Task 5: Service foundation: settings, database, logs

**Files:**
- Modify: `pyproject.toml`, `uv.lock` (`uv add fastapi "uvicorn[standard]" "psycopg[binary,pool]"
  python-multipart`)
- Create: `src/docparser/service/__init__.py`, `settings.py`, `db.py`, `logs.py`, `stores.py`,
  `migrations/001_init.sql`
- Check: `.superpowers/p6_logs_check.py`

**Interfaces:**
- Produces:
  - `settings.Settings` (pydantic, read once from the environment, `.env` loaded with python-dotenv):
    `database_url: str = "postgresql://docparser:docparser@localhost:5432/docparser"`, `home: Path` (from
    `DOCPARSER_HOME`, default `ai.ledger.home()`), `paid_ai: bool = False` (`DOCPARSER_PAID_AI` = `on`),
    `ceiling_usd: Decimal = Decimal("0.05")` (`DOCPARSER_SERVICE_CEILING_USD`), `inline_jobs: bool = False`,
    `cors_origins: list[str] = []` (comma separated), `stores: Literal["file", "postgres"] = "file"`
    (`DOCPARSER_STORES`), `repo_schemas: Path = Path("schemas")`, `samples: Path = Path("samples")`,
    `model: str = "gpt-6-luna"`, `lease_seconds: int = 300` (`DOCPARSER_LEASE_SECONDS`, shortened only for the
    Task 11 resume check). `get_settings() -> Settings` is cached.
  - `db.pool() -> ConnectionPool` (lazy, `dict_row`); `db.migrate() -> None` applies `migrations/*.sql` in order and
    records them in `schema_migrations`; safe to run from api and worker at once (`pg_advisory_lock`).
  - Tables in `001_init.sql`: `files`, `runs`, `events`, `questions` as the design's section 5 lists; plus
    `ledger(id, at, kind, reservation, usd, note)` and `recordings(key text primary key, saved jsonb)` for the
    Postgres stores. `runs.idempotency_key` is `unique`. `runs.state` is a check-constrained text.
  - `logs.setup(service: str) -> None`: stdlib `logging`, a JSON formatter writing `time, level, service, event` and
    only the allow-listed extras `run_id, file_id, step, attempt, ms, cost_usd, ai_calls, code, state, count`. An
    exception is logged as its type name and a code only, never `str(error)` or a traceback with locals.
  - `stores.PgLedger(cap: Decimal)`: `reserve`, `settle`, `spent` with the file ledger's meaning, serialised with
    `pg_advisory_xact_lock`. `stores.PgRecordings`: a `RecordingStore` over the `recordings` table.
  - `stores.make_ledger(s: Settings)`: `Ledger(cap=min(OPENAI_CAP_USD, s.ceiling_usd))` or `PgLedger(...)`.
    `stores.make_recordings(s)`: `FileRecordings(s.home/"recordings", fallbacks=[s.samples/"recordings"])` or
    `PgRecordings` with the same samples fallback through `FileRecordings`.

- [ ] **Step 1: Add the dependencies; write settings, db, migration, logs, stores.**
- [ ] **Step 2: Check logs** (Review Focus 2): `p6_logs_check.py` logs a `ValidationError` built from a string
  holding a made-up word, and an exception whose message holds it; the word appears in no output line.
- [ ] **Step 3: Check stores** against a throwaway `docker run postgres:17-alpine`: `migrate()` twice is a no-op the
  second time; `PgLedger` reserve/settle/spent match the file ledger on the same sequence; over the cap raises
  `BudgetExceeded`.
- [ ] **Step 4: Commit** `feat: service settings, database, JSON logs and Postgres stores`.

### Task 6: Jobs, steps and the worker

**Files:**
- Create: `src/docparser/service/jobs.py`, `steps.py`, `worker.py`, `ai.py`
- Modify: `src/docparser/cli.py` (add `worker` command)
- Check: `.superpowers/p6_jobs_check.py`

**Interfaces:**
- Consumes: Task 1 `read_document`/`extract`; Task 2 `RecordingProvider(store=...)`; Task 5 settings, db, stores.
- Produces:
  - `ai.make_service_runtime(s: Settings) -> AIRuntime`: `RecordingProvider(OpenAIProvider(make_ledger(s)) if
    s.paid_ai else None, store=make_recordings(s))`, model `s.model`. Never prompts.
  - `RunOptions` (pydantic): `type: str | None`, `engines: Literal["native","rules","text","vision"] = "vision"`,
    `ocr: bool = True`, `questions: list[QuestionIn] = []`, `fresh: bool = False`. `QuestionIn`: `text: str`
    (1–300 characters), `as_: str = "auto"` (alias `as`).
  - `jobs.add_file(data: bytes, name: str) -> FileRow` (stores under `home/uploads/<sha256>`, deduplicated by sha).
  - `jobs.enqueue(file_id: str, options: RunOptions, reuse_document_of: str | None = None) -> RunRow`. Idempotency
    key: SHA-256 of file sha, the options JSON (sorted keys, without `fresh`), `code_hash()` and the bytes of
    `config/rates.json`. With `fresh`, a random suffix. `INSERT … ON CONFLICT (idempotency_key) DO NOTHING
    RETURNING`, then select the existing row (Review Focus 3). Sends `NOTIFY runs`.
  - `jobs.claim(worker_id: str) -> RunRow | None`: `queued` (or `running` with an expired lease) and
    `next_attempt_at <= now()`, `FOR UPDATE SKIP LOCKED`, sets `running`, `lease_until = now() + lease_seconds`,
    `attempts += 1`.
  - `jobs.renew(run_id)`, `jobs.finish(run_id, result: RunResult)`, `jobs.fail(run_id, code: str)`: `fail` sets
    `queued` with `next_attempt_at` +10 s after attempt 1, +60 s after attempt 2, and `failed` after attempt 3.
  - `jobs.event(run_id, step, kind, *, ms=0, cost_usd=0, ai_calls=0, code=None)`.
  - `steps.execute(run: RunRow) -> RunResult`: step `read` (skipped, with a `skipped` event, when
    `home/documents/<file sha>.<ocr|no-ocr>.json` exists), then step `extract` (`extract(...)` with the registry from
    the repo's `schemas/` plus `home/schemas/`, repo winning on a clash; questions built with
    `engines.custom.custom_field`). `Rejected` from read gives a `done` run with `_rejected(...)` (Review Focus 4).
    The `extract` event carries the result's `cost_usd` and summed `ai_calls`.
  - `worker.run_forever(concurrency: int = 1)`: `migrate()`, then loop: claim, execute in a thread while a timer
    renews the lease every 60 s, finish or fail; wait on `LISTEN runs` with a 5 s timeout between claims.
  - `docparser worker` CLI command calls `run_forever`.

- [ ] **Step 1: Implement jobs, steps, ai, worker, CLI command.**
- [ ] **Step 2: Check** against the throwaway Postgres, with `DOCPARSER_HOME` pointing to a scratch folder holding a
  copy of the recordings: (a) a generated pay stub runs `done` with green values; enqueue again gives the same run
  id; two threads enqueuing at once give one run (RF3). (b) An empty file and a renamed `.exe` end `done` with a
  rejected result, one attempt each (RF4). (c) A run whose `extract` is made to raise ends `failed` after 3 attempts
  with the two backoff gaps. (d) With paid AI off and an empty recordings folder, a vision run is `done` with AI
  unavailable and the ledger file's bytes unchanged (RF1). (e) A second run with a question reuses the saved
  document (a `read` `skipped` event).
- [ ] **Step 3: Commit** `feat: Postgres job queue, steps with saved documents, worker`.

### Task 7: The API

**Files:**
- Create: `src/docparser/service/api.py`, `src/docparser/service/routes/` (`files.py`, `runs.py`, `samples.py`,
  `schemas.py`, `report.py`, `health.py`)
- Check: `.superpowers/p6_api_check.py`

**Interfaces:**
- Consumes: Task 6 jobs and steps.
- Produces: `docparser.service.api:app` (FastAPI, prefix `/api`, startup runs `migrate()` and `logs.setup("api")`).
  Endpoints as the design's API table, plus `GET /api/runs/{id}/document`, which returns the saved document's pages
  and blocks (id, page, box, kind, text) for the evidence view, served to the local app only and never logged. The
  shapes are the builder's, but:
  - `POST /api/files`: multipart `file`; at most 25 MB (413 above); returns `{id, sha256, name, size}`.
  - `GET /api/runs/{id}/events?stream=1`: `text/event-stream`, one `data:` line per new event, ends when the run is
    `done` or `failed`. Polls the table every 500 ms; no extra dependency.
  - `POST /api/runs/{id}/questions`: `{questions: [QuestionIn]}`; only on a `done` run (409 otherwise); returns the
    new run.
  - `GET /api/files/{id}/pages/{n}.png`: PDFs rendered with `pypdfium2` at 110 dpi; images returned as PNG; other
    types 404 (the app then shows text blocks only).
  - `GET /api/samples`: the entries of `samples/samples.yaml`; `POST /api/samples/{name}/run` enqueues that file
    with its listed options.
  - `POST /api/schemas/drafts/{name}/approve` `{type_id}`: `approve(draft, type_id, root=home/schemas,
    private_scan=private_list_exists())`, and when the list is missing the response carries the warning.
  - `GET /api/health`: `{db: bool, worker_seen_seconds_ago: int | None, paid_ai: bool, ledger_usd: str,
    ceiling_usd: str}`. The worker writes a heartbeat row (add `workers(id, seen_at)` in `002_workers.sql`).
  - `DOCPARSER_INLINE_JOBS=on`: `POST /api/runs` and the samples and questions endpoints run `steps.execute` in the
    request (through `run_in_threadpool`) before returning.
  - CORS: `s.cors_origins` only.

- [ ] **Step 1: Implement the routes.**
- [ ] **Step 2: Check** with `uv run uvicorn docparser.service.api:app` and the worker against the throwaway
  Postgres: upload, start, stream events to `done`, fetch the result, a page PNG, the document blocks; add a
  question; approve a made-up draft into the scratch `home/schemas`; `/api/health` shows the worker. Repeat (a) with
  `DOCPARSER_INLINE_JOBS=on` and no worker.
- [ ] **Step 3: Commit** `feat: FastAPI service routes`.

### Task 8: Bundled samples with their recordings

**Files:**
- Create: `samples/samples.yaml`, `samples/files/*` (six files), `samples/recordings/**`, `scripts/bundle_samples.py`
- Modify: `.gitignore` if `samples/` is caught by a rule

**Interfaces:**
- Consumes: Task 2 `RecordingProvider.used`; Task 1 `parse_document`.
- Produces: `samples.yaml` entries `{name, file, title, type: str | None, engines, ocr, questions: [QuestionIn],
  note}`. Six documents from the **dev** split of the generated corpora (never calibration or test, never the real
  set): a plain pay stub PDF; a bank statement scan; a receipt photo; a credit card statement with a planted wrong
  total; a transaction export XML; a lease with two custom questions (one yes/no, one date). At least one is
  classified (`type: null`).
- `scripts/bundle_samples.py`: copies the files, runs each with replay and its options, copies every key in
  `provider.used` from `~/.docparser/recordings` into `samples/recordings/`, strips file metadata as the generator
  does, and prints the count and size. Refuses a source path under `~/.docparser/real/`.

- [ ] **Step 1: Choose the six, write `samples.yaml` and the script; run it.**
- [ ] **Step 2: Check** with `DOCPARSER_HOME` set to an empty scratch folder (no recordings, no OCR cache): each sample
  replays with zero AI misses on Windows; `check_public.py --all` is clean; `samples/` is under 15 MB.
- [ ] **Step 3: Commit** `feat: six bundled samples with recorded AI answers`.

### Task 9: Docker image and Compose

**Files:**
- Create: `Dockerfile`, `.dockerignore`, `compose.yaml`, `compose.override.example.yaml`, `docker/entrypoint.sh`
- Modify: `pyproject.toml` (`[tool.uv.sources]` torch and torchvision from a `pytorch-cpu` index, marker
  `sys_platform == 'linux'`; `[[tool.uv.index]] name = "pytorch-cpu", url =
  "https://download.pytorch.org/whl/cpu", explicit = true`), `uv.lock`, `.env.example`, `.gitignore`
  (`compose.override.yaml`)

**Interfaces:**
- Consumes: Task 6 worker command, Task 7 app, Task 8 samples.
- Produces:
  - `Dockerfile`: `python:3.12-slim` base, uv from `ghcr.io/astral-sh/uv`, `WORKDIR /app`, copies `src/`,
    `schemas/`, `config/`, `prompts/`, `samples/`, then `uv sync --frozen --no-dev` with the project installed
    editable (the default; not `--no-editable`), because `PROMPTS` and `RATES` are found from the source path
    (`Path(__file__).parents[3]`); runs the docTR predictor once at build so the weights are in
    the image; non-root user; `DOCPARSER_HOME=/data`; default command `uvicorn docparser.service.api:app --host
    0.0.0.0 --port ${PORT:-8000}` (Cloud Run sets `PORT`). No Node, no `.env`.
  - `.dockerignore` excludes `.env*` except `.env.example`, `data/`, `runs/`, `.superpowers/`, `web/`, `.venv/`, `.git/`.
  - `compose.yaml` services `db`, `api`, `worker` (same image, `command: docparser worker`), `web` (`node:22-alpine`,
    `working_dir: /web`, `./web:/web`, a named volume for `/web/node_modules`, `command: sh -c "npm ci && npx ng serve
    --host 0.0.0.0 --port 8080 --poll 2000"`, env `API_URL=http://api:8000`), volumes `pgdata`, `docparser-home`.
    `api` and `worker` use `env_file: {path: .env, required: false}`, wait for `db` to be healthy.
  - `compose.override.example.yaml`: mounts `~/.docparser/recordings`, `~/.docparser/ocr`, `~/.docparser/drafts`,
    `~/.docparser/ledger.jsonl` and the repo's `schemas/` (at `/data/schemas`) into `api` and `worker`, and never
    `real/` or `private_words.txt`.
  - `.env.example`: `OPENAI_API_KEY=`, `DOCPARSER_PAID_AI=off`, `DOCPARSER_SERVICE_CEILING_USD=0.05`,
    `DATABASE_URL=postgresql://docparser:docparser@db:5432/docparser`, `DOCPARSER_INLINE_JOBS=off`,
    `DOCPARSER_STORES=file`, `DOCPARSER_CORS_ORIGINS=`, each with a one-line comment; the paid line says what it can
    cost.

- [ ] **Step 1: Write the files; `uv lock`; `docker compose build`.**
- [ ] **Step 2: Check:** the image is CPU-only (`python -c "import torch; print(torch.version.cuda)"` prints
  `None`), has no `.env` and no `private_words.txt` (`docker run --rm … find / -name '.env' -o -name
  'private_words*'` finds nothing), and record its size. `uv sync` on Windows still works and `code_hash()` is
  unchanged.
- [ ] **Step 3: Commit** `feat: backend image and Docker Compose`.

### Task 10: The Angular app

**Files:**
- Create: `web/` (`npx @angular/cli@21 new web --routing --style=css --ssr=false --skip-git`), `web/proxy.conf.js`
  (`/api` -> `process.env.API_URL || "http://localhost:8000"`), Tailwind 4 through `@tailwindcss/postcss` and
  `.postcssrc.json`, `web/src/environments/` (`apiBase: "/api"`)
- Create: `web/src/app/` features `runs/`, `run/`, `schemas/`, `report/`, a shared `api.service.ts` and
  `field-card` component

**Interfaces:**
- Consumes: Task 7 endpoints.
- Produces four routes: `/` runs (drag-and-drop upload, sample picker, list with state, cost, time), `/runs/:id`
  (document left with page images and evidence boxes, fields right; each field: value, colour, confidence with
  sample size, quotes, candidates, path with skipped steps dimmed; a step timeline from events with ms and cost;
  live while running through the event stream; an "ask a question" box with the answer type), `/schemas` (registered
  and drafts, approve form showing any warning), `/report` (rates summary, published results). A banner on every
  page when `/api/health` says paid AI is on, with ledger and ceiling. Standalone components and signals.
  Colours: green `emerald`, yellow `amber`, red `rose`, grey `slate`; grey and yellow never use a check mark or
  "OK" wording.

- [ ] **Step 1: Scaffold, add Tailwind, write the API service and the four screens.** Use the frontend-design skill
  for the run screen.
- [ ] **Step 2: Check** in a browser (Playwright MCP) against `docker compose up`: each sample runs and renders; an
  upload of a generated document runs; a question is answered; screenshots of the run screen saved to
  `.superpowers/p6-shots/` (app window only).
- [ ] **Step 3: Commit** `feat: local Angular app`.

### Task 11: The whole-stack checks

**Files:**
- Check: `.superpowers/p6_clone_check.sh`, `.superpowers/p6_linux_replay.py`

- [ ] **Step 1: Fresh clone.** `git clone` the branch into a scratch folder, no `.env`, no override;
  `docker compose up -d --build`; time until `/api/health` is ok; run all six samples through the API with zero AI
  misses and $0; upload one generated document; record the first-request time.
- [ ] **Step 2: Linux replay.** With an empty OCR cache in the container, run every sample and count replay misses
  per AI task. If any, re-record those samples in the container with paid AI on (ceiling as in Global Constraints),
  re-bundle, and note it for the results.
- [ ] **Step 3: Resume (RF5).** Start a scan sample with `fresh`, kill the worker container during the `read` step,
  start it again: the run ends `done` after the lease expires (shorten the lease to 30 s via an env setting for the
  check), with two `started` events and one result.
- [ ] **Step 4: Logs.** Grep the `api` and `worker` logs and the `events` table for ten words taken from the samples'
  text: none found.
- [ ] **Step 5: Paid AI once.** With the owner's `.env`, `DOCPARSER_PAID_AI=on`, the override file, and
  `DOCPARSER_SERVICE_CEILING_USD=1.9642`: one new question on one sample; the ledger gains one entry under $0.01 and
  the banner shows it. Switch it off again.
- [ ] **Step 6: Neon once.** Create one free Neon project (Neon MCP `create_project`), set `DATABASE_URL` to it with
  `DOCPARSER_STORES=postgres` and `DOCPARSER_INLINE_JOBS=on`, run the API alone (no worker), run one sample, read
  the ledger and recordings rows; then delete the project (`delete_project`; the owner approved this check on
  2026-12-10). Record the time per request.
- [ ] **Step 7: Commit** any fixes the checks needed, each as its own `fix:` commit.

### Task 12: Docs, results and the hand-over

**Files:**
- Create: `docs/results/phase-6-service.md`, `docs/working-rules.md`
- Modify: `README.md`, `docs/superpowers/specs/2026-11-30-doc-parser-design.md` (section 2 anti-goal, 6.11 as-built,
  phase table)
- Modify: the session memory note `phase-status.md` (outside the repo)

- [ ] **Step 1: Results doc:** what ran, Task 4's re-measure table beside phase 5's, image size, start-up and
  first-request times, Linux replay misses, Neon timing, spend (ledger before and after).
- [ ] **Step 2: README:** what it is, `docker compose up`, the samples, how to switch on paid AI and its cost, the
  CLI, the project layout, status "phase 6".
- [ ] **Step 3: Parent spec:** the anti-goal becomes "running cost above about $1 a month"; 6.11 as-built notes; the
  phase table gets 7 "Live server" (Cloud Run, Neon, Cloudflare Pages, GitHub Actions deploys, per-IP limit) and 8
  "Demo".
- [ ] **Step 4: `docs/working-rules.md`** (the owner asked for it): every standing rule and decision so far, for a
  new session: testing, uv, cost and budgets, privacy and the public repo, `.env`, `~/.docparser/`, logs, OpenAI
  limits, push and merge, commits, the decisions of phases 0–6 that still bind (models, replay first, no Claude agent
  provider, one full image, local Postgres, Neon in the cloud, visitors use samples and their own questions, no
  uploads in the cloud, Gemini "Hydrogen" if ever). Made-up names only; it passes `check_public.py --all`.
- [ ] **Step 5: Next-chat prompt** in `.superpowers/next-chat-prompt.md` (git-ignored) and in the final message to
  the owner: read memory and `docs/working-rules.md`, plan phase 7 (live server) with the brainstorming then
  writing-plans skills, show the plan before code.
- [ ] **Step 6: Update memory `phase-status.md`;** `check_public.py --all`; commit `docs: phase 6 results, README,
  working rules`.
