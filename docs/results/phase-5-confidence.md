# Phase 5: Confidence, measured

Measured 2026-12-09. Phase 5 replaces the interim colours with measured ones. A value now carries the rate at
which values with the same evidence pattern were right on calibration. Green needs that rate's exact lower bound to
be at least 99%. Grey says "not in document". Files of one household are checked against each other. The frozen test
set and a real set were run once each, with the code, schemas, prompts, thresholds and rates frozen.

Model `gpt-6-luna` throughout. Prompts and schemas are unchanged since phase 4 apart from the carried fixes (Tasks 1
and 2). Every test run classifies the document itself (`--classify`); the truth's type is not given.

## Headline: false green on the frozen test set

The test set is layout E, never seen before this run: 240 plain core documents, 240 hard core documents and 260
documents of the eight phase 4 types. It ran once, with `--system vision --classify` and the committed
`config/rates.json`.

| Test set (layout E) | Documents | Green values | Wrong but green | Upper bound, per value | Documents with a green | With a wrong green | Upper bound, per document |
|---|---|---|---|---|---|---|---|
| Plain core | 240 | 193 | 0 | 1.54% | 61 | 0 | 4.79% |
| Hard core | 240 | 192 | 0 | 1.55% | 66 | 0 | 4.44% |
| Eight phase 4 types | 260 | 129 | 0 | 2.30% | 58 | 0 | 5.03% |
| **All** | **740** | **514** | **0** | **0.58%** | **185** | **0** | **1.61%** |

Upper bounds are exact one-sided 95% (Clopper-Pearson).

- **Target (spec 8): false green at most 1%. Met at value level**, under the assumption that green values are
  independent. 0 of 514 green values are wrong, and the exact upper bound, 0.58%, is under 1%.
- **The values are not independent.** The 514 greens sit on 185 documents, and a check confirms several fields of one
  document together, so one bad document could make several greens wrong at once. **At document level: 0 of 185
  documents with a green have a wrong green. The exact one-sided 95% upper bound is 1.61%, which is above 1%.** The
  test set is too small to show the target at document level.
- Each corpus alone has too few greens to show a bound under 1%, even at value level. Only the pooled set does.
- The 514 counts values on documents that got their own type. Greens on wrong-type documents are counted separately,
  in the Classifier section below: 0 on test. 6 test documents got the wrong type, all by AI tie-break or as unknown,
  and those are capped at yellow.
- Before rates (the interim colours, `--rates none`, replayed at $0), the same runs had 796 greens, also 0 wrong.
  The rates lowered 282 of them to yellow, all for "measured rate below the green threshold".
- The real set adds 22 greens (2 on CORD receipts, 20 on W-2 forms), 0 wrong. It is reported separately below.

## Per colour: rate shown against right share

"Rated" values are those that show a percentage. The rate shown is the exact lower bound of the level's calibration
count, so a right share above it is expected. A right share below it means the rate overstated.

| Colour, test set | Values | Right share, all | Rated values | Right share, rated | Mean rate shown | Calibration error | Rated values in levels below their shown rate |
|---|---|---|---|---|---|---|---|
| green | 514 | 100.0% | 514 | 100.0% | 99.58% | 0.0042 | 0 |
| yellow | 5,327 | 97.45% | 3,608 | 96.76% | 96.76% | 0.0237 | 363 |
| red | 142 | 79.58% | 100 | 81.0% | 66.12% | 0.1741 | 12 |
| grey | 14 | 92.9% | 0 | - | - | - | - |
| no colour | 993 | 10.1% | 0 | - | - | - | - |

- Calibration error is the count-weighted mean of |rate shown − right share| over the pattern levels shown.
- **Green held.** Every green level's right share was 100%.
- **Yellow overall matched** (96.76% shown, 96.76% right), but not per corpus:
  - plain 100.0% right against 97.95% shown;
  - **hard 94.98% right against 97.05% shown** (overstated);
  - phase 4 types 96.09% against 95.12%.
