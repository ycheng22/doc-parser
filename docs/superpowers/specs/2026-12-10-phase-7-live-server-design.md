# Phase 7, live server: design

Date: 2026-12-10. Parent spec: `docs/superpowers/specs/2026-11-30-doc-parser-design.md` (the phase table). Rules:
`docs/working-rules.md`. Calls marked *[Call]* are the builder's, made in this document; the owner can overturn any of
them.

## 1. Intent

Phase 6 made the service run on one command at home. Phase 7 puts the same service on the internet so a stranger
(an interviewer, a reader of the repo) can open a link, run the bundled samples, ask their own question of a sample,
and see each field's colour and evidence, without installing anything. It is a portfolio piece, so it has to stay up
for months at zero or near-zero cost, and nobody should be able to run up a bill on it.

**Done when:** the app opens at `https://docparser.vectorlab.me`; all seven samples run there; a typed question gets
an answer (paid AI, inside the approved ceiling); a fourth AI run from one IP inside five minutes is refused with a
clear message; an upload is refused; a cold start is measured; the budget alert, the instance cap and the image
clean-up are in place; and both deploy workflows have run green from a push to `main`.

## 2. Goals, non-goals, anti-goals

**Goals**
- The phase 6 backend image on Cloud Run, with inline jobs and a max-instance cap.
- Neon free as the database.
- Saved documents in a Cloud Storage bucket on the free tier (owner, 2026-12-10).
- The Angular app on Cloudflare Pages at a subdomain of `vectorlab.me`.
- Two GitHub Actions deploy workflows: backend image to Cloud Run, app to Pages.
- A public mode: no uploads, no draft approval, a per-IP limit of 3 AI runs per 5 minutes and a global cap of 200 AI
  runs a day (owner, 2026-12-10).
- The first push of phases 5 and 6 to GitHub, after push protection is on.

**Non-goals**
- The demo page, README polish, GIFs (phase 8).
- Uploads by visitors, accounts, logins, Turnstile. *[Call: the rate limit, the daily cap and the spend ceiling are
  enough guard for a samples-only site; Turnstile can be added in phase 8 if abuse shows up.]*
- A keep-alive ping. *[Call: a ping every 10 minutes keeps nothing warm on request-based billing that is worth its
  noise; the cold start is measured and shown as a "waking the server" note instead.]*
- A custom API domain or a Google load balancer (option 3, about $18 a month).
- A separate worker on Cloud Run.

**Anti-goals** (a failure even if it works)
- Any charge the owner did not expect. Everything that can cost money is listed in section 8.
- Visitors' questions spending past the $0.50 cloud ceiling, or local plus cloud spend passing $4.50.
- The OpenAI key or the database URL in the repo, in GitHub, in a log, in the image, or printed in a terminal.
- A long-lived Google key stored anywhere.
- Document text in logs. Raw visitor IPs stored in the database.
- One visitor's typed question shown to other visitors.

## 3. Constraints

- Public repo: made-up names only, `scripts/check_public.py --all` clean, pre-commit hooks pass.
- No automated tests; checks are scripts under `.superpowers/` and manual runs against the live site.
- `uv` for Python; Angular 21 and Tailwind 4 unchanged.
- Free tiers only. The hosted demo may cost at most about $1 a month (phase 6 accepted about $0.20 of image storage).
- Cloud Storage's free 5 GB applies only in us-east1, us-west1 and us-central1.
- The image is 1.52 GB with CPU-only PyTorch and docTR; the scanned sample needs about 10 s of OCR.
- Cloud tools that delete or overwrite run only when the owner's own message asks for that action on that target.
- Pushing happens only while the owner is in the session.

## 4. Approaches

How the app reaches the API (owner picked option 1, 2026-12-10):

| | What | Trade-off |
|---|---|---|
| **1. Direct to the Cloud Run URL (picked)** | The app calls `https://docparser-api-….us-east1.run.app`; CORS allows the app's origin | Free, fewest parts; Google appends the visitor's IP to `X-Forwarded-For`, so the per-IP limit holds. The API address is a `run.app` URL |
| 2. Pages Function proxies `/api/*` | One origin, no CORS | The Cloud Run URL stays public, so a forwarded IP header can be forged unless every call carries a shared secret; an extra hop for the live feed |
| 3. Custom API domain | `api-docparser.vectorlab.me` by Cloud Run domain mapping | Preview feature, slow certificates, Cloudflare proxy off; the supported route is a load balancer at about $18 a month |

