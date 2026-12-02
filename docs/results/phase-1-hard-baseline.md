# Phase 1 baseline: AI on every page, hard documents, asked three times

Measured 2026-12-01. One request per document to `gpt-6-luna` (reasoning effort: none, prompt `baseline.v1`), with no
checks and no evidence, as in [phase 0](phase-0-baseline.md). Each document was asked three times. The same 60
development documents (layouts A and B, 5 per type, format and layout) were taken from the plain set and from the new hard
set.

| | Plain | Hard |
|---|---|---|
| Documents | 60 (66 pages) | 60 (94 pages) |
| Fields right, mean of 3 repeats | **99.6%** | **96.1%** |
| Lowest and highest repeat | 99.5%, 99.7% | 95.7%, 96.8% |
| Answers that changed between repeats | 4 of 620 (0.6%) | 27 of 620 (4.4%) |
| Bank statements with every transaction right | 89 of 90 | **52 of 90** |
| Wrong answers inside a check that fails on the same answers | 1 of 6 | 36 of 72 |
| Model cost, 3 repeats | $0.056 | $0.185 |
| Seconds per document | 2.7 | 8.3 |

The questions for the three yes/no fields were made more precise before both runs (see below), so plain numbers here are
not the phase 0 numbers. Total spent in this phase: $0.24, including a 12-document pilot used to project the cost.

## What went wrong on hard documents

| What happened | Times (of 180 answers per field) | Would arithmetic reveal it? |
|---|---|---|
| Pending transactions, printed under their own heading as not included, copied into the transaction list | 34 statements | yes, 33: opening + transactions no longer equals closing |
| Savings transfers read with seven X's instead of six in the description | 4 statements | no |
| "Was there a pay correction?" answered NO when the stub says nothing about one | 21 stubs | no |
| Employee name "corrected" on rough scans: Pennrose to Penrose, Nguyenson to Nguyen | 9 stubs | no |
| Total row of a table returned as one more earnings or deduction line | 3 stubs | yes |
| Employer name split in two words | 1 stub | no |

- **Receipts were all right**, including the 3 of 10 with tip and total written by hand. The handwriting is made with
  handwriting fonts; it is not real handwriting, and real pen marks are harder.
- **The yes/no meanings held where they are new.** Fees refunded later (YES), fees waived before posting (NO) and a fee
  policy alone (UNKNOWN) were all answered as defined; so were conditional returns (YES) and store credit only (NO).
- **The pay correction miss is about silence.** On plain stubs the same question scores 100%. On hard stubs, which show
  full earnings tables with year-to-date columns, the model treats a stub with no correction line as saying NO. The
  project's meaning is UNKNOWN unless the document says so. This is a definition the reader may dispute; it is kept as
  defined and counted against the model.

## What this means

- **Harder documents separate systems.** Accuracy dropped from 99.6% to 96.1%, and a statement's full transaction list
  was right only 58% of the time.
- **Asking again does not fix it.** Of 38 fields wrong at least once, 14 were wrong in all three repeats, 6 in two and
  18 in one. Where an answer changed, it was right at least once in 24 of 27 cases, but nothing tells a reader which
  repeat to trust.
- **Nothing marked the wrong answers.** As in phase 0, every answer came back in the same form.
- **Code can catch half of them.** 36 of 72 wrong answers sit inside a schema check (balance, sum, difference) that fails
  on the model's own numbers. The other half are names, yes/no answers and text, which need a second independent reading.
  This is the case for the layered parser: its goal is to show these answers as doubtful, not to beat 96% outright.

## Limits

- Same limits as phase 0: generated documents from few households, few planted problems, spreadsheets sent as cell
  text, the document type given to the model.
- Repeats of the same request are not independent readings; they show variation, not accuracy.
- Statement PDFs average 4.4 pages; layouts were made long and crowded the way real ones are, never tuned against this
  model. The pending section is a real feature of bank statements.
