# Phase 7: live server

Date: 2026-12-11. Design: `docs/superpowers/specs/2026-12-10-phase-7-live-server-design.md`.

**Done when: the app runs live at near-zero cost. It does**, at https://docparser.vectorlab.me. Visitors run the seven
bundled samples and ask their own questions about them; uploads are off. The deploy workflows run for the first time
when this phase is merged and pushed (see "Left for later").

## What was built

- **Where it runs.** The app (Angular, static) on Cloudflare Pages at `docparser.vectorlab.me`. The API on Cloud Run
  (`docparser-api`, us-east1, the phase 6 image, inline jobs, at most 1 instance, scales to zero). Neon free (AWS
  us-east-1) for runs, events, the cloud ledger, recordings and the limit table. Saved documents in a Cloud Storage
  bucket in us-east1. The app calls the Cloud Run URL directly; CORS allows only the app's origin.
- **Public mode** (`DOCPARSER_PUBLIC=on`). Uploads, runs of an arbitrary file and draft approval answer 403. A request
  may add at most 3 questions and a run may carry at most 10. Runs made by adding questions are left out of the run
  list, so one visitor's questions are seen only through that run's id.
- **Limits.** 3 AI runs per address in 5 minutes and 200 a day for everyone (UTC). Only a request that creates a run
  counts: an existing run is served without counting, so the samples still open when a limit is reached. The address
  is the right-most `X-Forwarded-For` entry (the one Google's front end adds), stored only as an HMAC with a secret
  salt; IPv6 addresses count per /64.
- **Saved documents in a bucket** when `DOCPARSER_DOCUMENTS_BUCKET` is set, with the local disk as a cache. A bucket
  error never fails a run. The document view reads the file again when no saved copy exists.
- **Paid AI without a key** now falls back to replay instead of failing every run.
- **Deploys.** `deploy-api.yml` builds the image, pushes it to Artifact Registry and deploys Cloud Run; it signs in to
  Google by Workload Identity Federation (no Google key exists), accepted only for this repository's `main`.
  `deploy-app.yml` builds the app and deploys it to Pages with `wrangler pages deploy` (the `cf` CLI cannot upload a
  built folder). Neither runs on pull requests.
- **The first push.** Secret scanning and push protection turned on; gitleaks over the full history (108 commits) and
  `check_public` clean; `main` pushed (phase 4 → phase 6) with `phase-6`; the default branch moved from `phase-5` to
  `main`; `checks` green.

- **After the whole-branch review**, three fixes, checked on the local public stack and deployed:
  - With inline jobs there is no worker to finish a run whose request died with its instance (out of memory, a
    deploy, the 300 s timeout). Reading such a run once its lease is over now marks it failed (`lease_expired`), so its
    page stops waiting and offers Retry, which counts as a new AI run.
  - A run where an AI call itself failed (a timeout, an outage, the spending ceiling) is no longer served again for the
    same request; asking again makes a new run. A recorded sample is still served from its existing run.
  - The app checks health once a minute instead of every 10 s, refreshes the run list only while a run on it is still
    going, and does neither while the tab is hidden, so an open tab no longer keeps the Neon database awake.

None of the changes touch the engine code that the rates are tied to, so the measured green values still hold.

## Where it lives

The owner's billing account was at its limit of 5 projects, so the service lives in an existing project
(`gcp-share-507118`, owner's choice). Every resource is named `docparser-*` and labelled `app=doc-parser`:
`docparser-api` (Cloud Run), `docparser` (Artifact Registry), `gcp-share-507118-docparser-documents` (bucket),
`docparser-run` and `docparser-deploy` (service accounts), `docparser-github` (Workload Identity pool), and the secrets
`docparser-database-url`, `docparser-openai-api-key`, `docparser-ip-salt`. The runtime account can read those three
secrets and write that one bucket, nothing else; the deploy account can push to the one repository, deploy the one
service and act as the runtime account. Neon project `doc-parser`. Cloudflare Pages project `doc-parser`
(`doc-parser-197.pages.dev`) with the domain on a proxied CNAME.

## Measurements (live)

| What | Result |
|---|---|
| `/api/health` after 20 idle minutes | 0.7 s: the instance was still warm, so a true cold start was not caught (to measure again) |
| Samples, first run each (1 vCPU) | pay stub 12.8 s (includes loading OCR), bank statement 2.3 s, scanned pay stub 54.8 s, receipt photo 10.8 s, loan 1.8 s, transactions 1.0 s, lease 1.9 s |
| Document view of an old run on a fresh instance | 200 in 4.8 s, from the bucket (7 documents saved) |
| Peak memory (p99 per minute, scanned sample included) | about 1.25 GiB of 2 GiB: 1 GiB would not fit, so 2 GiB stays |
| Fourth new run from one address within 5 minutes | 429, `Retry-After` 231 s |
| The same with a forged `X-Forwarded-For` | still 429 |
| An existing sample run while limited | 200 |
| Daily cap (revision with the cap at 2, then back to 200) | 429 "the demo's 2 AI runs for today are used up" |
| Upload, own-file run, draft approval | 403 each |
| A question run in the public run list | absent; reachable by id |
| Logs (208 entries over the check window) | 0 of 12 words from the scanned sample; the forged address, the question text and its answer not found |

Two runs of the scanned pay stub take most of a minute on one CPU; the demo page (phase 8) should say so, or show
that sample's recorded run.

Cloud Run's own request log (the platform's, not the service's) records each caller's address, as every Cloud Run
service does; the service's logs and database hold none.

## Spend

- **OpenAI:** the cloud ledger in Neon went from $0 to $0.0001 for one paid question (answered yellow, as a custom
  question must be); ceiling $0.50. The local ledger did not move: $1.91464728. Together far under $4.50.
- **Google Cloud and the rest**, as read back from the CLIs:

| Item | Setting read back | Expected cost |
|---|---|---|
| Cloud Run | max 1 instance, scale to zero, 1 vCPU, 2 GiB, request-based billing | $0 (free tier) |
| Artifact Registry | clean-up keeps the 2 newest images; the repository holds 1.52 GB | about $0.10–0.30 a month (above the 0.5 GB free, which the billing account shares with other projects) |
| Cloud Storage | us-east1, Standard, soft delete off, delete after 90 days, public access prevented | $0 |
| Secret Manager | 3 secrets, 1 version each | $0, or cents if the account's other projects already use the 6 free versions |
| Neon | free plan | $0 |
| Cloudflare Pages, GitHub Actions | free | $0 |

**Budget alert:** $1 a month on the billing account, filtered to this project and the label `app=doc-parser`, emailing
at 50%, 90% and 100% of actual and 100% of forecast spend. A budget warns; it does not stop billing. A doc-parser
cost that carries no label (network egress, for one) would not count towards it.

## Left for later

- **Merge and push.** The deploy workflows exist only on `phase-7`; they first run when it is merged into `main` and
  pushed. Before that the owner sets the GitHub secret `CLOUDFLARE_API_TOKEN` (an API token with Account → Cloudflare
  Pages → Edit). The deploy account has `run.developer` on the one service only; if the first workflow run needs a
  project-level permission, that is the fix.
- **Small review findings left as they are:** IPv4-mapped IPv6 addresses share one limit key; some async routes make
  blocking database calls; a bucket error turns the bucket off until the instance stops; until the first health answer
  the app does not know it is in public mode, and the "waking up" note stays if that answer is an error; the workflows
  pin actions by tag rather than by commit, and `deploy-app` can be started by hand on any branch.
- **Phase 8: the demo page.**
