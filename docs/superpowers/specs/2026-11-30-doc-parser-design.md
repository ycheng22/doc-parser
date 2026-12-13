# Financial document parser: design

Date: 2026-11-30
Status: approved 2026-12-01
Base: [gpt_answer.md](../../gpt_answer.md), section numbers below (§) refer to it

Each choice is marked **[Owner]** (decided in conversation) or **[Call]** (proposed by the author, open to change).

## 1. Intent

Build a production-quality system that reads an ordinary person's financial documents in any common format and returns values, dates and yes/no answers. Every answer shows how sure it is, where it came from, and which steps produced it.

It is a portfolio project in a public repo. The engineering should hold up to a senior reviewer, and the AI design is the main subject: where AI is used, where it is not, and proof of what it adds.

Principle, from §18: evidence-grounded parsing, deterministic first, AI as escalation. The model proposes, code verifies, and doubt is shown rather than hidden.

## 2. Goals, non-goals, anti-goals

**Goals**
- Eleven document types across PDF, scan, photo, Excel, CSV, Word, Markdown, HTML, JSON and XML. [Owner: personal financial documents; Call: the exact list]
- GPT's five core pieces: canonical document, schema registry, extraction engine, validation and confidence, evidence store. [Owner]
- Documents that match no schema get an AI-drafted schema, run through the same engine. [Owner]
- Measured accuracy and cost for each layer, against an AI-on-every-page baseline.
- A public demo on recorded sample runs. [Owner]

**Non-goals**
- Real users, accounts, or public uploads. [Owner: samples only]
- Human review queue. Confidence colors replace it. [Owner]
- Paid document AI (Azure, Google, AWS), Temporal, Tika, OpenSearch, vector database. [Call]
- Splitting one file into several documents. Mixed files are detected and flagged only. [Call]
- Languages other than English; currencies other than USD; non-US date order. [Call]
- Legal, tax or financial advice. Answers come only from the document. [Call]
- Unit tests. The accuracy evaluation is a product feature and stays. [Owner]

**Anti-goals** (it fails if any of these is true)
- A wrong value shown as green more than 1% of the time on the frozen test set.
- A value with no evidence, or a percentage that was not measured.
- AI inventing a value that is not in the document.
- AI used where plain code would have been right.
- Running cost for the hosted demo above about $1 a month. *(Was "any running cost"; changed in phase 6, when the
  owner accepted about $0.20 a month of image storage for one full backend image.)*

## 3. Constraints

- Python, FastAPI, `uv`; Angular 21 (latest is 22) and Tailwind; Postgres. [Owner defaults]
- Near-zero cost: Cloudflare Pages for the demo, a hard OpenAI limit of **$5 for the whole project** [Owner]. See 6.12.
- OpenAI API as the main model. The local Claude agent is a second provider on the owner's machine only, because Anthropic does not let products run on a subscription login. [Owner: both; Call: the split]
- No PyMuPDF (AGPL). Use `pypdfium2` and `pdfplumber`. [Call]
- OCR and layout may use a small consumer GPU but must also run on CPU.
- The repo is public. Only made-up or openly licensed documents enter it, with no personal information or secrets in files or commit history. [Owner] See 6.13.

## 4. Approaches

**How the whole system is delivered**

| | What | Trade-off |
|---|---|---|
| **1. Full system in the repo, recorded results online (picked by Owner)** | Docker locally; a static site replays real runs | No cost, no cold start, no exposed key; visitors cannot trigger runs |
| 2. Live on Cloud Run and Neon | Samples reprocessed on request | Shows deployment; slow OCR cold starts, spending caps, same answers |
| 3. AI-first | Vision model reads every page, code checks math | Smallest; weak evidence, little non-AI parsing. Kept as the baseline |

**Documents that match no schema**: stop at text and tables; **AI drafts a schema (picked by Owner)**; or AI freely lists useful facts. The free list was rejected because nothing would constrain or check it.

**Doubtful values**: owner confirms; reviewer queue; **nobody, color by confidence (picked by Owner)**.

## 5. System overview