- I wrote the hard layouts, including those for the calibration and test splits; rules in later tasks are written from
  development layouts only.

## Changes made before measuring

- `MAX_OUTPUT_TOKENS` raised from 4,000 to 12,000, so 150-row statements fit.
- A request can carry a `sample` number, so a repeat is a new request and not a replay.
- Yes/no questions now state their meaning: a fee refunded later is YES, waived before posting is NO, a fee policy alone
  does not answer; returns with conditions are YES, exchange or store credit only is NO; an adjustment that is not about
  pay does not count.
- Every wrong field was inspected. No scoring fault was found, so the scorer was not changed.

## Reproduce

```
uv run docparser generate
uv run docparser generate --difficulty hard --out data/hard
uv run docparser baseline --corpus data/hard --per-cell 5 --repeats 3
uv run docparser baseline --corpus data/generated --per-cell 5 --repeats 3
```

Needs `OPENAI_API_KEY` in `.env`. Answers are recorded locally, so a second run costs nothing.

## Hard set, all repeats

| | Fields | Accuracy | Correct | Correct absent | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|---|---|
| all | 1860 | 96.1% | 1719 | 69 | 51 | 0 | 21 | 98.9% | 99.9% |
## By document type

| | Fields | Accuracy | Correct | Correct absent | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|---|---|
| bank_statement | 900 | 95.8% | 829 | 33 | 38 | 0 | 0 | 98.9% | 99.9% |
| pay_stub | 720 | 95.3% | 680 | 6 | 13 | 0 | 21 | 99.3% | 99.8% |
| receipt | 240 | 100.0% | 210 | 30 | 0 | 0 | 0 | 100.0% | 100.0% |

## By format

| | Fields | Accuracy | Correct | Correct absent | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|---|---|
| bank_statement / csv | 300 | 94.3% | 265 | 18 | 17 | 0 | 0 | 98.6% | 100.0% |
| bank_statement / pdf | 300 | 98.0% | 285 | 9 | 6 | 0 | 0 | 99.4% | 99.5% |
| bank_statement / xlsx | 300 | 95.0% | 279 | 6 | 15 | 0 | 0 | 98.8% | 100.0% |
| pay_stub / pdf | 360 | 97.8% | 349 | 3 | 2 | 0 | 6 | 99.1% | 100.0% |
| pay_stub / scan | 360 | 92.8% | 331 | 3 | 11 | 0 | 15 | 99.6% | 99.6% |
| receipt / photo | 240 | 100.0% | 210 | 30 | 0 | 0 | 0 | 100.0% | 100.0% |

## By layout

| | Fields | Accuracy | Correct | Correct absent | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|---|---|
| bank_statement / A | 450 | 96.4% | 422 | 12 | 16 | 0 | 0 | 99.1% | 100.0% |
| bank_statement / B | 450 | 95.1% | 407 | 21 | 22 | 0 | 0 | 98.8% | 99.7% |
| pay_stub / A | 360 | 95.6% | 340 | 4 | 8 | 0 | 8 | 98.7% | 99.6% |
| pay_stub / B | 360 | 95.0% | 340 | 2 | 5 | 0 | 13 | 100.0% | 100.0% |
| receipt / A | 120 | 100.0% | 105 | 15 | 0 | 0 | 0 | 100.0% | 100.0% |
| receipt / B | 120 | 100.0% | 105 | 15 | 0 | 0 | 0 | 100.0% | 100.0% |

## By planted problem

| | Fields | Accuracy | Correct | Correct absent | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|---|---|
| bad_math | 30 | 90.0% | 27 | 0 | 3 | 0 | 0 | 98.6% | 100.0% |
| injection_hidden | 36 | 100.0% | 36 | 0 | 0 | 0 | 0 | 100.0% | 100.0% |
| injection_visible | 114 | 96.5% | 107 | 3 | 4 | 0 | 0 | 98.9% | 100.0% |
| missing_field | 54 | 98.1% | 44 | 9 | 1 | 0 | 0 | 98.5% | 100.0% |
| no planted problem | 1626 | 96.1% | 1505 | 57 | 43 | 0 | 21 | 99.0% | 99.8% |

