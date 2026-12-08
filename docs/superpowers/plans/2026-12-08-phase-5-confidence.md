# Phase 5: Confidence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the interim colours with measured ones. Every value carries the rate at which values with the same evidence pattern were right on calibration, green needs a 99% lower bound, grey says "not in document" when the whole document was searched, files of one household are checked against each other, and the frozen test set and a real set are run once and published, with the false-green rate as the headline.

**Architecture:**
- **The resolver keeps deciding colours as now** (the "interim colour"), and also records each value's **evidence pattern**: colour, field kind, source, the engines that agreed, and the check result.
- **A rates file** (`config/rates.json`), built from calibration runs by a new `docparser calibrate` command, counts right and total per pattern. Applied after the existing yellow cap, it:
  - attaches a `Confidence` (exact one-sided 95% lower bound, support, pattern level used) to every value it can measure;
  - lowers green to yellow when the lower bound is under 99% or the pattern has too few examples.
- **Grey** comes from text AI searching every visible line of a document and finding no value, with nothing else read.
- **Cross-file checks** compare results of several files (pay stub net pay against bank deposits, receipt totals against bank charges). A mismatch turns both values red; a match never raises a colour in this phase.
- **More calibration documents** come from new households in layouts C and D, in new folders, so the existing corpora stay byte-identical.
- **The real set:**
  - CORD receipts and IRS W-2 forms filled with made-up values become corpora in the same manifest and truth format, kept outside git.
  - CFPB card agreements get yes/no questions whose answers are drafted by Claude, not by the provider under test.

**Owner to approve:**
1. **Scope, to keep the phase at size M:**
   - **Cross-file checks:** only the two links the generator already makes (pay stub to bank deposit, receipt to bank charge).
     - Loan payment to monthly debit, pay stubs to W-2 and duplicate bills are cut: their documents come from different corpora with unrelated households.
     - A passing cross-file check never makes a value green in this phase. Only a failing one changes a colour (to red).
   - **Phase 4 backlog carried in:** only the five must-dos from the final review, the bank CSV / transaction export confusion, the export XML sign attribute, and the ten held-out wording overlaps.
     - Left for later and published as limits: month/day table dates, unread table rows on layout C, box grids with the value above the caption, retrieval on long documents.
   - **Real set:** CORD receipts (test split, 100), about 20 CFPB card agreements with 10 yes/no questions, and 20 IRS W-2 forms filled with made-up values. No SROIE or DocILE.
2. **Who labels the CFPB agreements:**
   - The answers are drafted by a Claude subagent dispatched by the controller (a different provider from the OpenAI model under test, at no API cost) and saved outside the repo.
   - **The owner spot-checks 5 agreements (50 answers)** before the real-set run; the results doc states how many were checked and how many changed.
3. **IRS W-2 forms need a form filler:** `pypdf` in the `dev` dependency group only (never imported by `src/docparser`). IRS forms are US government works and free to reuse. The alternative is to cut the W-2 real set.
4. **Phase budget: at most $1.00**, so `uv run docparser budget` ends at or below **$2.19** (it is $1.1854 now). Estimate:

   | Item | Estimate |
   |---|---|
   | Carried fixes and re-recordings on development | $0.05 |
   | New calibration documents | $0.35 |
   | Existing calibration on final code (mostly replay) | $0.05 |
   | Frozen test run, all three corpora | $0.18 |
   | Baseline on a test sample | $0.06 |
   | Real set | $0.08 |

   - Approving the plan approves spending within this limit.
   - `--yes` is passed only while the limit holds; the executor stops and reports before crossing it.

**Tech Stack:** Unchanged: Python 3.12, uv, typer, pydantic, pdfplumber and pypdfium2, docTR, and the OpenAI provider with recordings and the ledger. `pypdf` in the dev group (owner approval 3). The exact binomial bound is written in plain Python (no scipy).

**Spec:** [2026-11-30-doc-parser-design.md](../specs/2026-11-30-doc-parser-design.md). Relevant sections:
- 6.8: cross-file checks;
- 6.9: confidence and colour;
- 6.10: evidence store;
- 8: real set, measures and targets;
- 10: the phase 5 row.

