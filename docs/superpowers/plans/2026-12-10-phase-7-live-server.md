# Phase 7, live server: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the phase 6 service live on Cloud Run with Neon and a Cloud Storage bucket, the app on Cloudflare Pages at
`docparser.vectorlab.me`, two deploy workflows, a public mode with a per-IP limit and a daily cap, and the first push
of phases 5 and 6 to GitHub.

**Architecture:** the phase 6 image unchanged in shape, with three service additions (public mode, a Postgres-backed
rate limit, a document store that can use a bucket). The app calls the Cloud Run URL directly with CORS. Deploys sign
in to Google by Workload Identity Federation; no Google key exists anywhere.

**Tech stack:** Python 3.12, uv, FastAPI, psycopg 3, `google-cloud-storage`, Postgres 17 (Neon), Cloud Run, Artifact
Registry, Cloud Storage, Secret Manager, Angular 21, Tailwind 4.3, Cloudflare Pages, GitHub Actions, `gcloud`, `cf`,
`gh`.

**Spec:** `docs/superpowers/specs/2026-12-10-phase-7-live-server-design.md` (rules: `docs/working-rules.md`). Read
both before starting.

## Global Constraints

- **No automated tests** (owner's rule). Checks are scripts in `.superpowers/` (git-ignored) and manual runs; never
  add a `tests/` folder.
- `uv` for every Python command; never pip.
- **OpenAI:** the cloud ledger ceiling is **$0.50** (`DOCPARSER_SERVICE_CEILING_USD=0.50`). Local ledger at start
  $1.91464728; no local paid run in this phase. Phase 7 checks spend from the cloud $0.50.
- `.env` holds the OpenAI key: never print, cat, echo or commit it. Secrets reach Secret Manager through a pipe
  (`--data-file=-`), never through a terminal line or a file in the repo.
- `~/.docparser/real/` and the private word list never go into the repo, an image or the cloud.
- Logs never carry document text, raw IPs or visitor questions.
- **No file in `ENGINE_CODE`** (`src/docparser/confidence/rates.py:194`) changes in this phase: all code changes are in
  `src/docparser/service/` and `web/`. If one is needed, stop and ask.
- Public repo: made-up names only; `uv run python scripts/check_public.py --all` clean before every commit; hooks
  never skipped.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Work on branch `phase-7`. Do not merge.
  **Push only while the owner is in the session, and only the refs a task names.**
- Cloud actions that create billable resources or delete/overwrite anything need the owner's yes in the session.
- Names: GCP project `doc-parser-demo` (if taken, `doc-parser-demo-<4 digits>`; call it `$P` below), region
  `us-east1`, Artifact Registry repo `docparser`, image `us-east1-docker.pkg.dev/$P/docparser/api`, Cloud Run service
  `docparser-api`, runtime SA `docparser-run@$P.iam.gserviceaccount.com`, deploy SA
  `docparser-deploy@$P.iam.gserviceaccount.com`, bucket `$P-documents`, secrets `database-url`, `openai-api-key`,
  `ip-salt`, WIF pool `github`, provider `doc-parser`; Neon project `doc-parser` (AWS us-east-1, Postgres 17); Pages
  project `doc-parser`, domain `docparser.vectorlab.me`.
- Limits: 3 AI runs per client per 300 s; 200 AI runs per UTC day; at most 3 questions per request and 10 per run in
  public mode.

## Review Focus

1. **Two requests from one client at once, at its third slot**: exactly one gets through (the take is serialised by an
   advisory lock). Check owned by Task 3.
2. **A request that creates nothing** (an existing sample run returned, an unknown sample 404, a question on a run not
   done 409, a retry of a run that is not failed) gives its slot back and never counts. Check owned by Task 3.
3. **Paid AI at the ceiling**: a new question answers "AI unavailable", the run is `done` (not `failed`), and the
   ledger never passes the ceiling. Check owned by Task 2.
4. **The bucket unavailable or forbidden**: the run still finishes from the local copy and logs the exception's type
   name only; the document view still serves. Check owned by Task 4.
5. **`X-Forwarded-For` forged, absent, or with several entries; IPv6 clients**: the key comes from the right-most
   entry (or the socket address when absent), and IPv6 addresses in one /64 share a key. Check owned by Task 3 (local)
   and Task 9 (live).

---

### Task 1: First push, with push protection on

Owner in the session for the whole task.

**Files:** none in the repo. Check: `.superpowers/p7_push_check.txt` (command outputs).

- [ ] **Step 1: Turn on secret scanning and push protection**

Run: `gh api -X PATCH repos/ycheng22/doc-parser --input -` with body
`{"security_and_analysis":{"secret_scanning":{"status":"enabled"},"secret_scanning_push_protection":{"status":"enabled"}}}`.
Then `gh api repos/ycheng22/doc-parser --jq .security_and_analysis`.
Expected: both `secret_scanning` and `secret_scanning_push_protection` read `enabled`. If not, stop and tell the owner.

- [ ] **Step 2: Scan before pushing**

Run on `main`: `docker run --rm -v "${PWD}:/repo" ghcr.io/gitleaks/gitleaks:v8.30.0 git /repo --redact` and
`uv run python scripts/check_public.py --all`.
Expected: gitleaks "no leaks found"; check_public "clean". Also `git log --all --oneline -- .env` prints nothing.

- [ ] **Step 3: Push, with the owner's yes**

Ask: "Push `main` and `phase-6` to GitHub now?" Then `git push origin main phase-6`.
Expected: `main` fast-forwards `9604ebe..46bdcf7`; no push-protection block.

- [ ] **Step 4: Default branch to main**

Run: `gh repo edit ycheng22/doc-parser --default-branch main`; confirm with `gh repo view --json defaultBranchRef`.

- [ ] **Step 5: Checks pass**

Run: `gh run watch` on the `checks` run for `46bdcf7`. Expected: success. A failure is fixed on `phase-7`, not by a
new push to `main`.

---

### Task 2: Public mode

**Files:**
- Modify: `src/docparser/service/settings.py`, `src/docparser/service/routes.py`, `src/docparser/service/jobs.py`
  (`list_runs`)
- Check: `.superpowers/p7_public_check.py`, `.superpowers/compose.public.yaml`

**Interfaces:**
- Produces: `Settings.public: bool` (env `DOCPARSER_PUBLIC`), `Settings.documents_bucket: str | None`
  (`DOCPARSER_DOCUMENTS_BUCKET`), `Settings.ip_salt: str` (`DOCPARSER_IP_SALT`, stripped), `Settings.ai_per_ip: int = 3`,
  `Settings.ai_window_seconds: int = 300`, `Settings.ai_per_day: int = 200` (`DOCPARSER_AI_PER_DAY`, so the cap can be
  tested at 2). `jobs.list_runs(limit: int = 100, public: bool = False)`. Health gains `public: bool` and
  `ai_runs_left_today: int | None` (Task 3 fills the number; `None` until then and when not public).

- [ ] **Step 1: Settings.** Add the fields above. `get_settings()` raises `ValueError("DOCPARSER_IP_SALT is required in
  public mode")` when public is on and the salt is empty.

- [ ] **Step 2: Routes in public mode.**
  - `POST /api/files`, `POST /api/runs` and `POST /api/schemas/drafts/{name}/approve` → 403
    `"not available on the public demo"`. *(Visitors start runs only from samples, so `POST /runs` has no public use;
    this replaces the design's "sample files only" rule with a simpler refusal.)*
  - `POST /api/runs/{id}/questions`: 422 `"at most 3 questions at a time"` when more than 3 are sent; 422
    `"at most 10 questions on one run"` when earlier plus new would pass 10.
  - `GET /api/runs` → `jobs.list_runs(public=True)`, which adds `where r.reuse_document_of is null`: runs made by
    adding questions are reachable only by id. *(Replaces the design's "runs without visitor questions": sample runs
    carry the sample's own questions, so the marker is how the run was made.)*

- [ ] **Step 3: Local check.** `.superpowers/compose.public.yaml` overrides the api service with `DOCPARSER_PUBLIC=on`,
  `DOCPARSER_IP_SALT=local-check`, `DOCPARSER_PAID_AI=on`, `DOCPARSER_SERVICE_CEILING_USD=0`, and no `OPENAI_API_KEY`
  passed through. `p7_public_check.py` against `http://127.0.0.1:8000`:
  - upload, `POST /runs`, approve → 403;
  - every sample runs → 200, state `done`;
  - 4 questions in one request → 422; 11 total → 422;
  - one new question on the bank statement → run `done`, the question's answer marked AI unavailable, ledger spent
    still `0.0000` (Review Focus 3);
  - the question run is absent from `GET /runs` and present at `GET /runs/{id}`;
  - `/api/health` shows `public: true`.
  Expected: all pass. Then `docker compose up -d` without the override still allows upload (local mode unchanged).

- [ ] **Step 4: Commit** `feat(service): public mode`.

---

### Task 3: Rate limit and daily cap

**Files:**
- Create: `src/docparser/service/migrations/002_ai_starts.sql`, `src/docparser/service/ratelimit.py`
- Modify: `src/docparser/service/jobs.py` (`enqueue`), `src/docparser/service/routes.py`
- Check: `.superpowers/p7_limit_check.py`

**Interfaces:**
- Consumes: Task 2 settings.
- Produces:
  - `jobs.enqueue(file_id, options, reuse_document_of=None) -> tuple[dict, bool]` — the run and whether this call
    created it. All three callers in `routes.py` updated.
  - `ratelimit.client_key(request: Request, salt: str) -> str`
  - `ratelimit.take(key: str) -> int` (slot id) or raises `ratelimit.Limited(reason: Literal["ip", "day"],
    retry_after: int)`
  - `ratelimit.give_back(slot: int) -> None`
  - `ratelimit.left_today() -> int`

- [ ] **Step 1: Migration.** `ai_starts (id bigserial primary key, ip_key text not null, at timestamptz not null
  default now())`, indexes on `(ip_key, at)` and `(at)`. Comment: no raw address is stored.

- [ ] **Step 2: `client_key`.** Address = right-most comma-separated entry of `X-Forwarded-For`, stripped; when the
  header is absent, `request.client.host`. An IPv6 address is reduced to its /64 network (`ipaddress.ip_network(f"{a}/64",
  strict=False)`); an unparsable value is used as is. Return the first 32 hex of HMAC-SHA256(salt, address).

- [ ] **Step 3: `take`, `give_back`, `left_today`.** One transaction under `pg_advisory_xact_lock(640_603)`: delete
  rows older than 2 days; if this key has ≥ `ai_per_ip` rows within `ai_window_seconds` → `Limited("ip", seconds until
  its oldest such row leaves the window)`; if all rows since `date_trunc('day', now() at time zone 'utc')` ≥
  `ai_per_day` → `Limited("day", seconds to next UTC midnight)`; else insert and return the id. `give_back` deletes the
  row. `left_today` = `ai_per_day` − today's rows, floored at 0.

- [ ] **Step 4: Wire into routes** (only when `settings.public`): `run_sample`, `add_questions`, `retry`. Order: take a
  slot (before any work), then start; give the slot back if the call raises or did not create a run (`created` is
  `False`, or `jobs.retry` returned `None`). `Limited` → 429 with `Retry-After` and detail
  `"3 AI runs per 5 minutes from one address; try again in N s"` or `"the demo's 200 AI runs for today are used up;
  they reset at midnight UTC"`. A refusal is logged with `reason` only. Health fills `ai_runs_left_today`.

- [ ] **Step 5: Local check** (`p7_limit_check.py`, public compose override from Task 2; creating requests are new
  questions on a finished sample run, each with new text):
  - three new-question requests → 200; the fourth → 429 with `Retry-After` ≤ 300;
  - an already-existing sample run returned → 200 and does not count (Review Focus 2); a question on an unknown run →
    404 and does not count;
  - two parallel requests at the third slot → one 200, one 429 (Review Focus 1);
  - `client_key` called directly with headers `"1.2.3.4"`, `"9.9.9.9, 1.2.3.4"`, none, and two IPv6 addresses in one
    /64 → keys as Review Focus 5 says;
  - `DOCPARSER_AI_PER_DAY=2` → third creating request → 429 "day";
  - `select * from ai_starts` shows 32-hex keys, no addresses.
  Expected: all pass.

- [ ] **Step 6: Commit** `feat(service): per-address limit and daily cap`.

---

### Task 4: Document store, local or bucket

**Files:**
- Create: `src/docparser/service/documents.py`
- Modify: `src/docparser/service/steps.py` (`document_path`, `saved_document`, `execute`), `routes.py` (`document`),
  `pyproject.toml` / `uv.lock` (`uv add google-cloud-storage`)
- Check: `.superpowers/p7_documents_check.py`

**Interfaces:**
- Produces:
  - `documents.document_name(sha: str, ocr: bool) -> str` — today's file name `f"{sha}.{code_hash()}.{ocr|no-ocr}.json"`.
  - `class FileDocuments(folder: Path)` and `class BucketDocuments(bucket: str, cache: Path)`, each with
    `read(name: str) -> str | None`, `write(name: str, text: str) -> None`, `newest(sha: str, ocr: bool) -> str | None`
    (text of the newest saved copy for any code hash).
  - `documents.make_documents(s: Settings)` — `BucketDocuments(s.documents_bucket, s.home / "documents")` when the
    bucket is set, else `FileDocuments(s.home / "documents")`.
  - `steps.read_and_save(file: dict, ocr: bool) -> CanonicalDocument` — reads the stored file and saves it (used by
    `execute` and by the document view).

- [ ] **Step 1: Store.** `BucketDocuments.read` tries the cache, then the blob (and fills the cache).
  `write` writes the cache first, then uploads; an upload error is logged by type name and swallowed (Review Focus 4).
  `newest` lists blobs with prefix `f"{sha}."` and the ocr suffix, picks the latest `updated`; falls back to the cache.
  The client is created lazily, once.

- [ ] **Step 2: Steps and route.** `execute` uses the store instead of paths (same events and codes as today). The
  document view uses `newest`; when it returns `None` and the file's `stored_path` exists, it calls
  `read_and_save` and serves that, rather than 404.

- [ ] **Step 3: Local check** (`p7_documents_check.py`): with the file store, a sample run then the document view; then
  delete `home/documents/*` in the container and open the document view of the same run → served (re-read); a new
  question on that run → read skipped on the second time. With `DOCPARSER_DOCUMENTS_BUCKET=does-not-exist-xyz` and no
  Google credentials → a sample run still finishes `done`, the log shows only an exception type name, the document
  view serves (Review Focus 4). The bucket path itself is checked live in Task 9.

- [ ] **Step 4: Commit** `feat(service): saved documents in a bucket when set`.

---

### Task 5: App for the live site

**Files:**
- Create: `web/src/environments/environment.prod.ts`, `web/public/_redirects`
- Modify: `web/angular.json` (production `fileReplacements`), `web/src/app/api.service.ts` (`Health`),
  `web/src/app/app.ts`, `web/src/app/runs.page.ts`, `web/src/app/schemas.page.ts`, and the components that start a
  sample run or add questions (show a 429's detail)

**Interfaces:**
- Consumes: health `public`, `ai_runs_left_today` (Tasks 2, 3).

- [ ] **Step 1: Build config.** `environment.prod.ts` exports `apiBase: 'https://docparser-api-PROJECT_NUMBER.us-east1.run.app/api'`;
  the real number is filled in Task 7, Step 9. Production `fileReplacements` swaps it in; the dev server keeps `/api`.
  `_redirects`: `/* /index.html 200`.

- [ ] **Step 2: Public mode in the UI.** When `health.public`: hide the upload control and the draft approve form;
  show "Visitors can run the samples and ask their own questions. N AI runs left today." A 429 shows the server's
  detail where the action was taken. When `/health` has not answered after 3 s, show "Waking the server. It sleeps
  when nobody is using it, so the first request can take up to 30 seconds." until it answers.

- [ ] **Step 3: Check.** `npx ng build` in `web/` succeeds and the output contains `_redirects`; the dev server against
  the public compose shows no upload control, a 429 message after the fourth question, and the waking note when the
  API is stopped. Local mode (no override) still shows upload.

- [ ] **Step 4: Commit** `feat(web): public mode and production API address`.

---

### Task 6: Deploy workflows

**Files:**
- Create: `.github/workflows/deploy-api.yml`, `.github/workflows/deploy-app.yml`

- [ ] **Step 1: `deploy-api.yml`.** Triggers: `push` to `main` with `paths` `src/**`, `prompts/**`, `config/**`,
  `schemas/**`, `samples/**`, `docs/results/**`, `Dockerfile`, `pyproject.toml`, `uv.lock`; `workflow_dispatch`.
  `permissions: {contents: read, id-token: write}`; `concurrency: {group: deploy-api, cancel-in-progress: false}`;
  `timeout-minutes: 30`. Steps: checkout; `google-github-actions/auth@v2` with
  `workload_identity_provider: ${{ vars.GCP_WIF_PROVIDER }}`, `service_account: ${{ vars.GCP_DEPLOY_SA }}`;
  `google-github-actions/setup-gcloud@v2`; `gcloud auth configure-docker us-east1-docker.pkg.dev`; build and push
  `…/api:${{ github.sha }}`; then the deploy command below; then poll `/api/health` up to 10 times, 10 s apart, for
  `"db": true`.

Deploy command (also used by hand in Task 7; this workflow is its home):
```
gcloud run deploy docparser-api --image=IMAGE --region=us-east1 --project=$P \
  --service-account=docparser-run@$P.iam.gserviceaccount.com --allow-unauthenticated \
  --min-instances=0 --max-instances=1 --concurrency=4 --cpu=1 --memory=2Gi --timeout=300 \
  --set-env-vars=DOCPARSER_INLINE_JOBS=on,DOCPARSER_STORES=postgres,DOCPARSER_PUBLIC=on,DOCPARSER_PAID_AI=on,DOCPARSER_SERVICE_CEILING_USD=0.50,DOCPARSER_CORS_ORIGINS=https://docparser.vectorlab.me,DOCPARSER_DOCUMENTS_BUCKET=$P-documents \
  --set-secrets=DATABASE_URL=database-url:latest,OPENAI_API_KEY=openai-api-key:latest,DOCPARSER_IP_SALT=ip-salt:latest
```
`$P` comes from `vars.GCP_PROJECT_ID`. Check flag spellings against `gcloud run deploy --help` before the first run.

- [ ] **Step 2: `deploy-app.yml`.** Triggers: `push` to `main` with `paths` `web/**`; `workflow_dispatch`.
  `permissions: {contents: read}`; `concurrency: deploy-app`. Steps: checkout; `actions/setup-node@v4` (22, npm cache
  on `web/package-lock.json`); `npm ci` and `npx ng build` in `web/`; deploy the build's `browser` folder to Pages
  project `doc-parser`, branch `main`, with `secrets.CLOUDFLARE_API_TOKEN` and `vars.CLOUDFLARE_ACCOUNT_ID`. Use the
  `cf` CLI if `cf` can deploy a Pages project from a folder (check `cf --help`); otherwise
  `cloudflare/wrangler-action@v3` with `command: pages deploy <dir> --project-name=doc-parser --branch=main`. No
  Wrangler configuration file in the repo.

- [ ] **Step 3: Check.** `uv run pre-commit run --all-files` passes; `actionlint` (via `docker run --rm -v
  "${PWD}:/repo" -w /repo rhysd/actionlint:latest`) reports nothing. Neither file has a `pull_request` trigger.

- [ ] **Step 4: Commit** `ci: deploy workflows for the API and the app`.

---

### Task 7: Google Cloud and Neon

Owner in the session. Every create step is announced first; billing steps need the owner's yes.

**Files:** none in the repo except `web/src/environments/environment.prod.ts` (Step 9). Check:
`.superpowers/p7_cloud_readback.txt`.

- [ ] **Step 1: Project and billing** (owner's yes): `gcloud projects create $P`; `gcloud billing accounts list`
  (owner names the account); `gcloud billing projects link $P --billing-account=…`.
- [ ] **Step 2: Budget**: `gcloud billing budgets create` on that account, display name `doc-parser-demo`, amount
  `1USD`, filtered to `projects/$P`, thresholds 0.5, 0.9, 1.0 of actual and 1.0 of forecasted spend; default email
  recipients (billing admins).
- [ ] **Step 3: APIs**: enable `run`, `artifactregistry`, `secretmanager`, `storage`, `iamcredentials`, `sts`,
  `cloudresourcemanager`.
- [ ] **Step 4: Artifact Registry**: Docker repo `docparser` in us-east1 with a clean-up policy that keeps the 2 most
  recent versions and deletes the rest (policy JSON in `.superpowers/`); `--no-dry-run`.
- [ ] **Step 5: Bucket** `gs://$P-documents`: us-east1, Standard, uniform access, public access prevention enforced,
  `--soft-delete-duration=0`, lifecycle delete at age 90 days.
- [ ] **Step 6: Service accounts.** `docparser-run`: `roles/storage.objectAdmin` on the bucket only;
  `roles/secretmanager.secretAccessor` on the three secrets only. `docparser-deploy`: `roles/artifactregistry.writer`
  on the repo, `roles/run.developer` on the project, `roles/iam.serviceAccountUser` on `docparser-run` only.
- [ ] **Step 7: Workload Identity**: pool `github`, OIDC provider `doc-parser` for `https://token.actions.githubusercontent.com`,
  attribute mapping `google.subject=assertion.sub, attribute.repository=assertion.repository, attribute.ref=assertion.ref`,
  attribute condition `assertion.repository == 'ycheng22/doc-parser' && assertion.ref == 'refs/heads/main'`;
  `roles/iam.workloadIdentityUser` on `docparser-deploy` for `principalSet://…/attribute.repository/ycheng22/doc-parser`.
- [ ] **Step 8: Neon and secrets.** Create Neon project `doc-parser` (AWS us-east-1, Postgres 17) with the Neon tools.
  Secrets, never printed:
  - `database-url`: the pooled connection string piped into `gcloud secrets versions add database-url --data-file=-`
    (`npx neonctl connection-string --pooled …` piped; if that needs an interactive login, the owner runs the pipe).
  - `openai-api-key`: `.superpowers/p7_put_secret.py` reads `OPENAI_API_KEY` from `.env` with python-dotenv and writes
    it to the `gcloud` process's stdin with no newline; prints only the new version number.
  - `ip-salt`: 32 random bytes as hex from `secrets.token_hex`, piped the same way.
- [ ] **Step 9: First deploy by hand.** `docker build -t us-east1-docker.pkg.dev/$P/docparser/api:p7-manual .`, push,
  run the Task 6 deploy command with that image. Read the service URL; put it into `environment.prod.ts`; set GitHub
  variables `GCP_PROJECT_ID`, `GCP_WIF_PROVIDER`, `GCP_DEPLOY_SA` with `gh variable set`.
- [ ] **Step 10: Read back** into `p7_cloud_readback.txt`: the budget, the repo clean-up policy, the bucket's
  location/soft delete/lifecycle/public access, the service's max instances, memory, env names (not values), and IAM
  bindings. `curl …/api/health` → `db: true, public: true, paid_ai: true, ceiling_usd: "0.50"`.
- [ ] **Step 11: Commit** `feat(web): live API address` (the `environment.prod.ts` change).

---

### Task 8: Cloudflare Pages and the subdomain

Owner in the session.

- [ ] **Step 1:** With the `cf` CLI: create Pages project `doc-parser` (production branch `main`); add custom domain
  `docparser.vectorlab.me`; confirm the proxied CNAME to `doc-parser.pages.dev` exists in the `vectorlab.me` zone.
- [ ] **Step 2:** The owner creates an API token with **Account → Cloudflare Pages → Edit** on their account only, and
  runs `gh secret set CLOUDFLARE_API_TOKEN` in their own terminal (the token never passes through this session). Set
  variable `CLOUDFLARE_ACCOUNT_ID` with `gh variable set`.
- [ ] **Step 3: First app deploy by hand** with the same command the workflow uses, from a local `ng build`.
  Expected: `https://docparser.vectorlab.me` loads; deep link `/runs` loads; the header shows public mode; a sample
  runs against the live API (CORS passes).

---

### Task 9: Live checks and results

**Files:**
- Create: `docs/results/phase-7-live-server.md`
- Modify: `docs/working-rules.md` (cloud ledger and ceiling, public mode, deploy flow, names in Global Constraints),
  `README.md` only if it states the project is not hosted
- Check: `.superpowers/p7_live_check.py`

- [ ] **Step 1: Live check script** against the Cloud Run URL, run after 20 minutes of no traffic (scale to zero):
  first `/api/health` time (cold start); each sample's time; one new question on a sample (paid; note the ledger
  before and after); four creating requests → 429 on the fourth; the same with a forged `X-Forwarded-For: 1.1.1.1`
  → still 429 (Review Focus 5); upload, `POST /runs`, approve → 403; the question run absent from `GET /runs`; a new
  revision (or `gcloud run services update --update-labels=check=1` to force a cold instance) then the document view
  of an old run → served from the bucket (`gcloud storage ls gs://$P-documents` shows the objects).
- [ ] **Step 2: Daily cap.** Deploy a revision with `DOCPARSER_AI_PER_DAY=2`, confirm the "day" 429, redeploy with
  200 (the workflow's command).
- [ ] **Step 3: Memory.** Read the peak memory of the scanned sample from Cloud Run metrics; if under 1 GiB with 40%
  margin, set `--memory=1Gi` in the workflow and the revision; else keep 2 GiB. Record either way.
- [ ] **Step 4: Logs.** `gcloud logging read` for the service over the check window, searched for 12 words taken from
  the sample documents and for the forged address: none found.
- [ ] **Step 5: Results doc** with: what was built, the measurements above, spend (cloud ledger and local ledger), the
  cost table from the design with what the read-back showed, and what is left (phase 8). Update `working-rules.md`.
  Update the memory note on phase status.
- [ ] **Step 6: Commit** `docs: phase 7 results`. Tell the owner the branch is ready to merge; do not merge.

---

### Task 10: After the owner merges

Only after the owner squash-merges `phase-7` into `main` and says to push.

- [ ] **Step 1:** `git push origin main phase-7`. Expected: `checks`, `deploy-api` and `deploy-app` all start.
- [ ] **Step 2:** `gh run watch` each. Expected: all green; the API revision's image tag is the merge commit's SHA;
  `https://docparser.vectorlab.me` serves the new build. Record the run links in the results doc in a follow-up
  commit on `main` only if the owner asks.