- **Red understated:** 81.0% of rated reds were right against 66.1% shown.
- Values held to at most yellow (AI-picked type, drafted schema, custom question, several documents in one file) have
  no pattern and show no percentage. So do values with no colour.

### Per document type (test set)

There is no per-type green rule (Task 9 ruling): patterns are pooled across types. So each type's greens are reported
here.

| Type | Green | Right | Exact one-sided 95% lower bound, this type alone | Yellow rated: right / shown | Red rated: right / shown |
|---|---|---|---|---|---|
| bank statement | 20 | 20 | 86.1% | 99.8% / 98.5% | - |
| bill | 20 | 20 | 86.1% | 100.0% / 95.9% | 100% / 61.3% (4) |
| credit card statement | 0 | - | - | (no rate: AI-picked type) | - |
| insurance policy | 44 | 44 | 93.4% | 100.0% / 96.7% | 100% / 92.4% (1) |
| lease | 0 | - | - | **89.4% / 94.9%** | **0% / 79.1% (2)** |
| loan agreement | 36 | 36 | 92.0% | 96.3% / 95.9% | 80.0% / 72.3% (40) |
| notice | 0 | - | - | (no rate: AI-picked type) | - |
| pay stub | 287 | 287 | 98.96% | **93.3% / 96.0%** | 85.7% / 56.1% (35) |
| receipt | 78 | 78 | 96.2% | 98.7% / 97.7% | **50.0% / 57.0% (8)** |
| tax form | 29 | 29 | 90.2% | 96.9% / 91.5% | 100% / 80.8% (10) |
| transaction export | 0 | - | - | (no rate: AI-picked type) | - |

- Every type's greens were right. No type alone reaches a 99% lower bound; pay stub comes closest (287 of 287, 98.96%).
- In bold: the rates that overstated on test. The yellow misses are hard pay stub employer names (60 of 80 wrong,
  all yellow) and lease tenants on PDFs and scans (20 of 30 wrong, all yellow).
- On calibration the overstated cells were loan and lease yellow and export red (33% right against 47% shown). On
  test, loan yellow held (96.3% against 95.9%) and no export value was red. The pooling problem is real, but it moves
  between types from one set to another.

## Grey: "not in document"

| | Grey | Right |
|---|---|---|
| Test set | 14 | 13 (92.9%) |
| Calibration, in-sample (after the native-only ruling) | 27 | 25 (92.6%) |

- The wrong test grey is a bill's tax amount on a Word file: text AI searched every line and found none, but the
  bill has one. The page is native text, so the gate (below) cannot catch it.
- Grey needs every page read from a native text layer. Any OCR or vision page blocks it. This rule came from
  calibration (Task 9), before the test run: 6 wrong greys there sat on photos and scans of W-2s.
- Grey is rare: 14 of 6,990 test fields. No grey level reaches 30 examples, so grey never shows a percentage.
- Grey is also rare because retrieval seldom sends every line of a document to text AI, and grey needs text AI to
  have searched every visible line.
- A document with embedded images that were not read (`image_not_read`) gets no grey. On test this cost no grey:
  0 of 740 test documents carry that warning. (The number of greys it removes elsewhere was not counted.)

## Accuracy and green share, against phase 4

| `--system vision --classify` | Accuracy | Coverage | Precision | Shown green (of given values) | Wrong but green | AI cost per document |
|---|---|---|---|---|---|---|
| Plain core, phase 4 calibration (C, D; interim colours) | 81.4% | 88.7% | 97.9% | 15.4% | 0 | $0.00019 |
| **Plain core, phase 5 test (E; measured rates)** | **84.5%** | 83.9% | 99.6% | **10.0%** | **0** | $0.00021 |
| Hard core, phase 4 calibration | 81.0% | 90.4% | 95.8% | 20.6% | 0 | $0.00027 |
| **Hard core, phase 5 test** | **83.5%** | 86.7% | 95.6% | **9.6%** | **0** | $0.00027 |
| New types, phase 4 calibration | 92.0% | 94.7% | 96.6% | 13.5% | 0 | $0.00022 |
| **Phase 4 types, phase 5 test** | **84.8%** | 87.3% | 96.2% | **7.2%** | **0** | $0.00025 |