```
file
 │  1 INTAKE      real type, size/page limits, zip bombs, macros, encryption, hash
 ▼
 │  2 PARSERS     one per format; OCR + layout per page only when no usable text
 ▼
CANONICAL DOCUMENT   every cell, paragraph, word box and node has an ID and location
 │  3 CLASSIFIER  rules score types; AI breaks ties; "unknown" → AI-drafted schema
 ▼
SCHEMA (versioned)
 │  4 EXTRACTION  per field, cheapest engine first
 │                native → rules → AI column map → text AI → vision crop
 ▼
CANDIDATES (value + evidence + engine)
 │  5 RESOLVER    normalize, verify evidence, group, compare
 │  6 CHECKS      field, cross-field, cross-file
 │  7 CONFIDENCE  measured rate → color
 ▼
EVIDENCE STORE     result, source, path, model, prompt version, cost, time
```

## 6. Components

### 6.1 Intake (§16)
Identify type from file content, not extension. Enforce size, page and decompression limits. Reject encrypted files with a clear message. Flag macros and never run them. Disable XML external entities. Never evaluate formulas: read the formula text and the saved value. Identical files (same hash, same pipeline version) reuse the earlier run. Logs never contain document text. ClamAV is an optional container, off by default. [Call]

### 6.2 Parsers and the canonical document (§2, §3)
Never convert everything to PDF or Markdown, because that loses locations.

| Input | Parser | Notes |
|---|---|---|
| XLSX | openpyxl, read twice (values and formulas) | hidden rows, merged cells, sheet and address kept |
| CSV | Polars plus dialect detection | row and column kept |
| DOCX | python-docx | paragraphs, sections, tables in order |
| HTML, Markdown | DOM / AST | node path kept |
| JSON, XML | native | pointer or path kept |
| PDF with text | pdfplumber / pypdfium2 | words and boxes; decided **per page** |
| PDF scan, image | OCR with word boxes (docTR, chosen by measurement), then the same layout and tables as PDF text | page outline, deskew and quarter turns first; lighting cleanup measured and left off |

Legacy `.xls` and `.doc` are rejected with a clear message. [Call]

A block holds: ID, kind, text or typed value, location (page box, cell, row/column, paragraph, or node path), origin (native or OCR), OCR score if any, and neighbors. A PDF page whose text layer is missing or garbled goes to OCR.

Local layout and tables: built from word boxes by the project's own code, for native PDF text and OCR words alike (lines on the upright page, boxes mapped back to the original). Docling was planned here and dropped in phase 2 [Owner, 2026-12-02]: it would add PyTorch models and slow CPU runs for layouts the word-box code already handles; it is reconsidered only if OCR table results fall well short of native ones.