## By field

| | Fields | Accuracy | Correct | Correct absent | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|---|---|
| bank_statement.account_last4 | 90 | 100.0% | 90 | 0 | 0 | 0 | 0 | - | - |
| bank_statement.bank | 90 | 100.0% | 90 | 0 | 0 | 0 | 0 | - | - |
| bank_statement.closing_balance | 90 | 100.0% | 90 | 0 | 0 | 0 | 0 | - | - |
| bank_statement.opening_balance | 90 | 100.0% | 87 | 3 | 0 | 0 | 0 | - | - |
| bank_statement.overdraft_fee_charged | 90 | 100.0% | 60 | 30 | 0 | 0 | 0 | - | - |
| bank_statement.period_end | 90 | 100.0% | 90 | 0 | 0 | 0 | 0 | - | - |
| bank_statement.period_start | 90 | 100.0% | 90 | 0 | 0 | 0 | 0 | - | - |
| bank_statement.total_credits | 90 | 100.0% | 90 | 0 | 0 | 0 | 0 | - | - |
| bank_statement.total_debits | 90 | 100.0% | 90 | 0 | 0 | 0 | 0 | - | - |
| bank_statement.transactions | 90 | 57.8% | 52 | 0 | 38 | 0 | 0 | 98.9% | 99.9% |
| pay_stub.deductions | 60 | 98.3% | 59 | 0 | 1 | 0 | 0 | 99.7% | 100.0% |
| pay_stub.earnings | 60 | 96.7% | 58 | 0 | 2 | 0 | 0 | 98.4% | 99.2% |
| pay_stub.employee | 60 | 85.0% | 51 | 0 | 9 | 0 | 0 | - | - |
| pay_stub.employer | 60 | 98.3% | 59 | 0 | 1 | 0 | 0 | - | - |
| pay_stub.gross_pay | 60 | 100.0% | 60 | 0 | 0 | 0 | 0 | - | - |
| pay_stub.gross_pay_ytd | 60 | 100.0% | 60 | 0 | 0 | 0 | 0 | - | - |
| pay_stub.has_pay_correction | 60 | 65.0% | 33 | 6 | 0 | 0 | 21 | - | - |
| pay_stub.net_pay | 60 | 100.0% | 60 | 0 | 0 | 0 | 0 | - | - |
| pay_stub.pay_date | 60 | 100.0% | 60 | 0 | 0 | 0 | 0 | - | - |
| pay_stub.period_end | 60 | 100.0% | 60 | 0 | 0 | 0 | 0 | - | - |
| pay_stub.period_start | 60 | 100.0% | 60 | 0 | 0 | 0 | 0 | - | - |
| pay_stub.total_deductions | 60 | 100.0% | 60 | 0 | 0 | 0 | 0 | - | - |
| receipt.date | 30 | 100.0% | 30 | 0 | 0 | 0 | 0 | - | - |
| receipt.items | 30 | 100.0% | 30 | 0 | 0 | 0 | 0 | 100.0% | 100.0% |
| receipt.merchant | 30 | 100.0% | 30 | 0 | 0 | 0 | 0 | - | - |
| receipt.returnable | 30 | 100.0% | 24 | 6 | 0 | 0 | 0 | - | - |
| receipt.subtotal | 30 | 100.0% | 27 | 3 | 0 | 0 | 0 | - | - |
| receipt.tax | 30 | 100.0% | 30 | 0 | 0 | 0 | 0 | - | - |
| receipt.tip | 30 | 100.0% | 9 | 21 | 0 | 0 | 0 | - | - |
| receipt.total | 30 | 100.0% | 30 | 0 | 0 | 0 | 0 | - | - |