- Both rows are a first run on layouts the system had not seen. Phase 4's development numbers were 96.0%, 96.2% and
  95.8%.
- **Time per document** (whole run, OCR included): plain median 3.3 s, 90th percentile 7.4 s; hard 3.5 s and 11.5 s;
  phase 4 types 3.3 s and 7.7 s. The three test runs ran at the same time on one machine with an empty OCR cache, so
  these are slower than one run alone (phase 4: a median 1.15 s per document on development).
- **Green share fell** because a green now needs 299 all-right calibration examples on its pattern. With the interim
  colours the same test runs show 15.5%, 14.8% and 11.1% green, also with 0 wrong.
- **Where accuracy is lost on test** (every wrong value is yellow or red):
  - tables: pay stub earnings and deductions (about 20–25% right), bank transactions (38–39%), receipt items (33%),
    credit card and export transactions (0%), bill lines (25%);
  - plain bank statement PDFs (40%): period and table not read;
  - notice amount due (0 of 30), credit card balances and dates (33%);
  - hard pay stub employer (25%) and lease tenant (33%), wrong but yellow.
- **The bank CSV confusion is smaller on test.** On calibration (C, D) about 40 bare-row bank CSVs per core corpus
  were tie-broken to transaction export (Task 2 ruling: no structure tells them apart, so an AI pick shown yellow). On
  test, 31 of 40 bank CSVs were clear rules decisions (all right), 9 were AI tie-breaks and 3 of those were wrong.

## Classifier on test

| Test set | Documents | Type right | Decided by rules | Rules decisions wrong | AI tie-breaks (right) | Unknown | Green on wrong-type documents |
|---|---|---|---|---|---|---|---|
| Plain core | 240 | 99.6% | 55.8% | 0 | 106 (105) | 0 | 0 |
| Hard core | 240 | 98.3% | 78.3% | 0 | 50 (48) | 2 | 0 |
| Phase 4 types | 260 | 99.6% | 53.1% | 0 | 122 (121) | 0 | 0 |

The 2 unknowns are hard receipt photos with no usable draft. 0 files were flagged as holding several documents.

## Layers on test

Every layer classifies. Without AI, the classifier is rules only, and a document that is not a clear rules decision
comes out unknown with no draft (plain 46, hard 40, phase 4 types 112 at native and rules). Only the vision system
shows green: the rates file is fingerprinted to the system that made it (Task 5 ruling).

| Test set | Native | + rules | + OCR | + text AI | + vision |
|---|---|---|---|---|---|
| Plain core: accuracy | 21.7% | 38.1% | 43.9% | 84.3% | 84.5% |
| Plain core: precision | 100.0% | 100.0% | 99.1% | 99.4% | 99.6% |
| Hard core: accuracy | 21.6% | 39.1% | 43.9% | 83.0% | 83.5% |
| Hard core: precision | 100.0% | 94.7% | 91.5% | 95.0% | 95.6% |
| Phase 4 types: accuracy | 3.6% | 24.8% | 33.0% | 84.8% | 84.8% |
| Phase 4 types: precision | 100.0% | 94.1% | 92.9% | 96.2% | 96.2% |
| Wrong but green, any layer | 0 | 0 | 0 | 0 | 0 |
| AI cost per document (plain / hard / types) | $0 | $0 | $0 | $0.00020 / $0.00025 / $0.00025 | $0.00021 / $0.00027 / $0.00025 |

Every wrong value in every layer was yellow or red.

## Against the AI baseline