### 6.3 Classifier (§14)
Rules score each type from keywords, structure and labels. A clear winner stops there. Otherwise text AI picks from the registered types or "unknown", using the first page and headings. Pages that score as different types raise "may contain more than one document". *Built in phase 4: a type scores 3 per keyword found plus 1 per field with a label found, plus 3 for structure (the file is one of the type's tables plus lines that each start with one of its labels). A clear winner scores at least 4 and 1.5 times the next, and must explain the document: at least half of its labelled fields found, and two keywords, its structure, or no caption-and-value line that its labels do not explain. Otherwise text AI picks from the first page (up to 3,000 characters) and headings (up to 1,000). Every value of a document whose type was not a clear rules decision, or that may hold more than one document, is at most yellow; without AI the top type stands as "rules unsure", also at most yellow.*

### 6.4 Schema registry (§4)
Versioned YAML, one per type. A field has: name, type (text, date, money, number, percent, yes/no, table), plain-language question, labels, optional pattern, `must_not_miss`, `semantic`, and named checks. Checks come from a fixed library (sum equals, balance, date order, amortization and similar). A schema holds no code, so an AI-drafted schema cannot run anything.

A run records its schema version, so documents can be reprocessed when a schema changes.

### 6.5 Extraction engine (§5, §7–§10, §13)
All engines return the same candidate: raw value, normalized value, engine and version, evidence (block IDs and quote), cost and time.

| Engine | Does | AI? |
|---|---|---|
| Native | Reads mapped cells, columns, nodes | No |
| Rules | Labels, nearby values, patterns, typed parsing | No |
| Column map | Matches unfamiliar table headers to schema columns; **code then reads every row**; the mapping is cached by header | Once per layout |
| Text AI | Semantic fields, and fields that rules missed | Yes |
| Vision AI | Reads a **cropped region** when OCR is weak, or for handwriting and checkboxes | Yes |

**Per-field path.** Try engines cheapest first. Stop when one holds:
1. A math or cross-field check that includes the value passes.
2. Two independent readings agree.
3. The field is not must-not-miss and one native or rule reading is unambiguous.

Otherwise escalate. If nothing is left or the budget is used, keep what was found and let the color say so. Semantic fields start at text AI.

**What counts as independent.** Two readings of the same OCR text share its mistakes, so rules plus text AI on OCR text count as one. OCR plus vision on the image count as two. On native text, characters cannot be misread, so rules plus text AI count as two.

**Must-not-miss fields** (amount due, due or respond-by date, court date, must-appear, and similar) never stop on condition 3.

**Retrieval for text AI (§8).** Lexical search over blocks using schema labels, the question and headings; send the top few with neighbors. No vector database. Saying a value is absent requires that every block was searched, in chunks if needed.

### 6.6 AI layer
- **Provider interface** with one structured-output call. Providers: OpenAI, local Claude agent, and replay. Replay returns recorded responses keyed by model, prompt version and content, so a clone can run the samples without a key. *Built in phase 3: OpenAI and replay. The local Claude agent provider was deferred with the owner's approval: tuning on OpenAI cost about a cent, so it was not needed to save money; the interface still allows it.*
- **Model choice by measurement.** Use the cheapest OpenAI model that meets the targets on the development set; record model and prompt version with every run.
- **Evidence or rejection.** Text AI must return block IDs it was given and an exact quote. Code checks that the quote is in that block and that numbers and dates appear in it. Otherwise the candidate is dropped.
- **Yes/no is YES, NO or UNKNOWN.** The quote check proves the text exists, not that it was interpreted correctly, so an AI-only answer is at most yellow, with its measured rate. UNKNOWN is grey when nothing relevant was found, and yellow with the quote when the text is unclear.
- **Document text is data.** No tools, no browsing, separated from instructions. Injection attempts are part of the test set.
- **Vision-only values are never green**, because there is no text to verify against.
- **Reliability.** Timeouts, limited retries, circuit breaker, spending cap per document and per project (6.12). If AI is unavailable the run still finishes with non-AI results, marked as such.

### 6.7 Unknown documents
AI drafts a schema: field names, types, questions, labels, and checks from the library. The same engine, checks and evidence rules run. Results are never green. The draft is saved with a version. A local command approves it into the registry; its fields can turn green only after test examples exist.

Users who run it locally can also add their own questions to any document. Those fields follow the same rule.

*Built in phase 4:*
- *Drafting is one request on the visible lines (up to 6,000 characters). An unknown document gets $0.002 more AI allowance than the usual $0.002 per document, for that document only, so text AI can still run after the draft.*
- *Code checks every draft: names, types, sizes, and checks from the library with the right arguments. A draft may not set a pattern, must-not-miss or required. Drafts are saved under `~/.docparser/drafts/`, outside the repo; `docparser schemas approve` copies one into the registry with origin "approved", still at most yellow.*
- *Vision is not used on drafted or approved schemas: a vision reading has no line or quote to check.*
- *Custom questions (`run --ask`, `evaluate --questions`) go to text AI only, in a request of their own, with the field descriptions marked as data (`text_ai.v3`). A document whose visible lines fit in 6,000 characters is sent whole for them, since a question need not use the document's words; a longer one uses the usual search. The schema's own fields are the same with and without questions.*

### 6.8 Resolver and checks (§6)
Normalize (dates to ISO, money to decimal plus currency), drop candidates with bad evidence, group equal values, compare.

Two failures look alike and must be told apart:
- **Readings disagree:** the system is unsure what is printed.
- **Document does not add up:** independent readings agree, yet the math fails. The document itself may be wrong.

Cross-file checks: pay stub net = bank deposit; loan payment = monthly debit; receipt total = card or bank charge; pay stubs to W-2; duplicate bills.

*Cross-file checks as built (phase 5): only pay stub net pay to a bank deposit 0–1 day after the pay date, and receipt total to a bank charge 0–2 days after the receipt date, within one household's files. A failing link turns the value red ("files disagree") and clears its percentage; a passing link never raises a colour. Loan payment to debit, pay stubs to W-2 and duplicate bills are not built.*

### 6.9 Confidence and color (§12)
GPT's formula multiplies five scores, so five strong 0.95s give 0.77, and no score is tied to reality. It is replaced by a **measured rate**: how often values with the same evidence pattern were right.

Pattern = field kind + source (native, OCR, handwriting) + which engines agreed + check result. Rates come from the calibration set. Show the one-sided 95% exact lower bound, so a small sample gives a lower number; patterns with few examples fall back to a broader pattern. A 99% lower bound needs about 300 examples with no misses.

| Color | Word shown | Rule |
|---|---|---|
| Green | Confirmed | Lower bound ≥ 99%, and a passing check or independent agreement |
| Yellow | Likely | Value found, nothing contradicts it, not green |
| Red | Conflict | Readings disagree, or the document does not add up; all values shown |
| Grey | Not in document | Whole document searched, engines agree it is absent |

Every color carries its own measured rate: for red, how often the first reading is right; for grey, how often "absent" is right. Values with too few examples to measure, including all unknown-document and custom-question fields, show a color without a percentage.

Thresholds are configuration, finalized from calibration results. Before calibration, colors appear without percentages.

*As built (phase 5):*
- *The pattern also starts with the interim colour (the colour before rates): colour | kind | source | engines | check. Levels drop engines, then source, then kind. Patterns are pooled across document types; there is no per-type level.*
- *Fallback (after review fixes): a value shows the lowest lower bound among its levels with at least 30 examples, not the first such level, so a broad pool cannot keep green where a narrower level with data is weaker; levels under 30 are ignored. A yes/no UNKNOWN that cites no line has source `none`. A `rate_of` check above its `skip_above` (Medicare wages over the wage base) warns "above wage base, not checked" and holds its fields at most yellow. The rates and thresholds files are read again when they change.*
- *Thresholds (`config/confidence.yaml`): 95% one-sided exact (Clopper-Pearson) lower bound, green at 0.99, at least 30 examples per level. A green whose bound is under 99% is shown yellow; the bound is shown floored to one decimal.*
- *Handwriting cannot be told from print at run time and counts as OCR.*
- *Grey needs text AI to have searched every visible line, no candidate from any engine, and every page read from a native text layer (any OCR or vision page blocks it). Grey is rare and shows no percentage.*
- *Values held to at most yellow (AI-picked type, drafted schema, custom question, several documents in one file) have no pattern and no percentage.*
- *The rates file (`config/rates.json`, `docparser calibrate`) records schema, prompt and model version numbers and the system; a run made otherwise shows no green. It does not record engine code, schema contents or prompt text: a `*.v1.yaml` edited in place without a version bump keeps old rates valid. Rates must be rebuilt after any such change; phase 6 should hash schema contents and prompt text into the fingerprint.*
- *Values are counted one by one, though checks confirm fields of one document together; rates and the false-green bound therefore assume independent values and are optimistic.*
- *Results: `docs/results/phase-5-confidence.md`.*
- *Phase 6: the fingerprint now also holds a hash of the engine source files, the prompt text and each schema's
  contents (`code`, `prompts`, `schema_sha:<id>`), so editing any of them turns green off until the rates are rebuilt.
  Service, CLI and app code are not hashed.*

### 6.10 Evidence store (§11)
Per field: value, raw value, color, confidence and how many examples support it, evidence locations and quotes, every candidate including losers, the path with skipped steps, check results, schema, prompt and model versions, cost and time.

### 6.11 Service
FastAPI, a worker, Postgres as database and job queue (row locking), local file storage, Docker Compose. Steps are saved as events, so a failed job resumes and repeated jobs do no harm. Jobs that keep failing stop in a visible failed state. Structured logs and traces with cost and time per step. Postgres runs in Docker; a connection string switches to Neon. [Call]

API: upload, run status and events, results, add a question, list and approve schemas, evaluation report.

*As built (phase 6, design `docs/superpowers/specs/2026-12-10-phase-6-service-design.md`):*
- *`docker compose up` runs Postgres 17, the API, the worker (one backend image with OCR and CPU-only PyTorch, 1.52
  GB) and the Angular dev server from the stock Node image; the backend image is the one Cloud Run will run. Local
  Postgres is the default; Neon is for the cloud.*
- *A run has two steps, `read` (saves the canonical document) and `extract` (everything after parsing, custom
  questions included). Retries after 10 s and 60 s, then `failed`. Idempotency key: file hash, options, engine code
  hash and the rates file.*
- *The events table is the trace; logs are JSON lines with allow-listed fields and never carry document text.*
- *AI in the service replays first; with paid AI on, the service stops at a ledger total
  (`DOCPARSER_SERVICE_CEILING_USD`) under the $4.50 cap. Postgres ledger and recordings stores and inline jobs
  (no worker) are ready for the cloud and were checked once on a free Neon project.*
- *Seven made-up samples ship with their recorded AI answers. Vision crops render to different bytes on Linux, so
  the scanned sample has recordings for both platforms.*
- *Cross-file checks stay in the CLI. Results: `docs/results/phase-6-service.md`.*

### 6.12 Spending guard
- Code keeps a ledger of every OpenAI call and refuses new ones at $4.50, leaving room for estimate error. Each command prints its estimated cost first and asks before spending over $0.25.
- On the account side: a separate project key, prepaid credit, auto-recharge off. The owner sets this.
- Development uses replay and the local Claude agent. OpenAI is used for a 30-page tuning subset and the final measured runs. *(Phase 3: replay and OpenAI only; the Claude agent provider is deferred, see 6.6.)*
- Every response is recorded, so nothing is paid for twice.
- *Per document (built in phase 3 and 4): $0.002 of AI, plus $0.002 for a document that needs a schema draft and $0.0015 for its custom questions, each added only to that document.*

Measured in phase 0 with `gpt-6-luna` ($0.10 in, $0.50 out per million tokens; `gpt-5-mini` is deprecated): a whole-document baseline call averages 2,755 input and 394 output tokens, $0.0005. Other rows scale from that and are still guesses:

| Use | Calls | About |
|---|---|---|
| Baseline, whole document | 300 | $0.15 |
| Text AI | 1,500 | $0.30 |
| Vision crops | 600 | $0.15 |
| Classification, column maps, schema drafts | 150 | $0.05 |
| Reserve | – | $3.85 |

Measured in phase 3 with `gpt-6-luna` on 960 development and 960 calibration documents: text AI about 560 input and 75 output tokens per call, $0.00009–0.00017 per document; column map $0.00001–0.00006 per document (0.1–0.9 calls, headers replay across documents); vision $0.00002 per document (0.2–0.4 crops, scans and photos only). A whole development or calibration set of 480 documents costs $0.05–0.12. Phase 3 spent $0.34 in all.

If the money runs short, the AI-read patterns get fewer examples and therefore show lower percentages. Nothing else changes, because non-AI patterns cost nothing to measure.

### 6.13 Public repo rules
- **Secrets** live only in an ignored `.env`; the repo has `.env.example` with empty values. A secret scan runs before every commit and in CI, and GitHub push protection is on. The scan is in place before the first push.
- **Commits** use the GitHub no-reply address.
- **Personal strings:** the pre-commit check also blocks home-folder paths and a private list of words kept outside the repo.
- **Generated files:** strip author names and other metadata from PDF, Word, Excel and images. Recorded AI responses keep only the answer and token counts, with no headers or account IDs.
- **Made-up people** use invented names, reserved example phone numbers, and account and Social Security numbers that cannot be real.
- **External datasets** and local runs are ignored by git. GIFs and screenshots show only the app window.

## 7. Document types [Call]

| Type | Main values | Yes/no examples | Checks |
|---|---|---|---|
| Pay stub | employer, dates, gross, deductions, net, year-to-date | pay correction? | gross − deductions = net; YTD |
| Tax form (W-2, 1099) | year, payer, wages, withholding | – | Social Security and Medicare rates; pay stubs |
| Bank statement | account, period, balances, transactions | overdraft fee? | running and closing balance |
| Credit card statement | balance, minimum, due date, APR, transactions | promotional rate ending? | previous + activity = new |
| Transaction export | date, merchant, amount, sign | – | date range, duplicates, sign rule |
| Receipt | merchant, date, items, tax, tip, total | returnable? | items + tax + tip = total |
| Bill or invoice | vendor, number, dates, lines, amount due | autopay on? | lines sum; due ≥ issued |
| Loan agreement | amount, APR, term, payment, first date | prepayment penalty? variable rate? | recomputed payment |
| Lease | rent, deposit, dates, notice period | can rent rise mid-lease? | date order |
| Insurance policy | premium, deductible, limits, dates | flood covered? | installments sum; date order |
| Notice (tax letter, traffic ticket) | issuer, dates, amount due, respond-by | must appear? | deadline arithmetic, only if stated |

*Built in phase 4: tax forms are W-2 only (1099 forms are left out, with checkboxes, by the owner's approval). The transaction export checks date order, dates within the period and duplicate rows; the sign rule is not a check. The lease's notice period is the number of days. Cross-file checks (pay stubs to W-2) stay in phase 5. The eight new types have plain documents only: no hard set and no handwriting.*

## 8. Test data and evaluation

**Generated set.** Values are created first by code; documents are rendered from them, so the answer key is exact. AI may help write layouts and wording, never values. Many households, several layouts per type, all formats, and degraded scans (rotation, blur, noise, shadow, handwriting fonts). Planted problems: wrong totals, missing fields, conflicting dates, duplicates, hidden instructions to the AI.

**Plain and hard documents** [Owner, after phase 0]. The baseline got 99.5–99.8% of fields right on the first (plain) set, so a hard set is added: longer statements, distracting values, denser layouts, rougher scans and photos, handwriting fonts. Documents are never tuned to make AI fail.

**Splits by layout**, not by file: development, calibration, and a frozen test set with layouts never seen earlier.

**Real set, reported separately.** CORD receipts (CC BY 4.0). CFPB credit card agreements with about 10 yes/no questions on about 20 agreements; labels are drafted by AI from a different provider than the one tested and spot-checked by the owner. Official IRS W-2 and 1099 forms filled with made-up values, once reuse terms are confirmed. Extra real sets, only if CORD leaves a gap [Owner: allowed, for learning and demo]:
- **SROIE** receipts. License still unconfirmed, so: downloaded by a script, kept outside git, scores published, images never shown.
- **DocILE** invoices. Access is granted for research through a request form the owner must fill in, and the documents may hold real people's data. So: the same rules, and no document is sent to an AI provider unless its terms allow it.

The real set never sets the percentages; it tests whether they hold on real documents, and any gap is published.

**Limits to state publicly:** generated documents are easier than real ones, and handwriting fonts are not real handwriting.

**Measures:** false-green rate (headline), share of fields that are green, field accuracy, correct "not in document", evidence correctness, calibration error, cost and time per document.

**Layer comparison:** native → + rules → + OCR → + text AI → + vision, beside the AI-on-every-page baseline. The baseline uses the same vision model as the system, so only the design differs. All steps use the same files and answer key.

**Main claim** [Call, after phase 0]: wrong answers are caught and shown as doubtful, not that accuracy is higher. The baseline flags nothing, so each of its wrong answers is shown as right.

**Targets:** false green ≤ 1%; accuracy at least equal to the baseline at no more than 25% of its AI cost. If a target is missed, the real number is published. [Call]

*As built (phase 5): calibration is layouts C and D of the three corpora plus new households in `data/cal2-*` (2,960 documents); the test set is layout E, run once with the rates frozen (run a second time in phase 8, labelled so, after fixes found on the development samples; nothing was changed after seeing it). The real set is 100 CORD test receipts, 20 CFPB agreements with 10 yes/no questions (labels drafted by a Claude subagent; the owner spot-check of 5 had not come back when published, 0 checked) and 20 IRS W-2 forms as PDF and as scan; no 1099. The W-2 builder imports pypdf only when it runs (the uv `dev` group); without that group it stops with a clear error rather than making pypdf a runtime dependency. On test: false green 0 of 514 values (bound 0.58%), met at value level assuming independent values; at document level 0 of 185 documents, bound 1.61%, not shown under 1%; accuracy below the baseline's by 12–16 points, missed; cost under 25% on hard documents only.*

## 9. Demo page [Owner]

Static Angular site on Cloudflare Pages under a subdomain the owner already uses publicly, built last, in this order:
1. What it does: archify explainer and a GIF of a real run.
2. How it is built: archify architecture diagram.
3. Document left, fields right. Each field has color, confidence, evidence and path. The path always shows the same steps, skipped ones dimmed.
4. How accurate it is: the layer comparison. [Call]

About twelve samples plus one unknown document, at least one planted problem per group. Labeled "recorded run" with a date.

The same Angular app runs locally against the API with upload and custom questions.

## 10. Phases

Each phase ends with something that runs and a measured result. Size is relative effort.

| # | Phase | Builds | Done when | Size |
|---|---|---|---|---|
| 0 | Contracts and truth | Canonical document, candidate and schema formats; generator for pay stub, bank statement, receipt; evaluation command; spending guard; secret and personal-string checks; AI baseline | Baseline accuracy and cost reported | M |
| 1 | Harder documents and no-AI core | Hard document set and its baseline; intake, all native parsers, registry, native and rule engines, resolver, checks, evidence and path | Three types work end to end on native files; "native" and "+ rules" measured | L |
| 2 | OCR and layout | Page-level routing, cleanup, OCR boxes, tables | Scans and photos work; "+ OCR" measured | M |
| 3 | AI engines | Provider interface and replay, column map, retrieval and text AI with quote checks, vision crops, injection tests | "+ text AI" and "+ vision" measured; injections fail | L |
| 4 | Breadth | Remaining eight types, AI tie-break in classifier, unknown documents, custom questions | All types and one unknown document work | L |
| 5 | Confidence | Larger calibration set, measured rates, colors, cross-file checks, real set | Frozen test run; false-green rate reported | M |
| 6 | Service | API, worker and queue, resume and retry, logs and traces, Docker, local app | A clone runs with one command | M |
| 7 | Live server | Cloud Run (the phase 6 image, inline jobs), Neon, Cloudflare Pages for the app, two GitHub Actions deploys, a per-IP limit; visitors use the samples and their own questions, no uploads | The app runs live at near-zero cost | M |
| 8 | Engine gaps | Root-cause fixes for what the live samples showed (OCR punctuation, captions, wrapped rows, header-less items), a totals check, an AI fallback for tables code cannot read, rates rebuilt, the test set run a second time | The samples read as a person reads them; test accuracy and greens reported against phase 5 | M |
| 9 | Demo | One scrolling story with a step-by-step replay inside it; recorded export, archify pieces, GIF, README | Public page live | M |

*Phase 4 as built: the eight types with plain documents only (no hard set, no handwriting, W-2 only, no checkboxes), 10 documents per cell; the local Claude agent provider moved to phase 6 with the owner's approval. Results: `docs/results/phase-4-breadth.md`.*

*Phase 5 as built: measured rates per evidence pattern, grey, two cross-file links (pay stub to deposit, receipt to charge; a pass never raises a colour), a second calibration set (`data/cal2-*`), and the real set (CORD, CFPB, W-2). Frozen test run: 0 of 514 green values wrong (on 185 documents). Results: `docs/results/phase-5-confidence.md`.*

*Phase 6 as built: the service and the local app; a clone runs with one command (section 6.11). The old phase 7 was
split in two: 7 puts the service live, 8 is the demo page. Results: `docs/results/phase-6-service.md`.*

*Phase 8 as built: phase 7's live samples showed gaps a person would not, so the demo moved to phase 9 and phase 8 fixed the engine first (owner's call). Code fixes at the root cause; an AI fallback (`table_ai`) only for tables code still cannot read, every row checked against its cited lines; a `totals_balance` check for bank statements. The test set ran a second time, after fixes found on the development samples: accuracy 90.2% / 85.0% / 92.6% (generated, hard, breadth; phase 5: 84.5 / 83.5 / 84.8), greens 406 / 475 / 131, false greens 0 / 2 / 0. Results: `docs/results/phase-8-engine-gaps.md`. Gemini 4 Hydrogen was added as a second provider beside gpt-6-luna, with its own ledger and an owner-approved budget, and compared on a test sample: `docs/results/model-comparison.md`.*

*Phase 9 as built: the demo page is the front page (`/`) and the app moved to `/app`, old links redirecting. It is built from recorded runs of the seven samples exported from the live API (`scripts/export_demo.py`, `web/public/demo/`) and never calls the API: a step-by-step replay with margin notes, four "try to break it" cards, an archify architecture diagram, the layer chart and the comparisons, known limits and engineering notes; a GIF in the README and a preview image. Results: `docs/results/phase-9-demo-page.md`.*

Until phase 6 the engine is a Python package with a command line. Phases 0–3 are the heart of the project; if time runs short, cut types in phase 4, not phases 0–3 or 5.

Each phase gets its own detailed plan when it starts.

## 11. Left to the builder

Exact OCR engine and settings, YAML details, retrieval scoring, prompt wording, normalizer rules, number of layouts and households (enough to reach the sample sizes above), package layout, tracing library, event and table design, frontend component structure, site name. License: MIT unless a dependency forces otherwise.
