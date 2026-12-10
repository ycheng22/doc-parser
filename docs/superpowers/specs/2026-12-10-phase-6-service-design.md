# Phase 6, the service: design

Date: 2026-12-10. Parent spec: `docs/superpowers/specs/2026-11-30-doc-parser-design.md` (section 6.11, section 9, the phase table).
Calls marked *[Call]* are the builder's, made in this document; the owner can overturn any of them.

## 1. Intent

Until now the engine is a Python package with a command line. Phase 6 wraps it in a service that a stranger can clone
and run with one command, and that the owner can later move to the cloud without a rewrite. It matters because the
project is a portfolio piece: an interviewer should be able to run it, upload a document, watch the steps, and see
each field's colour, confidence and evidence, at $0 unless they add their own OpenAI key.

**Done when:** on a fresh clone with Docker, `docker compose up` starts the database, API, worker and app; the app
opens at `http://localhost:8080`, a bundled sample runs end to end with AI answers replayed at $0, and an upload of a
new file runs through the no-AI path (and the AI path when paid AI is switched on).

## 2. Goals, non-goals, anti-goals

**Goals**
- FastAPI API: upload, run status and events, results, add a question, list and approve schemas, evaluation report.
- A worker that takes jobs from Postgres with row locking. A failed job resumes from its last saved step, repeated
  jobs do no harm, and a job that keeps failing stops in a visible failed state.
- Structured logs and traces, with time and cost per step. Logs never carry document text.
- Docker Compose for the whole stack. A connection string switches Postgres to Neon.
- A local Angular 21 app with Tailwind 4.
- Four parts that make the later cloud phase small (section 6).
- The phase 5 backlog: the rates fingerprint and the two follow-up bugs (section 7).

**Non-goals**
- The cloud deployment itself (Cloud Run, Neon for real, Cloudflare Pages, the two GitHub Actions deploy workflows,
  rate limits, Turnstile). That is phase 7.
- The public demo page and its content (archify pieces, GIF, samples gallery). That moves to phase 8.
- Accounts, logins, multi-user isolation. The local service is for one person on their own machine.
- Cross-file checks in the service. The CLI keeps them (`docparser run a.pdf b.pdf`). *[Call: keeps phase 6 at
  size M; easy to add later as a batch job.]*