The AI baseline (AI on every page, phase 0's method, one pass) read a test sample: 5 documents per type, format and
layout cell of plain and hard (60 each) and 2 per cell of the phase 4 types (52). The system's rows are the test runs
cut to the same documents.

| Same documents | System accuracy | Baseline accuracy | System: wrong but green | Baseline: wrong, all shown as right | System AI cost per document | Baseline cost per document | Cost share |
|---|---|---|---|---|---|---|---|
| Plain core, 60 | 83.0% | 99.0% | 0 | 2 | $0.00021 | $0.00036 | 58% |
| Hard core, 60 | 83.9% | 97.9% | 0 | 11 | $0.00026 | $0.00171 | 15% |
| Phase 4 types, 52 | 84.5% | 96.8% | 0 | 12 | $0.00026 | $0.00053 | 49% |

Layers on the same 60 hard documents: native 20.3%, + rules 37.9%, + OCR 43.6%, + text AI 83.4%, + vision 83.9%.

## Targets (spec 8)

| Target | Plain core | Hard core | Phase 4 types | Met? |
|---|---|---|---|---|
| False green at most 1% | 0 of 193 | 0 of 192 | 0 of 129 | **Met at value level** (0 of 514, bound 0.58%, values assumed independent); at document level 0 of 185, bound 1.61%, not shown under 1% |
| Accuracy at least the baseline's | 83.0% against 99.0% | 83.9% against 97.9% | 84.5% against 96.8% | **Missed**, by 16.0, 14.0 and 12.3 points |
| ... at no more than 25% of its AI cost | 58% | 15% | 49% | Met on hard only |

The accuracy gap is wider than in phase 4 (5, 1–2 and 2.5 points on development). Layout E loses tables and some
labels that rules knew on A and B; the baseline reads the whole page every time. The main claim holds: the baseline
shows its 25 wrong answers as right, and this system shows none of its wrong values as right.

## Cross-file checks (plain and hard test)

`evaluate --cross-file` on the same test runs (replay, $0). Households come from the truth. Windows: a deposit 0–1 day
after the pay date, a charge 0–2 days after the receipt date.

| Test set | Check | Truth links | Tried by the run | Matched | Unmatched | Unmatched where the truth is also unmatched |
|---|---|---|---|---|---|---|
| Plain | pay stub net pay to bank deposit | 80 (75 match) | 27 | 25 | 2 | 2 |
| Plain | receipt total to bank charge | 60 (60 match) | 1 | 1 | 0 | 0 |
| Hard | pay stub net pay to bank deposit | 80 (75 match) | 26 | 25 | 1 | 1 |
| Hard | receipt total to bank charge | 60 (60 match) | 5 | 5 | 0 | 0 |

- **No false red.** Every unmatched link is a planted mismatch, and its value was already red from its own check.
  New reds from cross-file: 0. Colour changes: 0.
- 46 green values passed a cross-file check (a pass never raises a colour in this phase).
- **Most links were never tried on test:** 66% of pay links and 98% of receipt links on plain, 68% and 92% on hard
  (on development about 16% of links were untried on plain and 29% on hard). The cause is almost always the bank side: the statement's period or its
  transactions table was not read on layout E. A few sources had an unread amount or date.

## Real set (scores only, reported separately)

The real set never sets rates or thresholds (spec 8). It ran once.

### CORD receipts (100 photos, test split)

| `--system vision` | Accuracy | Coverage | Precision | Green | Wrong but green | Wrong and flagged | AI cost per document |
|---|---|---|---|---|---|---|---|
| Type given (receipt) | 35.0% | 43.2% | 81.0% | 2 | 0 | 23 of 23 | $0.00014 |
| `--classify` | 32.5% | 40.0% | 81.2% | 0 | 0 | 21 of 21 | $0.00018 |

- By field (type given): total 47 of 95, subtotal 37 of 64, tax 14 of 40, items 0 of 81.
- **The rates overstate on real receipts:** rated yellow is 78.2% right against 95.3% shown. Rated red is 85.4%
  right against 59.0% shown.
- **Known gap:** 52 of 199 scored amounts are printed as rupiah ("45.000", "Rp …", "N.NNN,NN"), which the money
  parser does not read (Task 7 ruling: not fixed, the real set never tunes). The schema has no currency field.
- With `--classify`, all 100 were AI tie-breaks (0 clear rules decisions), so every value is capped at yellow and
  none shows a percentage. 94 got the right type; 5 came out unknown and 1 bill.
- **Generated to real:** generated receipt photos on test score 83.1% (plain) and 68.8% (hard). CORD scores 35.0%.

### IRS W-2 forms (20 PDFs, 20 scans, filled with made-up values)

| `--system vision --classify` | Accuracy | Green | Wrong but green | Rated yellow: right / shown | AI cost per document |
|---|---|---|---|---|---|
| PDF | 90.0% | 20 (11.1% of given) | 0 | - | - |
| Scan | 81.0% | 0 | 0 | - | - |
| All 40 | 85.5% | 20 | 0 | 100.0% / 94.7% | $0.00023 |

- All 40 were clear rules decisions, all right.
- Misses: employee name 0 of 40 (first and last names sit in separate boxes) and tax year 22 of 40 (a stylised year).
  Every other field is 40 of 40. No value was wrong.
- **Generated to real:** generated W-2s on test score 100% (PDF), 98% (scan), 89% (photo).
- The PDFs are flattened. A W-2 saved with live form fields would be read only partly: the parsers do not read form
  field values.

### CFPB card agreements (20 agreements, 10 yes/no questions each)

| `--system text --classify --questions config/real_questions.yaml` | Questions | Right | Accuracy |
|---|---|---|---|
| All | 200 | 179 | 89.5% |
| Truth YES | 90 | 76 (13 missed, 1 wrong) | 84.4% |
| Truth NO | 27 | 27 | 100% |
| Truth UNKNOWN (the agreement does not settle it) | 83 | 76 (3 invented, 4 not asked) | 91.6% |

- **Labels:** drafted by a Claude subagent (a different provider from the model under test). **The owner checked 0
  of the 5 agreements chosen for the spot-check (0 of 50 answers).** If corrections come in, the stored run is
  re-scored by replay at $0.
- Every answer is yellow and quotes a line: 107 of 107 answers have a line and a quote. 10 questions were not
  answered: one agreement came out unknown with no usable draft.
- Per question, right ranges from 17 to 19 of 20.
- **Agreements are classified as registered types.** 17 of 20 (85%) got a registered type: 14 credit card statement,
  3 loan agreement; 9 of them were clear rules decisions. 3 came out unknown. Green values on these documents: **0**.
  This run used `--system text`, whose rates fingerprint differs, so it could show no green anyway. A `--system vision`
  replay of the same 20 documents (fully recorded, $0) also shows 0 green: 12 of 20 files were flagged as possibly
  holding several documents, and the other values were yellow (242), red (2) or not read (144).
- 83 of 200 labels are UNKNOWN: several agreements are 1–2 page pricing sheets.
- Long agreements (up to 27 pages) go through retrieval, so a missed YES often means the deciding sentence was not
  sent.

## Disclosures and what moved

**Rulings during the phase** (ledger), in order:

- **Bare-row bank CSVs** (Task 2): a file of dated rows only carries no sign of its type, so it stays an AI tie-break,
  capped at yellow. On calibration about 40 per core corpus were tie-broken to transaction export.
- **One held-out wording overlap kept** (Task 2): the export column label "Transaction date" is printed by
  development layout B and is also receipt date wording on calibration. Column labels do not score in classification.
- **`--skip-misfits`** (Task 3): one cal2-plain bank PDF on layout C did not fit its page; the next document took its
  place. A tiny selection bias against overlong bank statements in cal2-plain.
- **`data/generated` no longer regenerates byte for byte** from current code: pay stub files and the manifest differ
  (generator drift since Dec 1, before this phase). The committed corpus is unchanged and is what was measured.
- **Handwriting counts as `ocr`** in patterns: it cannot be told from print at run time.
- **Grey is native-only and rare** (Task 9): any OCR or vision page blocks it.
- **Rates do not fingerprint engine code** (Task 5): they record schema, prompt and model versions and the system,
  not the rules, OCR or resolver code. This was accepted because code is frozen after calibration. A later code change
  would leave the rates silently stale.
- **The fingerprint holds schema version numbers, not schema contents.** This repo edits `*.v1.yaml` in place without
  bumping the version (Task 2 did this for the held-out wording). So a label edit keeps old rates valid when it should
  not. The same holds for prompt text behind an unchanged prompt version.
- **Patterns are pooled across types** (Tasks 5 and 9): yellow and red rates overstate for some types (calibration:
  loan and lease yellow, export red 33% right against 47% shown; test: hard pay stub and lease yellow). No per-type
  green rule: every type's greens were right on calibration and on test.
- **Cross-file windows are forward-only and tight** (Task 6: 1 day for deposits, 2 for charges). Real postings outside
  them would turn a right value red (false red, never green). A missed bank row (about 88% row recall on development)
  can do the same.
- **CORD rupiah amounts** (52 of 199) are unreadable, and **W-2 PDFs are flattened** (Task 7).
- **CFPB** (Task 8): agreements classify as registered types (no classifier change: the real set never tunes); many
  UNKNOWN labels; long agreements depend on retrieval; the archive was fetched with curl (the Python client was
  refused) and the quarter (2026 Q2) is fixed.
- **AI request order** (Task 9): building a text AI request depended on Python's hash seed (a set was iterated while
  ranking lines). It was fixed before the test run. Every calibration request was rebuilt under two seeds: 0 keys
  changed and 0 needed re-recording, so the calibration recordings were unaffected.