## 5. The design

### 5.1 Where things run

```
visitor ──> docparser.vectorlab.me (Cloudflare Pages, static Angular build)
   │
   └──(fetch, CORS)──> Cloud Run "docparser-api", us-east1, max 1 instance, scale to zero
                          │  public mode on, inline jobs on, Postgres stores
                          ├──> Neon free (AWS us-east-1), pooled URL: runs, events, ledger, recordings, limits
                          ├──> Cloud Storage bucket, us-east1: saved documents
                          └──> OpenAI, only for a question with no recorded answer, under the $0.50 ceiling
```

*[Call: Neon in AWS us-east-1 (Virginia), the nearest Neon region to us-east1 (South Carolina); about 10-15 ms each
way. Phase 6 measured Neon from the owner's PC at about 56 ms per list call, so this is fine.]*

### 5.2 Cloud Run

- Service `docparser-api` in us-east1, from the phase 6 image unchanged except for the code in section 5.4.
- `--min-instances=0 --max-instances=1`, request-based billing (CPU only during requests), `--cpu=1 --memory=2Gi`,
  `--timeout=300`, `--concurrency=4`, `--allow-unauthenticated`. *[Call: 2 GiB holds PyTorch and docTR with room for
  one OCR read; measure peak memory on the scanned sample and drop to 1 GiB only if it fits with margin. Concurrency 4
  so page images and run lists are served while one run is inline.]*
- Environment: `DOCPARSER_INLINE_JOBS=on`, `DOCPARSER_STORES=postgres`, `DOCPARSER_PUBLIC=on`,
  `DOCPARSER_PAID_AI=on`, `DOCPARSER_SERVICE_CEILING_USD=0.50`, `DOCPARSER_CORS_ORIGINS=https://docparser.vectorlab.me`,
  `DOCPARSER_DOCUMENTS_BUCKET=<bucket>`.
- Secrets from Secret Manager, mounted as environment variables: `DATABASE_URL` (Neon pooled), `OPENAI_API_KEY`,
  `DOCPARSER_IP_SALT`. Three secrets, one version each, inside the free six. The owner's machine adds the key to Secret
  Manager from `.env` through a pipe, never printed.
- A runtime service account with only: secret accessor on those three secrets, object admin on the one bucket.
- Migrations keep running at startup (phase 6 lock already works through Neon's pooler).

### 5.3 Neon and Cloud Storage

- **Neon:** a new free project `doc-parser` in AWS us-east-1, Postgres 17, default branch only, autosuspend on. The
  pooled URL goes to Secret Manager. Free limits: 0.5 GB storage, about 100 compute-hours a month; the demo will use a
  small part of either.
- **Bucket:** Standard class, us-east1, uniform access, public access prevention on, **soft delete off** (soft-deleted
  bytes are billed), and a lifecycle rule that deletes objects older than 90 days. *[Call: older documents are
  re-read on demand; 90 days keeps the bucket tiny.]* Free tier: 5 GB, 5,000 writes and 50,000 reads a month. A
  document is written only when a file is first read under the current engine code, so writes stay in the tens.

### 5.4 Code changes in the service

0. None of these touch a file in the engine code hash (`ENGINE_CODE` in `confidence/rates.py`), so the rates and
   their green stay valid.
1. **Document store.** `steps.document_path` / `saved_document` move behind a small store with `read(key)`,
   `write(key, text)` and `newest(prefix)`. The file store (today's behaviour, under `home/documents`) stays the
   default. When `DOCPARSER_DOCUMENTS_BUCKET` is set, a Cloud Storage store is used, with the local disk as a cache
   in front of it. Dependency: `google-cloud-storage`, added with `uv add`. Authentication comes from the Cloud Run
   service account; locally the variable is unset.
2. **Document view after a cold start.** If no saved document exists for a sample's file, `/runs/{id}/document`
   reads the file again (samples are inside the image), saves it, and serves it, rather than returning 404.
3. **Public mode** (`DOCPARSER_PUBLIC=on`):
   - `POST /api/files`, `POST /api/runs` and `POST /api/schemas/drafts/{name}/approve` return 403 "not available on
     the public demo". Visitors start runs only from samples.
   - `GET /api/runs` lists only runs not made by adding questions (`reuse_document_of is null`); a run made by adding
     questions is reachable by its id (16 hex characters, random). Visitors' questions are never listed for others.
   - A request may add at most 3 questions, and a run may carry at most 10; each is already capped at 300 characters.
   - The rate limit below is on.
4. **Rate limit and daily cap.** An "AI run" is a request that **creates a new run**: a sample run, `POST /runs`, new
   questions, or a retry. A request that returns an existing run (the idempotency hit) is free, so the seven sample
   runs cost visitors nothing once they exist.
   - A table `ai_starts (id, ip_key, at)`. `ip_key` is an HMAC of the client address with `DOCPARSER_IP_SALT`, so no
     raw IP is stored. IPv6 addresses are keyed by their /64 prefix.
   - Before starting, in one transaction under an advisory lock: refuse with 429 if this key has 3 rows in the last 5
     minutes or if all keys together have 200 rows since midnight UTC; otherwise insert a row. If the request turns
     out to return an existing run, the row is deleted.
   - The 429 body says which limit was hit and when to try again; a `Retry-After` header carries the seconds.
   - Rows older than 2 days are deleted on the next insert.
   - The client address is the right-most entry of `X-Forwarded-For`, which Google's front end appends. *[Call:
     verified on the live service by sending a forged `X-Forwarded-For` and checking that the limit still catches it.]*
5. **App.** A production environment file sets `apiBase` to the Cloud Run URL at build time. In public mode
   (read from `/api/health`) the upload control and draft approval are hidden, a 429 shows its message, and a first
   slow response shows "waking the server (about N s)". Nothing else in the app changes; the demo page is phase 8.
6. **Health** reports `public: true` and the remaining daily AI runs, so the app can show them.

### 5.5 Cloudflare Pages

- A Pages project `doc-parser` with production branch `main`, deployed by direct upload of `web/dist/.../browser`.
- Custom domain `docparser.vectorlab.me` (proxied CNAME to `doc-parser.pages.dev`). *[Call: the subdomain name.]*
- An SPA fallback (`_redirects`: `/* /index.html 200`) so deep links work.
- Setup with the `cf` CLI (owner's rule). The workflow deploys with `wrangler pages deploy` through
  `cloudflare/wrangler-action`, unless the `cf` CLI can do a direct upload of a built folder, in which case it is
  used instead. The repo gets no Wrangler configuration file either way.

### 5.6 GitHub Actions

- **`deploy-api.yml`**: on push to `main` touching `src/`, `prompts/`, `config/`, `schemas/`, `samples/`,
  `docs/results/`, `Dockerfile`, `pyproject.toml` or `uv.lock`, and on manual dispatch. Authenticates to Google by
  Workload Identity Federation (a pool and provider that accept only `ycheng22/doc-parser` on `refs/heads/main`),
  builds the image, pushes it to Artifact Registry (us-east1), deploys a new Cloud Run revision with the flags of
  section 5.2, then checks `/api/health`.
- **`deploy-app.yml`**: on push to `main` touching `web/`, and on manual dispatch. Builds the app with Node 22 and
  deploys to Pages.
- Both: `concurrency` set so two deploys never overlap; `permissions` minimal (`contents: read`, `id-token: write`
  for the API deploy only); no run on pull requests, so a fork cannot reach the deploy credentials.
- GitHub holds no Google key. Secrets: `CLOUDFLARE_API_TOKEN` (Pages edit on the one account only). Variables: the
  Workload Identity provider name, the deploy service account, the GCP project id and the Cloudflare account id. The
  API URL is not secret and is committed in the app's production environment file.
- The deploy service account can: push to the one Artifact Registry repository, deploy the one Cloud Run service,
  and act as the runtime service account. Nothing else.

### 5.7 The first push

1. Turn on secret scanning and push protection for `ycheng22/doc-parser` (free for public repos) and confirm through
   the API that both read `enabled`.
2. Run gitleaks over the full local history and `scripts/check_public.py --all`; both must be clean.
3. With the owner in the session: push `main` (a fast-forward from phase 4 to phase 6) and the `phase-6` branch.
4. Set the repository's default branch to `main` (it is `phase-5` today).
5. The existing `checks.yml` runs on that push; it must pass.

The phase 7 branch is pushed only when the owner merges and says to push.

## 6. Spend

- **OpenAI:** the cloud ledger lives in Neon and starts at $0; its ceiling is **$0.50** (owner, 2026-12-10). The local
  ledger stands at $1.91464728. Together they stay under $4.50 ($2.41 at most), and the OpenAI project's $5 hard limit
  sits behind both. A typed question costs about $0.0001 to $0.0005; samples replay at $0. Phase 7's own checks
  (a few questions on the live site) come out of the same $0.50. When the ceiling is reached the site answers "AI
  unavailable"; it never fails open.
- **Every other line is free-tier**, with the exceptions in section 8.

## 7. Verification (no automated tests)

Scripts under `.superpowers/` and manual runs, recorded in `docs/results/phase-7-live-server.md`:
- Each sample run on the live site, with times; the cold start time (first request after scale to zero).
- Peak memory of the scanned sample on Cloud Run.
- A typed question answered; its cost in the cloud ledger.
- Four AI runs from one address in five minutes: the fourth is 429. The same with a forged `X-Forwarded-For`.
- The daily cap, checked by temporarily setting it to 2 on a test revision, then back to 200.
- An upload and a draft approval refused with 403.
- A question run does not appear in `GET /api/runs`.
- A cold start followed by the document view of an older run: served, not 404.
- Logs: a search of the Cloud Run logs for words from the sample documents finds none.
- Both workflows green from one push; a fork cannot trigger them.
- The budget alert, the image clean-up policy, the bucket settings and the instance cap, read back from the CLIs.

## 8. What could cost money, and the guard on each

| Item | Free tier | Expected | Guard |
|---|---|---|---|
| Cloud Run | 180k vCPU-s, 360k GiB-s, 2M requests a month | $0 (about 50 h of busy time free) | max 1 instance, scale to zero, request-based billing, rate limit, daily cap |
| Artifact Registry | 0.5 GB | about $0.05-0.20 a month (one compressed image of roughly 0.6-0.8 GB) | clean-up policy keeps the 2 newest images |
| Cloud Storage | 5 GB, 5k writes, 50k reads (us-east1 only) | $0 | soft delete off, 90-day lifecycle, us-east1 |
| Secret Manager | 6 secret versions, 10k reads | $0 | 3 secrets, 1 version each; old versions destroyed on rotation |
| Cloud Logging | 50 GiB a month | $0 | allow-listed fields only |
| Egress | 1 GB a month from North America | $0 (page images are small; cached a day) | none needed |
| Neon | free plan | $0 | free plan has no card on file for overages |
| Cloudflare Pages | free plan | $0 | — |
| GitHub Actions | free for public repos | $0 | — |
| OpenAI | — | at most $0.50 | the cloud ledger ceiling, the rate limit, the daily cap, the $5 project hard limit |

**Budget alert:** a Google Cloud budget of **$1 a month** on the project, emailing at 50%, 90% and 100% of actual
spend and at 100% of forecast. A budget only warns; it does not stop billing. *[Call: no automatic billing shut-off;
the instance cap and the free-tier settings above keep the worst realistic month well under $1, and a shut-off
function is more moving parts than the risk is worth.]*

**Google Cloud project:** a new project `doc-parser-demo` on the owner's billing account, so the budget and the
permissions cover this app only. *[Call: not the shared `gcp-share-…` project.]* Creating it and linking billing is
the owner's step, or the builder's with the owner's yes in the session.

## 9. Left to the builder

- Exact flag spellings for `gcloud run deploy`, the Workload Identity setup commands and the Artifact Registry
  clean-up policy, checked against the current docs.
- The memory size after measurement (section 5.2).
- Whether the `cf` CLI can deploy Pages by direct upload (section 5.5).
- The shape of the document store class and its cache.
- Working-rules update at the end: the cloud ledger and its ceiling, public mode, and the deploy flow.