Read [docs/results/phase-4-breadth.md](../../results/phase-4-breadth.md) first: its numbers are the starting point.

## Global Constraints

- **Testing:** no unit tests or automated suites (owner's rule). Each task ends with check commands whose expected output is stated; check scripts stay in `.superpowers/` and are not committed.
- **Use `uv`.** No new runtime dependencies. No PyMuPDF. No paid document AI.
- **Public repo:**
  - Only made-up names, companies, addresses and numbers. `uv run python scripts/check_public.py --all` must pass.
  - **Real documents never enter git.** They and their labels live under `~/.docparser/real/`.
  - The repo and the results doc never name a CFPB issuer, a CORD merchant or any real person; real-set results are published as scores only.
  - Never copy wording from `generator/labels.py` held-out lists into a schema.
- **Held-out rule:**
  - Schemas and rules come from development layouts (A, B) only.
  - **Calibration (C, D, old and new documents) sets the rates.** It runs on final code, in Task 9, once the engine changes are done. After Task 9 only the rates file and the results doc change.
  - **The test set (E) runs once, in Task 10, with the rates frozen.** No code, schema, prompt, threshold or rates change after it, apart from the results doc.
  - The real set never sets rates or thresholds (spec 8); it is run once, in Task 10.
- **Existing corpora:** `data/generated`, `data/hard` and `data/breadth` are not regenerated and their documents never change.
- **Spending (spec 6.12):**
  - Every paid command prints its estimate first.
  - OpenAI is used only on tuning subsets, the measured runs and the real set. Everything else replays.
  - The ledger must end at or below $2.19.
- **Never green without measurement (spec 6.9):**
  - Green needs a lower bound of at least 99% on its pattern, and a passing check or independent agreement.
  - Values that cannot be measured show a colour without a percentage and are never green: unknown documents, custom questions, documents whose type was not a clear rules decision, and patterns with too few examples.
- **Spec 2 anti-goal:** AI never invents a value. Grey is only claimed when the whole document was searched.
- **Logs never carry document text.** This also applies to the real set: notes and reports carry field names, counts and file ids only.

## Review Focus

1. **A pattern with too few calibration examples:**
   - expected: the value shows its colour without a percentage and is never green;
   - a broader pattern is used only when it has enough examples.

   (Task 5 check)
2. **A stale or missing rates file** (no `config/rates.json`, or one built for other schema or prompt versions):
   - expected: a warning names what differs;
   - no value is green;
   - every value shows its colour without a percentage;
   - nothing crashes.

   (Task 5 check)
3. **A document text AI only partly saw:**
   - Examples: a long document sent through retrieval, a scan with a page OCR could not read, or a page of hidden text.
   - expected: a missing value is never grey; it has no colour, as today.

   (Task 4 check)
4. **The same amount twice across files** (two pay stubs with equal net pay and one deposit, or two equal receipts and one charge):
   - expected: one-to-one matching, so one stub matches and the other is reported unmatched (red);
   - no deposit is used twice.

   (Task 6 check)
5. **Real documents carrying real people's data:**
   - expected: no file, label, quote or line text from the real set appears in git, in a committed report, or in a log line;
   - the CFPB pick skips any agreement whose text matches the private word list, without copying the list.

   (Task 7 and Task 8 checks)

## File Structure

```
src/docparser/resolve/patterns.py        evidence pattern of a field result; levels from specific to broad
src/docparser/confidence/rates.py        exact lower bound, rates file read/write, apply_rates
src/docparser/checks/crossfile.py        cross-file checks over several RunResults
src/docparser/realset/cord.py            CORD download and conversion to a corpus (outside git)
src/docparser/realset/w2.py              IRS W-2 filled with made-up values (dev group: pypdf)
src/docparser/realset/cfpb.py            CFPB agreement pick, text extraction, label file layout
config/confidence.yaml                   thresholds: confidence 0.95, green_lower_bound 0.99, min_support 30
config/rates.json                        built by `docparser calibrate` (no document text)
config/real_questions.yaml               the 10 agreement questions (generic wording)
docs/results/phase-5-confidence.md
```

---

### Task 1: Carried fixes: checks, rules and registry

**Files:**
- Modify: `checks/library.py`, `checks/signatures.py`, `resolve/resolver.py`, `engines/rules.py`, `registry/model.py` (or wherever `read_schema` lives), `registry/draft.py`.

**Steps:**

- [ ] **Step 1: `rate_of` tolerance.** `part` passes within `max(0.01, |base × rate / 100| × 0.001)`. This covers per-paycheck rounding on real W-2s.
  - Additional Medicare Tax stays out of the check: the schema's `rate_of` for medicare stays at 1.45 and is skipped when medicare wages exceed 200,000.
- [ ] **Step 2: `no_duplicates` warns, never reds.**
  - Add `WARN_ONLY = {"no_duplicates"}` in `checks/signatures.py`.
  - A failing warn-only check keeps the field at most yellow, with path detail "possible duplicate rows: rows 4 and 9". It never makes a field red and never confirms.
- [ ] **Step 3: Box prefix.**
  - A box mark is stripped only when it is a box number (1–2 digits, optionally with one letter, such as `12a`) or a single **uppercase** letter followed by a space or a period.
  - A cell starting with "a " keeps its text. If a stripped cell gives no anchored value, the sentence fallback still runs.
- [ ] **Step 4: `read_schema` refuses `custom: true`** on any schema file, with the message "custom is set by --ask only".
- [ ] **Step 5: `approve` privacy step.**
  - `docparser schemas approve` prints the drafted keywords and labels.
  - It runs the same private-word scan `scripts/check_public.py` uses against them (call it as a function; never copy the list).
  - It refuses to write when a word matches, naming the field, not the word.
- [ ] **Step 6: Check.**
  - `--provider replay` on development for all three corpora with `--system vision --classify`: wrong green stays 0. The only value changes are on loan and lease sentence fields (Step 3) and duplicate-row tables (Step 2).
  - Count those changes.
  - A made-up schema file with `custom: true` is refused.
  - A made-up draft carrying a word from the private list is refused by `approve`. Use a scratch `DOCPARSER_HOME` with a scratch list.
- [ ] **Step 7: Commit** `fix: carried checks, box prefix and approve privacy`

### Task 2: Carried fixes: classifier, export sign and held-out wording

**Files:**
- Modify: `classify/classifier.py`, `parsers/` (XML), `engines/tables.py`, `schemas/*.v1.yaml`.

**Steps:**

- [ ] **Step 1: Bank CSV against transaction export.**
  - The structure term also scores a type's balance fields: a table header or a line label matching `opening_balance` / `closing_balance` labels gives `bank_statement` the structure point.
  - When the rules are unsure between exactly these two types and the file has a running-balance column, the rules decide `bank_statement` (`by = "rules"`). The rule comes from the bank schema's own field labels, not from calibration wording.
  - Tune on development only.
  - Calibration is not run here: it is re-run as a whole in Task 9, and the test set judges.
- [ ] **Step 2: Signs carried in XML attributes.**
  - An XML row whose amount element or row element has a `type`, `kind` or `direction` attribute uses it with the schema column's `in_labels` / `out_labels` (as the table engine already does for a direction column).
- [ ] **Step 3: Held-out wording.** Replace the ten labels and keywords listed in the phase 4 results doc (Classifier section) with wording printed by development layouts A or B. Check with the phase 4 overlap script idea:
  - exact phrase overlap with any type's held-out wording: 0;
  - whole-word overlap of keywords: listed in the report.
- [ ] **Step 4: Check.**
  - Development replay with `--system vision --classify` on all three corpora: wrong green 0, and rules decisions wrong 0.
  - Classifier accuracy is at least phase 4's development numbers.
  - Re-record only what changed, with `--provider openai`, estimate first (at most $0.05 for Tasks 1–2 together).
- [ ] **Step 5: Commit** `fix: bank CSV rule, XML signs and held-out wording`

### Task 3: More calibration documents

**Files:**
- Modify: `generator/corpus.py`, `cli.py` (`generate --layouts`).

**Interfaces:**
- Produces:

```python
def build_corpus(seed: int, per_cell: int, out: Path, difficulty: Difficulty = "plain",
                 kind: Literal["core", "breadth"] = "core", layouts: tuple[str, ...] = LAYOUTS) -> int
# CLI: docparser generate --seed 20261208 --layouts C,D --out data/cal2-plain   (also --difficulty hard, --kind breadth)
```

**Steps:**

- [ ] **Step 1: Layout filter.** With `layouts`, only those layouts are built. The manifest and truth format is unchanged. The default builds all five layouts, so existing corpora reproduce byte-identically (check by regenerating `data/generated` to a scratch folder and comparing hashes).
- [ ] **Step 2: Generate.** All with seed `20261208`, layouts C and D:
  - `data/cal2-plain` (core, 20 per cell);
  - `data/cal2-hard` (core hard, 20 per cell);
  - `data/cal2-breadth` (breadth, 10 per cell).

  That is about 480 + 480 + 520 documents.
- [ ] **Step 3: Check.**
  - No household id in the new corpora appears in any existing corpus (compare truth `household` sets).
  - The OCR cache is warmed with `--system ocr` (free).
  - The folders are git-ignored like `data/generated`.
- [ ] **Step 4: Commit** `feat: generate chosen layouts; second calibration set`

### Task 4: Evidence patterns and grey

**Files:**
- Create: `resolve/patterns.py`.
- Modify: `engines/base.py`, `engines/text_ai.py`, `resolve/resolver.py`, `resolve/colors.py`, `contracts/result.py`, `evaluation/trust.py`.

**Interfaces:**
- Produces:

```python
# engines/base.py
class EngineRun(Model): ...; absent: list[str] = []      # fields this engine searched every visible line for and found no value
# contracts/result.py
class FieldResult(Model): ...; pattern: list[str] = []    # evidence pattern levels, most specific first; [] = not measurable
# resolve/patterns.py
def source_of(result: FieldResult, document: CanonicalDocument) -> Literal["native", "ocr", "vision", "none"]
def pattern_levels(result: FieldResult, document: CanonicalDocument) -> list[str]
# e.g. ["green|money|native|rules+text_ai|check_pass", "green|money|native|check_pass", "green|money|check_pass", "green|check_pass"]
```

**Steps:**

- [ ] **Step 1: Absence.**
  - Text AI adds a field to `EngineRun.absent` when it answered null, the lines sent were every visible line of the document (`len(lines) == searched == all visible lines`), and the document has no page that needs OCR and was not read.
  - Retrieval subsets never count.
- [ ] **Step 2: Grey.** A field is grey (`Reason.not_in_document`) when all of these hold:
  - no engine has an accepted candidate;
  - text AI marked it absent;
  - the document is not capped by the classifier, a draft or a custom field;
  - no check needs the value (a check with `zero_if_absent` naming the field is fine).

  Update the `colors.py` docstring: grey exists now.
- [ ] **Step 3: Patterns.** `pattern_levels` is computed for every field the cap did not touch; capped fields get `[]`. Its parts:
  - **colour:** after the cap;
  - **kind:** the field type;
  - **source:**
    - `native` when the chosen reading's evidence is on native text;
    - `ocr` when it is on OCR blocks;
    - `vision` when only vision read it;
    - `none` for grey.

    Handwriting cannot be told from print at run time; it counts as `ocr`, and the results doc says so.
  - **engines:** the sorted engines whose accepted candidates equal the chosen value;
  - **check:**
    - `check_pass`: an equality covering the field passed;
    - `check_fail`: any covering check failed;
    - `warn`: only a warn-only check failed;
    - otherwise `no_check`.

  Levels drop engines, then source, then kind.
- [ ] **Step 4: Evaluation.** `measure` counts grey in "correct not in document" and "invented" as today. A new section "Patterns" lists the top 20 patterns by count, with right, total and the lower bound.
- [ ] **Step 5: Check.**
  - Development replay, all three corpora, `--system vision --classify`:
    - grey count;
    - grey right share (expected at least 98%; every wrong grey listed with its cause);
    - wrong green still 0.
  - Review Focus 3:
    - a long development lease whose value is missing shows no colour, not grey;
    - a hard scan with one page blanked to fail OCR shows no grey on that document.
- [ ] **Step 6: Commit** `feat: evidence patterns and grey`

### Task 5: Measured rates

**Files:**
- Create: `confidence/rates.py`, `config/confidence.yaml`.
- Modify: `pipeline.py`, `cli.py` (`calibrate`, `--rates`), `evaluation/trust.py`, `contracts/result.py` (Confidence unchanged in shape).

**Interfaces:**
- Produces:

```python
def lower_bound(right: int, total: int, confidence: float = 0.95) -> float   # exact one-sided Clopper-Pearson; 0.0 when total == 0
class Rates(Model):
    fingerprint: dict[str, str]          # schema id -> version, prompt ids -> version, model id
    counts: dict[str, tuple[int, int]]   # pattern level -> (right, total)
    runs: list[str]                      # calibration run folders it was built from
def build_rates(rows: list[Row], fingerprint: dict[str, str]) -> Rates
def apply_rates(result: RunResult, rates: Rates | None, thresholds: Thresholds) -> RunResult
# CLI: docparser calibrate runs/a runs/b ... --out config/rates.json
#      docparser evaluate/run ... --rates config/rates.json | --rates none   (default: config/rates.json if present)
```

**Steps:**

- [ ] **Step 1: The bound.** Find p with P(X ≥ right | total, p) = 1 − confidence by bisection over a log-space binomial tail (`math.lgamma`).
  - Pin these values in the check script:
    - `lower_bound(299, 299) ≥ 0.99 > lower_bound(298, 298)`;
    - `lower_bound(0, 10) == 0.0`;
    - `lower_bound(95, 100)` is within 0.001 of 0.9024.
- [ ] **Step 2: Build.**
  - A value is "right" when its outcome is `correct` or `correct_absent`.
  - A red value is right when its chosen first reading is right.
  - Fields with `pattern == []` and errored runs are skipped.
  - Every level of every value is counted.
- [ ] **Step 3: Apply.** Runs in the pipeline after `finish`. For each field with a pattern:
  - **Level:** use the first level with `total ≥ min_support`.
  - **With a level:** set `Confidence(rate=lower_bound, support=total, pattern=level)`.
  - **Without a level:** no confidence; green becomes yellow, and the path's `cap` step says "too few calibration examples".
  - **Green with a bound under `green_lower_bound`:** becomes yellow, and the path says "measured rate 97.8% (n=412) is below 99%".
  - **Fingerprint:** when the rates' fingerprint differs from the running schema, prompt or model versions, rates are not used for that schema. Every green there becomes yellow, and one run warning names the difference.
  - **No rates file** (the default path is missing): no percentages, the run warns `no_rates`, and **no value is green.**
  - **`--rates none`:** the interim colours, exactly as before this task, with no percentages and the warning `interim_colours`.
    - Calibration runs (Task 9) use it, because rates are counted on the interim colour's pattern.
    - Comparisons with phase 4 use it too.
    - `apply_rates` always looks up the pattern of the interim colour.
  - Thresholds live in `config/confidence.yaml`: `confidence: 0.95`, `green_lower_bound: 0.99`, `min_support: 30`.
- [ ] **Step 4: Report.**
  - `evaluate` prints, per colour: count, right share and the mean shown rate.
  - **Calibration error:** the count-weighted mean of |shown rate − observed right share| per pattern level used, and the share of values whose observed right share is below their shown lower bound.
  - **False-green rate:** wrong green / green, with its exact one-sided 95% upper bound.
- [ ] **Step 5: Check.**
  - Build a rates file from **development** runs (scratch file only; the committed rates come from calibration in Task 9) and apply it on a development replay. Green can only fall, and each fall names its reason.
  - Review Focus 1: a made-up rates file with every pattern under 30 examples means no green and no percentages.
  - Review Focus 2: no rates file, and one with a changed prompt version: a warning, no green, no crash.
- [ ] **Step 6: Commit** `feat: measured rates and calibrate command`

### Task 6: Cross-file checks

**Files:**
- Create: `checks/crossfile.py`.
- Modify: `contracts/result.py` (`Reason.files_disagree`), `cli.py` (`run FILE...`, `evaluate --cross-file`), `evaluation/trust.py`.

**Interfaces:**
- Produces:

```python
class CrossFileResult(Model):
    check: Literal["pay_to_deposit", "receipt_to_charge"]
    passed: bool
    source: tuple[str, str]              # (document id, field) on the pay stub or receipt
    target: tuple[str, int] | None       # (bank document id, transaction row index) matched, None if unmatched
    detail: str                          # amounts and dates only, never descriptions
DEPOSIT_DAYS = 3; CHARGE_DAYS = 5        # verify against generator/bank_statement.py and set to what it uses
def cross_file(results: list[RunResult]) -> tuple[list[CrossFileResult], list[RunResult]]
```

**Steps:**

- [ ] **Step 1: Matching.** For every pay stub (`net_pay`, `pay_date`) and receipt (`total`, `date`) whose date falls in a bank statement's period:
  - find an unused transaction row with the same amount (a credit for pay, a debit for a receipt) within the day window;
  - match one-to-one, in date order (Review Focus 4).
- [ ] **Step 2: Colours.**
  - **Unmatched:** the source field turns red with `Reason.files_disagree`, and the path gets a `checks` step "no deposit of 1,234.56 within 3 days in statement 2026-04".
  - **Matched:** a `CheckResult` is added to both sides, and colours stay.
  - Results with an error or an unread value are skipped.
- [ ] **Step 3: CLI.**
  - `docparser run A B C` runs each file, then the cross-file checks, and prints them after the per-file results.
  - `evaluate --cross-file` groups documents by truth `household` and reports per check: links tried, matched, unmatched, and unmatched where the truth also does not match.
- [ ] **Step 4: Check.**
  - Plain and hard development replays: unmatched only where a value was misread (list each).
  - Planted in scratch copies:
    - a changed deposit amount gives one red;
    - Review Focus 4 (two equal stubs, one deposit) gives one match and one red.
- [ ] **Step 5: Commit** `feat: cross-file checks`

### Task 7: Real set: CORD receipts and IRS W-2 forms

**Files:**
- Create: `realset/cord.py`, `realset/w2.py`.
- Modify: `cli.py` (`docparser realset cord|w2 --out ~/.docparser/real/<name>`), `evaluate` (split `real`), `pyproject.toml` (dev group `pypdf`).

**Steps:**

- [ ] **Step 1: CORD.**
  - Download the CORD v2 test split (100 receipts, CC BY 4.0) with the standard library (the Hugging Face dataset-server rows API, or the dataset's parquet over HTTPS if a reader is already installed). Fail with a clear message if neither is reachable.
  - Map its ground truth to the receipt schema:
    - `total`, `subtotal` and `tax` where CORD labels them;
    - item names and prices as the items table.
  - Fields CORD does not label (merchant, date) are left out of scoring: `TruthField` absent from the truth, not "absent from the document".
  - Write images and `manifest.json` / truth files in the corpus format, split `real`, under `~/.docparser/real/cord/`.
- [ ] **Step 2: W-2.**
  - Download the current fillable `fw2.pdf` from irs.gov and fill 20 forms with made-up values from `generator/tax_form.py` households.
  - Write each as the filled PDF plus a 200 dpi scan rendered through the existing degrade pipeline, with truth, under `~/.docparser/real/w2/`.
- [ ] **Step 3: Check.**
  - `evaluate --corpus ~/.docparser/real/cord --split real --system ocr` runs free and reports.
  - The same for `w2`.
  - `git status` shows no real file.
  - The OCR cache is warm.
- [ ] **Step 4: Commit** `feat: real set builders for CORD receipts and IRS W-2 forms`

### Task 8: Real set: CFPB card agreements

**Files:**
- Create: `realset/cfpb.py`, `config/real_questions.yaml`.
- Modify: `cli.py` (`docparser realset cfpb`), `evaluation/trust.py` (questions on an unregistered type).

**Steps:**

- [ ] **Step 1: Pick.**
  - Download the CFPB credit card agreement archive (the most recent quarter).
  - Pick 20 agreement PDFs by a fixed seed, skipping any whose text matches the private word list (Review Focus 5; read the list through the same function as `approve`).
  - Store them under `~/.docparser/real/cfpb/` with ids `cfpb-001`…; the issuer is never written to a name, a log or a report.
- [ ] **Step 2: Questions.** `config/real_questions.yaml` holds 10 generic yes/no questions under type `card_agreement`:
  - an annual fee;
  - a penalty APR;
  - a foreign transaction fee;
  - a balance transfer fee;
  - a cash advance fee;
  - a late payment fee;
  - a minimum interest charge;
  - a grace period on purchases;
  - an arbitration clause;
  - the issuer may change terms.
- [ ] **Step 3: Labels, by the controller.** The controller dispatches one Claude subagent (no OpenAI) that:
  - reads each agreement's extracted text and answers each question YES, NO or UNKNOWN, quoting the deciding sentence;
  - writes `~/.docparser/real/cfpb/labels.yaml`.

  The controller then asks the owner to spot-check 5 agreements, and records the count checked and changed. The implementer does not draft labels.
- [ ] **Step 4: Scoring.** `evaluate --corpus ~/.docparser/real/cfpb --split real --classify --questions config/real_questions.yaml` scores the answers. Documents are unknown, so they get a drafted schema plus questions, all at most yellow.
- [ ] **Step 5: Check.**
  - A replay dry run lists the 20 documents and 200 questions.
  - `git status` shows no real file.
  - `check_public --all` is clean.
- [ ] **Step 6: Commit** `feat: CFPB agreement real set with yes/no questions`

### Task 9: Calibrate

**Steps:**

- [ ] **Step 1: Runs on final code.** `--system vision --classify --rates none`, with `--provider openai`, estimate first, over:
  - calibration of `data/generated`, `data/hard` and `data/breadth`;
  - all of `data/cal2-plain`, `data/cal2-hard` and `data/cal2-breadth`.

  Existing calibration documents mostly replay. Stop before the phase total would pass $1.00 minus the Task 10 estimate.
- [ ] **Step 2: Build and freeze.**
  - `docparser calibrate <the six runs> --out config/rates.json`.
  - Thresholds stay as in `config/confidence.yaml` unless the calibration report shows a reason. Any change is a ledgered ruling with its effect on green share and on calibration false green.
- [ ] **Step 3: In-sample report** (calibration with the rates applied, replay):
  - green share;
  - false green with its upper bound;
  - patterns that reach 99%;
  - patterns that fall back.

  This is labelled in-sample.
- [ ] **Step 4: Commit** `feat: rates from calibration`

### Task 10: Frozen test run and real set, measured and published

**Files:**
- Create: `docs/results/phase-5-confidence.md`.
- Modify: spec 6.8, 6.9, 8 and 10 where the build differs.

**Steps:**

- [ ] **Step 1: The test set, once.**
  - `--system vision --classify` with the committed rates on the test split of `data/generated`, `data/hard` and `data/breadth`, `--provider openai`, estimate first.
  - The baseline on a 60-document test sample.
  - `evaluate --cross-file` on plain and hard test.
- [ ] **Step 2: The real set, once.** CORD (`--system vision --type receipt` and `--classify`), W-2 (`--system vision --classify`), and CFPB questions.
- [ ] **Step 3: Result document.**
  - **Headline:** false-green rate on the frozen test set with its exact upper bound, against the 1% target.
  - **Per colour:** the measured rate shown against the observed right share (calibration error).
  - **Also:**
    - green share and accuracy, against phase 4 and against the baseline (accuracy and cost targets met or missed with the real number);
    - layer comparison on test;
    - grey (right share);
    - cross-file results;
    - real set results reported separately as scores only, with the generated-to-real gap and the CFPB spot-check count;
    - stated limits (spec 8);
    - the phase 4 backlog still open;
    - what is left for phase 6.
- [ ] **Step 4: Check.**
  - A replay rerun gives identical numbers at $0.
  - `uv run docparser budget` is at most $2.19.
- [ ] **Step 5: Final checks and commit** `feat: confidence measured`

```bash
uv run ruff check . && uv run docparser schemas check && uv run python scripts/check_public.py --all && uv run pre-commit run --all-files && uv run docparser budget
```

---

## Not in this phase

- Cross-file checks across corpora: loan payment to monthly debit, pay stubs to W-2, duplicate bills (owner approval 1).
- Raising a value to green from a passing cross-file check.
- SROIE and DocILE.
- Phase 4 backlog items not listed in Tasks 1–2 (owner approval 1).
- The service, the local Claude agent provider (phase 6), the demo (phase 7).