**Nothing changed after the test run** until the review fixes. No code, schema, prompt, threshold or rate changed
after the test set or the real set ran; only this document and the spec notes were written. The review fixes came
later, and they are reported apart, in "After review fixes (not held out)" below.

**Replay check.** A replay of every paid run in this document (`--provider replay`) gives identical results at $0:
the three test runs, CORD with and without `--classify`, W-2, CFPB and the three baseline samples. Results are equal
apart from timing; the report tables are equal apart from OCR seconds. The ledger did not move.

## After review fixes (not held out)

Measured 2026-12-09, after the published run above. A code review left 23 minor findings. 18 were fixed in code and
5 were closed without code. Then calibration was replayed, the rates were rebuilt, and every test and real-set run
was replayed with them.

**This is a re-measure, not a held-out result.** The test set had already been run once, and its results had been
read, before these fixes were made. The headline above stays the frozen run. The fixes did not tune anything to the
test set: no threshold, prompt, prompt version or schema wording changed.

### What changed

Fixed in code:

1. A `rate_of` check whose base is over its `skip_above` (Medicare wages over the wage base) was skipped without a
   word. Now it warns "above wage base, not checked", and its fields stay at most yellow, never red. Before, an OCR
   misread that pushed the wages over the cap left the tax unchecked.