- The local Claude agent provider (owner's decision, 2026-12-10).
- New document types, new engines, accuracy work.

**Anti-goals** (a failure even if it works)
- Any AI spend the owner did not switch on. Replay is the default; a miss on replay is "AI unavailable", not a call.
- Document text in logs, traces, error messages or the events table.
- A second spending ledger that lets total spend pass the $4.50 cap.
- Anything from `~/.docparser/real/` or the private word list in the repo or in an image.
- A UI that hides doubt: every field shows its colour, and grey/yellow are never styled as success.

## 3. Constraints

- Python 3.12, `uv` for everything, the existing `docparser` package as the engine. No automated tests: checks are
  scripts under `.superpowers/` (git-ignored) and replay runs at $0.
- Angular 21 (latest is 22; 21.2.x is LTS) and Tailwind 4.3.x, in `web/`. The app runs from the stock Node 22 image
  in compose, so a clone needs no Node.
- Cost: $0 running cost locally. New OpenAI spend in this phase at most **$0.05** (ledger now $1.91; cap $4.50).
- Public repo: made-up names only; `scripts/check_public.py --all` stays clean; no CFPB issuer or CORD merchant names.
- `.env` holds the OpenAI key; it is never printed or copied into an image.
- One image for the API and worker, **with OCR and PyTorch included** (owner's decision, 2026-12-10: about $0.20 a
  month of image storage in the cloud is fine). PyTorch is the CPU-only build on Linux.

## 4. Approaches

**Image.** Considered: (a) one full image with OCR and PyTorch; (b) a slim image without OCR for the cloud and a
full one locally; (c) one Dockerfile with both targets. The owner picked **(a)**: the cloud can then re-read a sample
live, OCR included, and the cost is about $0.20 a month and a slower first request (15–30 s).

**Frontend locally.** Considered: (a) the API serves the built app from the backend image; (b) a frontend image of
our own (nginx); (c) the stock Node image running the dev server; (d) the owner runs Node by hand. The owner picked
**(c)**: the backend image stays exactly what Cloud Run runs, there is no second image to maintain, and a clone still
starts with one command.

**Database locally.** Postgres in Docker by default, Neon in the cloud (owner, 2026-12-10). Neon would need every clone
to have an account, and a polling worker would keep its compute awake.

**Queue.** Considered: (a) Postgres with `SELECT … FOR UPDATE SKIP LOCKED`; (b) Redis with RQ or Celery; (c) an
in-process background task. **(a)**, as the parent spec says: one less service, and Neon can hold it later.

**Resume.** Considered: (a) a saved result per pipeline step; (b) re-run the whole job on retry and rely on the
recordings and OCR cache to make the repeat cheap; (c) a mix. **(c)** *[Call]*: the job has three steps (section 5),
and only the slow, deterministic one (reading the file) saves its output. The later steps are fast, and every AI
answer is already recorded, so re-running them costs no time or money and gives the same answer.

**Traces.** Considered: (a) OpenTelemetry with a collector and a viewer such as Jaeger; (b) the events table as the
trace, shown in the app. **(b)** *[Call]*: zero extra services, and it is the same data the parent spec asks for
(steps saved as events). Each event carries step, start, duration, cost and AI calls; the app draws them as a timeline.

**Database access.** Plain SQL with `psycopg` 3 and a pool, migrations as numbered `.sql` files applied at start-up.
*[Call]*: a handful of tables does not need an ORM.

## 5. The design

### Stack and one command

The local stack has the same shape as the cloud one (owner, 2026-12-10): the backend image is exactly the image Cloud
Run will run, and the frontend is separate, as it will be on Cloudflare Pages. `docker compose up` runs four services:

| Service | What | Port |
|---|---|---|
| `db` | Postgres 17 (stock image) | 5432, localhost only |
| `api` | the backend image: FastAPI (uvicorn), API only | 8000, localhost only |
| `worker` | the same backend image, `docparser worker` | – |
| `web` | the stock Node 22 image running the Angular dev server on the mounted `web/` folder; it proxies `/api` to `api` | 8080, localhost only |

There is one `Dockerfile`, for the backend only. It installs the package with uv (CPU-only torch via a uv index source
for Linux) and downloads the docTR model weights at build time, so the first run does not fetch them. It has no
Node or Angular in it. `.env` is passed to `api` and `worker` with `env_file`, never baked in. The frontend has no
image of its own: `web` runs `npm ci` then the dev server, so a clone needs only Docker, and the owner gets live
reload (the first start takes about a minute for `npm ci`). The app reads the API's base URL from its environment
file: `/api` locally through the proxy, the Cloud Run URL in phase 7.

Postgres in Docker is the local default; Neon is for the cloud, where jobs run inside the request and no polling
worker keeps Neon's compute awake. A local `DATABASE_URL` pointing at Neon works, but a worker polling every second
would use up Neon's free compute allowance.

In phase 7, two GitHub Actions workflows deploy these same pieces: one builds this backend image, pushes it to
Artifact Registry and deploys it to Cloud Run; the other builds the Angular app and deploys it to Cloudflare Pages.
Phase 6 adds neither.

Volumes: `pgdata` for Postgres; a `docparser-home` volume mounted at `DOCPARSER_HOME` holding uploads, saved
documents, recordings, the OCR cache and the ledger. *[Call]* On the owner's machine an override file
(`compose.override.yaml`, git-ignored, example committed) mounts `~/.docparser` instead, minus `real/`, so the
service shares the one ledger and every recording made so far. A clone without it starts empty except for the
bundled samples.

`.env` settings (all in `.env.example` with empty or safe values): `OPENAI_API_KEY`, `DOCPARSER_PAID_AI`
(`off` by default; `on` lets replay misses go to OpenAI under the ledger cap), `DOCPARSER_SERVICE_CEILING_USD`
(the ledger total at which the service stops paying; see "AI in the service"), `DATABASE_URL` (defaults to the compose `db`),
`DOCPARSER_INLINE_JOBS` (section 6).

### Bundled samples

`samples/` in the repo: about six generated documents (made-up households from the generator, several types, at
least one scan and one planted problem) plus **their AI recordings**, so a clone replays the AI path at $0. Recordings
hold only the answer and token counts (parent spec 6.13), and these are of generated documents, so they are safe to
publish. *[Call: which six; the phase 8 demo picks its own twelve.]* `check_public.py --all` covers `samples/`.

### Job model and steps

A **run** is one file plus its options (type or classify, engines, OCR on/off, questions). Tables *[Call on details]*:

- `files`: id, sha256, original name, size, stored path, created.
- `runs`: id, file id, options (JSON), idempotency key, state (`queued`, `running`, `done`, `failed`), attempts,
  next attempt time, lease expiry, created, finished, result (JSON `RunResult`), error code.
- `events`: id, run id, step, kind (`started`, `finished`, `failed`, `skipped`), at, ms, cost, AI calls, detail code.
  Detail is a short code or count, never document text.
- `questions`: id, run id, text, answer type, position. *(The user's own question text is stored, since the user
  wrote it; it is still never logged.)*
- Drafts are listed from the drafts folder itself; no table mirrors it. *[Call, at planning.]*

Steps of a run:
1. **read**: intake and parse (OCR included). Saves the canonical document as JSON under `DOCPARSER_HOME/documents/`
   and records its path. On retry, a saved document is loaded instead of read again.
2. **extract**: classify, engines, resolver, checks, rates and any custom questions; that is, everything
   `parse_document` does after parsing. *[Call, at planning: questions stay inside this step, as the pipeline
   already answers them last; a third step would mean a deeper refactor of the engine for no gain. The timeline
   shows the AI cost per engine task from the result.]*

The pipeline gets one small refactor so the service can call steps 2 and 3 on a saved document: `parse_document`
becomes `read_document(path)` plus `extract(document, …)`, with `parse_document` kept as the composition so the CLI,
`evaluate` and `calibrate` do not change. Results must be identical; a replay of the phase 5 test set before and
after the refactor checks it (section 8).

**Idempotency.** The key is the file's sha256, the options and the rates fingerprint. Uploading the same file with the
same options returns the existing run, unless the user asks for a fresh one.

**Worker.** Polls every second (and wakes on `LISTEN/NOTIFY`) for `queued` runs whose next attempt time has passed,
claims one with `FOR UPDATE SKIP LOCKED`, sets a lease (5 minutes, renewed while running). A run whose lease expired is
claimable again, so a killed worker's job resumes. Concurrency 1 by default (OCR is CPU-heavy) *[Call]*.

**Retry.** A step that raises is retried up to 3 attempts with backoff (10 s, 60 s), then the run is `failed` with
the error code shown in the app. Errors the engine already reports as a result (rejected file, AI unavailable,
per-document cap) are not failures: the run is `done` with that result. A "retry" button re-queues a failed run.

**Add a question.** On a `done` run: stores the question and queues a new run that reuses the saved document (step 1
skipped) and the same options plus the questions. Because the schema's own answers are replayed, only the new question
can cost anything.

### AI in the service

- Provider: replay first (`RecordingProvider` over `DOCPARSER_HOME/recordings/`). With `DOCPARSER_PAID_AI=off` there is
  no inner provider; a miss marks the AI engines unavailable for that document, as the CLI does without `--ai`.
- With `on`: OpenAI `gpt-6-luna`, the existing `AIRuntime` per-document cap and circuit breaker, the shared ledger,
  and the service's own ceiling `DOCPARSER_SERVICE_CEILING_USD`. *[Call]* The ceiling is a ledger total, not a
  per-process allowance: every process (worker, and api with inline jobs) reads the same ledger and refuses a call that
  would take the total past it, so restarts and a second process cannot add up. For this phase it is set to the
  ledger at the start plus $0.05 (about $1.96); a clone with no ledger effectively gets $0.05 of its own key. No prompt
  asks before spending in the service, so these caps are the guard. The app shows a banner whenever paid AI is on,
  with the ledger total and the ceiling, both read from the shared ledger.
- The ledger stays the file ledger with its file lock (one volume shared by `api` and `worker`) for local use. Section
  6 adds a Postgres ledger for the cloud, which uses its own OpenAI project, so the two never add up against one cap.

### API

Under `/api`, JSON, documented by FastAPI's OpenAPI page. *[Call on exact paths and shapes.]*

| Method | Path | Does |
|---|---|---|
| POST | `/files` | upload one file (intake limits apply), returns file id |
| POST | `/runs` | start a run: file id, type or classify, engines, OCR, questions |
| GET | `/runs`, `/runs/{id}` | list; one run with state, result, events |
| GET | `/runs/{id}/events` | events, also as server-sent events while running |
| POST | `/runs/{id}/questions` | add questions, starts a new run (above) |
| POST | `/runs/{id}/retry` | re-queue a failed run |
| GET | `/files/{id}/pages/{n}.png` | a page image for the document view (pdfium for PDFs; images as stored) |
| GET | `/samples` | the bundled samples; POST `/samples/{name}/run` starts a run on one |
| GET | `/schemas`, `/schemas/drafts` | registered schemas; drafted schemas |
| POST | `/schemas/drafts/{id}/approve` | approve a draft under a type id (runs the existing private-word scan) |
| GET | `/report` | the evaluation report: the rates file summary and the published phase results |
| GET | `/health` | database and worker liveness, whether paid AI is on, money spent since start |

**Approved schemas** *[Call]*: approval writes to `DOCPARSER_HOME/schemas/`, and the registry loads the repo's
`schemas/` plus that folder (a repo id wins on a clash). On the owner's machine the override file mounts the repo's
`schemas/` there too, so an approved schema lands in the working tree for review and commit. The private-word scan
still runs when the word list exists; without it (a stranger's clone) approval goes ahead with a warning, since the
schema stays in their own volume and never reaches the public repo. Writing into the repo's `schemas/` keeps today's
fail-closed rule.

Binds to localhost in compose. No auth (non-goal). Locally the app reaches the API through the dev server's proxy;
CORS allows only the origins set in `DOCPARSER_CORS_ORIGINS` (empty locally, the Pages domain in phase 7).

### Logs

JSON lines on stdout from api and worker: time, level, run id, step, ms, cost, AI calls, error code. A log filter
drops any field not on an allow-list, so document text cannot slip in through an exception message. *[Call: stdlib
`logging` with a JSON formatter; no extra dependency.]*

### The app (Angular 21, Tailwind 4)

Standalone components, signals, the Angular router. Screens *[Call on layout]*:

1. **Runs**: upload (drag and drop), sample picker, list of runs with state and cost.
2. **Run**: the document on the left (page images; evidence boxes drawn where a field has a box), fields on the right.
   Each field shows value, colour, confidence with its sample size, evidence quotes, every candidate, and the path, with
   skipped steps dimmed (parent spec section 9, item 3). Above it, a timeline of the steps from the events, with time
   and cost. A box to add a question. Live updates while running.
3. **Schemas**: registered schemas; drafts with an approve form.
4. **Report**: the rates and the published phase results.

Colours follow the engine's meaning: green, yellow, red, grey. Grey and yellow never look like success.

## 6. Cloud-ready parts (built now, used in phase 7)

1. **Saved canonical documents** (above): questions and reruns skip the slow read step. The original file is still
   needed for vision crops and page images; in the cloud that is fine, because visitors use only the bundled samples
   (no uploads, owner's decision), and the samples ship inside the image. *[Call: no file store in phase 6.]*
2. **Postgres stores** for the ledger and for recordings, behind the same small interfaces as the file versions,
   chosen by setting. Locally the file stores stay the default. Checked once against Neon (section 8).
3. **Inline jobs**: `DOCPARSER_INLINE_JOBS=on` runs a run inside its request (no worker), because Cloud Run does not
   run a background worker between requests. Same steps, same events, same tables.
4. **Bundled samples with recordings**, so the cloud image can replay them at $0.

## 7. Engine backlog carried into this phase

In this order, because each code change after the first invalidates the rates:

1. **Rates fingerprint covers engine code, schema contents and prompt text.** Today it records version numbers only.
   Add a hash of the schema files' contents, the prompt text, and the source of the engine modules (parsers, OCR,
   classify, engines, resolve, checks, confidence, registry, AI request building), but not the service, CLI or app,
   so service work does not turn rates off. *[Call on the exact file list.]* Rebuild `config/rates.json` by replay at
   $0 and confirm the frozen test numbers do not move.
2. **XML export with a non-direction sign value** (`type="POS"`) drops the whole transaction table
   (`engines/native.py`, `_sign_attribute` / `_direction_of`). Fix: an attribute that is not a direction is not a sign
   attribute, so the table is kept and the sign comes from the amount.
3. **UNKNOWN → source "none"** in `resolve/patterns.py` applies to every field type; gate it to yes/no fields.
4. Rebuild rates once more by replay, re-run the frozen test set by replay, and publish the numbers as "after phase 6
   fixes" beside the phase 5 ones. A replay miss caused by a fix may be paid, within the $0.05.

## 8. How it is checked

No automated tests. Check scripts under `.superpowers/`, and replay runs:

- **Refactor check**: the phase 5 test set by replay before and after the pipeline split gives identical results.
- **Fresh clone**: a clone into a temporary folder, no override file, `docker compose up`; a sample runs with replayed
  AI at $0; an upload runs; killing the worker mid-run then restarting it resumes the run; a file that always fails
  ends `failed` after 3 attempts; uploading it twice gives one run.
- **OCR and vision in Linux**: recording keys hash the request, including crop image bytes, and both OCR words and
  pdfium-rendered crops may differ between Windows and Linux. Run every sample in the container with an empty OCR
  cache and count replay misses per engine. Any miss means the samples' recordings are made in the container (paid;
  measured cost is about $0.0002 a document, vision $0.00002, so six samples cost well under a cent) and the finding
  goes into the results.
- **Logs**: grep a run's logs and events for words from the document; there must be none.
- **Paid AI once**: with `DOCPARSER_PAID_AI=on`, one new custom question on a sample; confirm the ledger entry and the
  banner. Well under $0.01.
- **Neon once**: create one free Neon project, point `DATABASE_URL` at it, run a sample with inline jobs and the
  Postgres ledger and recordings, then delete the project.
- **Public check**: `scripts/check_public.py --all` clean; the image has no `.env`, no `real/`, no private words.

Results: `docs/results/phase-6-service.md`, with what ran, image size, first-request time, spend.

## 9. Docs

- README: what it is, one-command start, the samples, how to switch on paid AI and what it can cost.
- Parent spec: phase table gets phase 7 "Live server" (Cloud Run, Neon, Cloudflare Pages) and phase 8 "Demo"; the
  anti-goal "any running cost for the hosted demo" becomes "running cost above about $1 a month", for the image
  storage the owner accepted. Section 6.11 gets as-built notes.

## 10. Left to the builder

Exact table columns, API shapes, component structure and styling, which six samples, the worker's poll interval and
lease length, the exact source files in the fingerprint, and the Postgres stores' schema.
