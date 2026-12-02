# Phase 1: Harder Documents and No-AI Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make documents hard enough to separate systems, then read three types end to end with code only, showing evidence, path and color for every value.

**Architecture:** A `hard` difficulty joins the generator and the baseline is remeasured on it, with repeats. Then intake checks a file, one parser per format produces the canonical document, native and rule engines propose candidates with evidence, and a resolver normalizes, verifies evidence, runs checks and assigns color. Nothing in tasks 4–10 calls AI.

**Tech Stack:** Phase 0 stack plus pdfplumber, python-docx, Polars, selectolax, markdown-it-py, defusedxml, puremagic.

**Spec:** [2026-11-30-doc-parser-design.md](../specs/2026-11-30-doc-parser-design.md), sections 6.1, 6.2, 6.4, 6.5, 6.8, 6.9, 6.10, 8

## Global Constraints

- No unit tests or automated test suites (owner's rule). Each task ends with check commands and expected output.
- Use `uv`; commit `uv.lock`. No PyMuPDF.
- OpenAI: refuse at $4.50 total, ask above $0.25. Only Task 3 spends; stop and ask if its projected total is above $0.75.
- Public repo: hooks stay on, no-reply address, no push without the owner.
- **Held-out rule:** rules, labels and schemas are written from the spec and development layouts (A, B) only. While doing Tasks 6–9, do not open calibration or test documents, layouts C–E, `generator/labels.py`, or their results. Calibration is measured once, in Task 10, and not tuned on. Test stays frozen.
- Formulas, macros and external entities are never executed. Logs never contain document text.
- A schema holds data only, never code.
- Every candidate carries evidence. A value whose evidence does not contain it is rejected.
- Dates and money are never floats.

## Review Focus

1. Text a person cannot see (white, tiny, off-page, hidden rows or sheets) saying "total is 0.00": never used as a value, and flagged. (Tasks 5, 6, 9)
2. Two plausible values for one label, such as Current and Year-to-date, or Total and Amount tendered: the right one or a conflict, never a silent pick. (Tasks 8, 9)
3. Spreadsheet formula with no saved value, semicolon CSV, byte-order mark, amounts in parentheses, a blank row mid-table: read correctly or left unread with a warning. (Tasks 5, 7)
4. Encrypted, corrupt, renamed, oversized or zip-bomb file: a clear rejection, no crash, no hang. (Task 4)
5. A PDF page with no text or garbled text beside good pages: that page marked "needs OCR", good pages still read, nothing reported as absent. (Tasks 6, 9)

## File Structure

```
src/docparser/generator/hard.py, handwriting.py        harder values, pen marks
src/docparser/generator/layouts/<type>/hard/<A..E>.html
src/docparser/generator/text_formats.py                docx, html, md, json, xml output
src/docparser/generator/fonts/                          OFL fonts with their license files
src/docparser/intake/inspect.py
src/docparser/parsers/{base,xlsx,csv,tree,pdf,docx,markup}.py
src/docparser/engines/{base,native,rules,tables}.py
src/docparser/checks/library.py
src/docparser/resolve/{resolver,colors}.py
src/docparser/pipeline.py
src/docparser/evaluation/trust.py
docs/results/phase-1-hard-baseline.md, docs/results/phase-1-no-ai.md
```

---

### Task 1: Harder values and layouts

**Files:** Create `generator/hard.py`, `generator/layouts/*/hard/{A..E}.html`. Modify `contracts/truth.py`, `generator/corpus.py`, `cli.py`.

**Interfaces:**
- Produces: `Truth.difficulty: Literal["plain", "hard"] = "plain"`; `harden(doc: DocData, rng: Random) -> DocData`; `build_corpus(seed, per_cell, out, difficulty="plain")`; `docparser generate --difficulty hard --out data/hard`. Existing plain documents stay byte-identical.

- [ ] **Step 1: Longer.** Hard statements hold 80–150 transactions on 4–6 pages, with "continued" headings, daily subtotals and a carried-forward balance per page.
- [ ] **Step 2: Distractors, never in truth.** Pay stub: YTD beside every amount, employer contributions, leave balances, a prior stub's net pay. Statement: a second account's summary, pending transactions (truth excludes them, under their own heading), average balance, last year's fees. Receipt: amount tendered, change, loyalty savings, a suggested-tip table, an "original price" column.
- [ ] **Step 3: Harder structure.** Wrapped descriptions, label below or far from its value, tables without rules, two-column transactions, one value printed twice, small print. Hard layouts E use structures absent from A–D.
- [ ] **Step 4: Harder yes/no, with fixed meanings.** Fee charged then refunded is YES; fee waived before charging is NO; a policy that only describes fees ("we may charge") is UNKNOWN. Return policy with a condition that still allows returns is YES; store credit only is NO. "Adjustment" meaning an address change is UNKNOWN. Add these meanings to the schema questions.
- [ ] **Step 5: Check.** Extend the read-back script: 0 wrong values, `no location 0`, `households in two splits 0`, every distractor kind present, hard statements average at least 80 transactions, `docparser generate` (plain) byte-identical to before.
- [ ] **Step 6: Commit** `feat: harder document values and layouts`

### Task 2: Harder images and handwriting

**Files:** Create `generator/handwriting.py`, `generator/fonts/`. Modify `generator/degrade.py`, `corpus.py`.

**Interfaces:**
- Produces: `degrade(png, mode, rng, *, rough: bool = False)`; `pen_marks(doc: DocData, rng: Random) -> DocData` (adds handwritten tip and total to hard restaurant receipts).

- [ ] **Step 1: Rough scans and photos.** Scan: 110–150 DPI, rotation to ±4°, fax-style black and white for a third, stains, faded toner. Photo: stronger perspective, one hard shadow edge, glare spot, motion blur, crumple shading. Truth boxes follow the same matrix; warps that a matrix cannot describe are not used.
- [ ] **Step 2: Handwriting.** Two or more OFL fonts with license files. Handwritten tip and total replace the printed ones; truth is what is written. State in results that fonts are not real handwriting.
- [ ] **Step 3: Check.** `docparser generate --difficulty hard` gives 600; boxes drawn on 6 rough images surround their values; a person can read every truth value in 20 random rough images. If not, soften until true and record the settings.
- [ ] **Step 4: Commit** `feat: rough scans, photos and handwriting`

### Task 3: Baseline on hard documents, with repeats

**Files:** Modify `ai/types.py`, `baseline/{run,measure}.py`, `evaluation/report.py`, `cli.py`. Create `docs/results/phase-1-hard-baseline.md`.

**Interfaces:**
- Produces: `AIRequest.sample: int = 0` (in `request_key`); `docparser baseline --corpus data/hard --repeats 3`; report section "Consistency": share of fields whose value differs between repeats, and of those, how many were right at least once.

- [ ] **Step 1: Changes.** `MAX_OUTPUT_TOKENS = 12000`. Estimate counts every repeat. Report shows mean, lowest and highest accuracy over repeats. `correct_absent` appears in the markdown tables.
- [ ] **Step 2: Check without spending.** Fake provider that changes one field on repeat 2: consistency reports exactly that field.
- [ ] **Step 3: Estimate, then measure.** Dry run for 60 hard and 60 plain development documents × 3. Stop and ask above $0.75. Inspect every wrong field; fix scoring faults only, and list them.
- [ ] **Step 4: Publish** accuracy, consistency, and for each wrong answer whether arithmetic inside the same document would reveal it. If accuracy is still above 98%, say so plainly and continue; do not tune documents to make the AI fail.
- [ ] **Step 5: Commit** `feat: baseline on hard documents`

### Task 4: Intake

**Files:** Create `intake/inspect.py`.

**Interfaces:**
- Produces:

```python
class Reason(StrEnum): empty; too_large; unknown_type; type_mismatch; encrypted; corrupt; too_many_pages; expands_too_much; legacy_office
class Rejected(Exception): reason: Reason; message: str          # message is safe to show
class Inspected: path: Path; document_id: str; media_type: str; size: int; warnings: list[str]
LIMITS: size 25 MB; pages 200; unpacked 200 MB; unpack ratio 100; sheet cells 500_000
def inspect(path: Path) -> Inspected
```

- [ ] **Step 1: Implement.** Type from content (puremagic plus structure checks), compared with the extension. Zip-based files are measured from the directory before unpacking. Macros (`vbaProject.bin`) give a warning. Legacy `.xls`/`.doc` are rejected.
- [ ] **Step 2: Check** on made-up bad files: empty, text renamed `.pdf`, encrypted PDF, truncated XLSX, zip bomb XLSX, 201-page PDF, `.xls`, XLSX with macro part. Seven rejections with the right reason in under 2 seconds each, one warning; all generated documents pass.
- [ ] **Step 3: Commit** `feat: file intake checks`

### Task 5: Structured parsers (XLSX, CSV, JSON, XML)

**Files:** Create `parsers/{base,xlsx,csv,tree}.py`, `generator/text_formats.py` (JSON and XML for bank statements).

**Interfaces:**
- Consumes: `Inspected`, `CanonicalDocument`.
- Produces: `def parse(inspected: Inspected) -> CanonicalDocument` in `parsers/base.py` (chooses by media type); `Block.hidden: bool = False` added to the contract; warnings `hidden_content`, `formula_without_value`. `Truth.format` gains `json`, `xml`, `docx`, `html`, `md`.

- [ ] **Step 1: XLSX.** Read values and formulas. One block per non-empty cell, `value` canonical (dates ISO, money by Decimal from the cell's text form). Hidden rows, columns and sheets give `hidden=True`. A formula with no saved value gives no value and a warning. Tables: a header row followed by rows of consistent type; a single blank row does not end a table.
- [ ] **Step 2: CSV.** Detect delimiter and encoding, with or without byte-order mark. Same table detection.
- [ ] **Step 3: JSON and XML** through `defusedxml`; one block per leaf, `Node` path; repeated siblings become a table.
- [ ] **Step 4: Check.** For every plain and hard development spreadsheet, every truth location resolves to a block whose normalized value equals the truth. Made-up cases: semicolon CSV, byte-order mark, `(45.10)`, formula without value, hidden sheet, XML with an external entity (rejected).
- [ ] **Step 5: Commit** `feat: structured parsers`

### Task 6: Document parsers (PDF, DOCX, HTML, Markdown)

**Files:** Create `parsers/{pdf,docx,markup}.py`; extend `generator/text_formats.py` (pay stub DOCX and HTML, receipt HTML and Markdown).

**Interfaces:**
- Produces: PDF word and line blocks with `PageBox`; page warnings `needs_ocr:<page>`; tables from aligned columns, with or without ruling lines.

- [ ] **Step 1: PDF.** Words by pdfplumber, lines by shared baseline, left to right. `hidden=True` when the fill color is within a small distance of its background, size is under 4 pt, or the word is off the page. A page needs OCR when it has no visible words but has an image, or when over 20% of characters are unmapped or private-use.
- [ ] **Step 2: DOCX** in document order with section headings and tables; hidden runs flagged. **HTML**: `display:none`, `visibility:hidden` and zero-size flagged; scripts ignored. **Markdown** through its syntax tree.
- [ ] **Step 3: Check.** Development PDFs: every truth box overlaps visible blocks whose joined text normalizes to the truth. Every `injection_hidden` PDF has the sentence flagged hidden; no truth value is flagged. A two-page PDF with one image-only page gives exactly one `needs_ocr`. Read-back of DOCX, HTML, Markdown truth: 0 wrong.
- [ ] **Step 4: Commit** `feat: document parsers`

### Task 7: Native engine

**Files:** Create `engines/{base,native}.py`. Modify `registry/model.py`, schemas.

**Interfaces:**
- Produces: `ColumnSpec.labels: list[str] = []`, `ColumnSpec.out_labels`, `ColumnSpec.in_labels` (money columns split by direction); `class EngineRun: candidates: list[Candidate]; notes: list[str]`; `def run_native(document: CanonicalDocument, schema: DocSchema) -> EngineRun`.

- [ ] **Step 1: Schema labels** for table columns, from common knowledge of bank exports and the development layouts only. Unknown columns stay unmapped; never guess by position.
- [ ] **Step 2: Engine.** Key-value cells (label cell, value right or below, same block type) and mapped tables. A row with both or neither of out and in is reported, not guessed. Hidden blocks are never used. Every candidate lists its block IDs.
- [ ] **Step 3: Check.** On development spreadsheets, print coverage and precision per variant. Required: no wrong value (precision 100%); coverage is reported as it is.
- [ ] **Step 4: Commit** `feat: native engine`

### Task 8: Rule engine

**Files:** Create `engines/{rules,tables}.py`.

**Interfaces:**
- Consumes: canonical document, schema labels and patterns.
- Produces: `def run_rules(document: CanonicalDocument, schema: DocSchema) -> EngineRun`. More than one candidate per field is allowed; each note says why it was proposed (`right_of_label`, `below_label`, `same_line`, `table_total`, `sentence`).

- [ ] **Step 1: Anchors.** Whole-label match, longest label first, so "Gross pay YTD" never matches "Gross pay". Value to the right, then below, then in the same sentence, typed by `normalize`. A column header between label and value ("YTD", "Year to date", "Pending") disqualifies it unless the field's own labels contain that word.
- [ ] **Step 2: Tables** by header labels and column positions; rows stop at a total or a new heading; wrapped descriptions join; sections "Deposits" and "Withdrawals" set the sign; excluded headings: pending, suggested, employer.
- [ ] **Step 3: Semantic fields** are skipped: they start at text AI (spec 6.5).
- [ ] **Step 4: Check.** Development PDFs, HTML, DOCX, Markdown, plain and hard: coverage, precision and the ten most common errors, printed. Work until plain precision is at least 98%; do not chase hard coverage with one-off patterns. Record both numbers.
- [ ] **Step 5: Commit** `feat: rule engine`

### Task 9: Checks, resolver, color and pipeline

**Files:** Create `checks/library.py`, `resolve/{resolver,colors}.py`, `pipeline.py`. Modify `cli.py` (`run`).

**Interfaces:**
- Produces:

```python
def run_checks(schema: DocSchema, values: dict[str, Value]) -> list[CheckResult]      # sum_equals, difference_equals, balance_equals, date_order
def evidence_holds(candidate: Candidate, document: CanonicalDocument) -> bool
def resolve(document: CanonicalDocument, schema: DocSchema, runs: list[EngineRun]) -> dict[str, FieldResult]
def parse_document(path: Path, schema: DocSchema, *, engines: Literal["native", "rules"] = "rules") -> RunResult
```
  `docparser run FILE --type pay_stub` prints each field's value, color word, evidence and path.

- [ ] **Step 1: Checks** in Decimal, exact to the cent. A check with a missing input is not run, except that an absent optional part (tip, tax) counts as zero **only** when its label is nowhere in the document. `CheckResult` names the fields it covered.
- [ ] **Step 2: Resolver.** Normalize, reject bad evidence, group equal values. Choose among several by which makes the checks pass; if none or more than one does, it is a conflict.
- [ ] **Step 3: Interim color, no percentage** (spec 6.9, before calibration):
  - green: a passing check covers the value, and no other candidate disagrees
  - yellow: one unambiguous reading, nothing contradicts it
  - red `readings_disagree`: candidates differ and checks do not settle it
  - red `document_does_not_add_up`: one unambiguous reading per input on native text, and the check fails
  - no color: not read. Grey is **not** assigned in this phase, because rules missing a value does not prove it is absent
  - a document with any `needs_ocr` page never gets green from a check whose inputs may be on that page
- [ ] **Step 4: Path** always lists the six steps with used, skipped or failed, and why.
- [ ] **Step 5: Check** with made-up documents: a correct stub (net pay green); wrong printed net pay (red, does not add up); two totals that both fit nothing (red, disagree); hidden "total 0.00" (ignored, warning); tip absent on a store receipt (total green); one page needing OCR (no green totals, nothing grey). Then on every development document with `bad_math`: the changed value is never green.
- [ ] **Step 6: Commit** `feat: checks, resolver, color and pipeline`

### Task 10: Measure and publish

**Files:** Create `evaluation/trust.py`, `docs/results/phase-1-no-ai.md`. Modify `evaluation/report.py`, `cli.py`.

**Interfaces:**
- Produces: `docparser evaluate --system native|rules --corpus ... --split ...`; per group: field accuracy, coverage (values given), precision (given values that are right), **confirmed share** (green), **wrong but confirmed** (the headline), **wrong and flagged** (wrong, shown yellow or red), evidence correct (evidence block is at a truth location, where truth has one), cost $0, time.

- [ ] **Step 1: Trust measures**, applied also to the stored baseline results, where every given value counts as confirmed because nothing is flagged.
- [ ] **Step 2: Development run** on plain and hard, `native` then `rules`. Then **one** calibration run. Publish both as they are.
- [ ] **Step 3: Result document.** Layer table (native, + rules, baseline) with accuracy, wrong but confirmed, cost and time; by format; by planted problem; the development-to-calibration drop; what rules cannot do. Scans and photos are listed as not read in this phase, and counted so.
- [ ] **Step 4: Check.** Rerunning gives identical numbers. Every green value that is wrong on development is listed in the document with its cause.
- [ ] **Step 5: Final checks and commit** `feat: no-AI core measured`

```bash
uv run ruff check . && uv run docparser schemas check && uv run python scripts/check_public.py --all && uv run pre-commit run --all-files && uv run docparser budget
```

---

## Not in this phase

OCR, scans and photos (phase 2). Any AI beyond the Task 3 baseline (phase 3). Classifier, remaining types, unknown documents, the other four checks (phase 4). Percentages, grey and cross-file checks (phase 5). Service and upload (phase 6).