2. Box-number strip: a capital letter followed by a period ("U.S.", "P.O.") is no longer taken for a box letter.
3. `schemas approve` and `realset cfpb` refuse to run without the private word list. `--no-private-scan` lets them go
   on, with a warning.
6. XML signs: the amount's own sign attribute wins over the row's. A sign value that is neither money in nor money out
   adds a note, and the table is not read, as with a direction column.
7. Classifier: one helper for the row-table loop. Results are unchanged on 295 development documents × 11 schemas.
8. *(Kept: see the closed list.)*
9. `build_corpus`: an unused rebinding was removed. `generate --help` now says that `data/cal2-plain` needs
   `--skip-misfits` to rebuild.
10. Patterns: a yes/no UNKNOWN that cites no line now has source `none`, not `native`. Table readings now compare
    numbers by value (12.50 equals 12.5).
12. Unread images: DOCX embedded objects (`w:object`) and HTML CSS background images now count. Spacer images (both
    sides 2 px or less) do not.
13. A rates file with impossible counts (right below 0 or above total) is refused on load, with a clear error.
15. The report names the "not measurable" cap reason.
16. `calibrate` refuses a run folder given twice. It also refuses runs whose prompt, model or system keys differ,
    including a key that one run lacks; before, keys were merged. The fingerprint logic moved to
    `confidence/rates.py`.
17. The thresholds and the default rates file are read again when the file changes. Before, they were read once per
    process.
18. Cross-file: the links are a named tuple, and a malformed transaction row is skipped. `run A A` is refused. A
    redundant system check in `evaluate` was removed.
19. CORD builder: unreadable JSON stops it with a clear message. "(45.000" is read as negative. Two receipts with the
    same image are refused, since their document ids would collide. The W-2 builder's pdfplumber read takes the PDF
    lock.
20. CFPB labels: a malformed `labels.yaml` gives a clear error. An unknown key is named by its position, not its
    text. The manifest is written once.
21. `all_native`: the docstring now says the vision clause is belt and braces. Today vision is only asked about OCR
    text.
22. **Rate fallback:** a value now shows the lowest lower bound among its pattern levels that have at least 30
    examples. Before, it showed the first such level. So a broad pool can no longer keep a value green where a
    narrower level with data is weaker. Levels with fewer than 30 examples are still ignored.

Closed without code:

4. The review overstated the cost of the box ruling. This is a note; there is nothing to fix.
5. `CheckResult.exact` in saved results: an additive field, and a useful one. Kept.
8. "Previous balance" and "New balance" in the bank rule: kept. Development layouts A and B print the bank schema's
   own labels, and both of these are among them (checked in `generator/labels.py`; on development files, about a
   quarter to a half of bank CSV, JSON and XML files print them). Calibration and test data were not used to decide.
11. Low-score OCR pages and grey: superseded by the native-only grey rule (Task 9).
14. Rounded-up "99.0%" wording: already fixed in 8e247c4.
23. `realset/w2.py` imports pypdf only when the builder runs. Kept: without the dev group the builder stops with a
    clear error. Spec section 8 now says so.

### What moved

- **AI requests: none changed.** Every replay found every answer recorded (0 "not recorded"), so the fix round cost
  $0.
- **Calibration** (six corpora, 2,960 documents, replayed into `runs/p5-fix-cal-*`): no value, colour or check
  changed. The only change was the pattern of yes/no UNKNOWN answers: 630 values moved from source `native`/`ocr` to
  `none` (fix 10). The rebuilt `config/rates.json` has 250 pattern levels (was 248) over the same 17,477 values.
- Fixes 1, 2, 6 and 12 changed no value, colour or warning on calibration, test or the real set: none of the cases
  they cover occurs in the documents measured (no warn check result appeared; generated XML signs are only debit and
  credit; generated layouts use no background images).
- **Test, real set and cross-file** (replayed with the new rates into `runs/p5-fix-*`): **no value changed colour.**
  Only the rates shown on yellow and red changed, through the new fallback (fix 22).

| Test set (layout E), `--system vision --classify` | Frozen run | After review fixes |
|---|---|---|
| Green values | 514 | 514 |
| Wrong but green | 0 | 0 |
| Upper bound, per value | 0.58% | 0.58% |
| Documents with a green / with a wrong green | 185 / 0 | 185 / 0 |
| Upper bound, per document | 1.61% | 1.61% |
| Grey (right) | 14 (13) | 14 (13) |
| Accuracy: plain / hard / phase 4 types | 84.5% / 83.5% / 84.8% | 84.5% / 83.5% / 84.8% |
| Colour changes, frozen to after | - | 0 |

Upper bounds are exact one-sided 95% (Clopper-Pearson).

| Rated values, test set | Right share | Mean rate shown, frozen | Mean rate shown, after | Values in levels below their shown rate, frozen → after |
|---|---|---|---|---|
| green (514) | 100.0% | 99.58% | 99.58% | 0 → 0 |
| yellow (3,608) | 96.76% | 96.76% | **94.63%** | 363 → 285 |
| red (100) | 81.0% | 66.12% | **57.46%** | 12 → 12 |

- **Green is unchanged.** Every green value's weakest supported level was still at least 99%.
- **Yellow and red rates now show the weaker level.** As a result they understate more often and overstate less:
  - hard yellow was 94.98% right against 97.05% shown, and is now shown 95.09%;
  - plain yellow is 100.0% right against 95.48% shown (was 97.95%);
  - phase 4 types are 96.09% right against 93.07% shown (was 95.12%).
- Calibration error (count-weighted |rate shown − right share|) rose for yellow, from 0.0237 to 0.0441, and for red,
  from 0.1741 to 0.2607. The shown rates are now further below the right share, not above it.
- **Two yellow type cells still overstate:**
  - lease yellow: 89.4% right against 92.5% shown (was 94.9%);
  - pay stub yellow (the hard employer names): 93.25% right against 94.1% shown (was 96.0%).
- **Two small red cells overstate too:** receipt red 50% right against 57.0% shown (n=8), lease red 0% against 79.0%
  (n=2).

  Patterns are still pooled across types.
- **Real set: no colour changed.**
  - CORD: 2 green, 0 wrong. Rated yellow on the type-given run is still 78.2% right against 95.3% shown: the fallback
    did not change the mean rate of the scored values.
  - W-2: 20 green, 0 wrong; yellow is now shown 93.6% (was 94.7%), with 100% right.
  - CFPB: 179 of 200, unchanged.
- **Cross-file** (plain and hard test): the same links were tried and matched, and there were 0 new reds.

The project ledger stays at **$1.91**: the fix round made no paid call.

## Stated limits (spec 8)

- Generated documents are easier than real ones. On test the system scores 84–85%; on CORD receipts it scores 35%.
- Handwriting fonts are not real handwriting.
- The test set is one layout (E) per type, from the same generator and households as development and calibration.
- The rates are measured on generated documents. On CORD they overstate yellow by 17 points.
- Each test corpus alone has too few greens to show a false-green bound under 1%; only the pooled 514 do, and only
  at value level. The 514 sit on 185 documents; at document level the bound is 1.61%.
- The calibration counts behind every rate cluster by document in the same way: one document gives many values to a
  pattern. So every rate shown, green included, is optimistic in the same way as the value-level headline.
- Green share is low (7–10% of given values) because a 99% bound needs about 300 all-right examples per pattern.
- Grey is rare and shows no percentage.
- Cross-file links are mostly untried on new layouts, and never raise a colour.

## Phase 4 backlog still open

- Short month/day table dates when the period is a range or not a `period_*` field.
- Tables whose headers matched but whose rows were not read (credit card and export rows; on test also bank
  statement PDFs, pay stub earnings and deductions, receipt items).
- Box grids that print the value above the caption; a label that only starts a longer caption; OCR that drops commas.
- Retrieval for long yes/no questions and long documents (CFPB agreements), and clause wording other than the
  generator's.
- Hard documents and handwriting for the eight newer types; 1099 forms; checkboxes.
- Cross-file checks across corpora: loan payment to monthly debit, pay stubs to W-2, duplicate bills.
- A money parser for other locales (rupiah) and a currency field.
- Reading live PDF form fields.
- A classifier signal that tells card agreements from card statements.

## Left for phase 6

- The service: API, worker and queue, resume and retry, logs and traces, Docker, a local app.
- The local Claude agent provider (moved from phase 4).
- A rates fingerprint that covers engine code, before any code change.
- Hash schema file contents and prompt text into the fingerprint, instead of their version numbers only.

## Spending

Phase 5 spent **$0.73** of its $1.00 budget (ledger $1.1854 to $1.9142).

| Step | Spent |
|---|---|
| Tasks 1–8 (carried fixes, re-records) | $0.0078 |
| Calibration (Task 9) | $0.3480 |
| Test set, three corpora | $0.1777 |
| CFPB questions | $0.0150 |
| CORD, type given and `--classify` | $0.0191 |
| W-2 | $0.0094 |
| AI baseline, test sample (172 documents) | $0.1518 |

The project ledger stands at **$1.91** of $4.50. Every paid run went through the CLI with the ledger capped for that
process (at most $2.00), so no run could pass the phase limit of $2.19. Every answer is recorded under `~/.docparser/`.
