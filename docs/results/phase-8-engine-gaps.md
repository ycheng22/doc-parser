# Phase 8: engine gaps

Phase 7's live site showed most values yellow, some unread, on documents a person reads easily. Phase 8 traced
each gap on the bundled samples to its root cause, fixed it in code first, added an AI fallback only for tables code
still cannot read, rebuilt the rates, and ran the test set a second time and the real set once more.

Spec: `docs/superpowers/specs/2026-12-11-phase-8-engine-gaps-design.md`. Plan:
`docs/superpowers/plans/2026-12-11-phase-8-engine-gaps.md`.

## What was wrong, and what changed

| Sample | Symptom on the live site | Root cause | Fix |
| --- | --- | --- | --- |
| Scanned pay stub | amounts unread or red | OCR punctuation: `8 Dec 2025.`, `$3.170.24`, `$229,85` | money and dates tolerate one trailing mark and dot-grouped thousands (unsigned only: `$3.170.24-` stays unread); an amount-shaped cell still counts as a number when a table is laid out |
| Lease, loan | the lender red ("readings disagree") | "Lender representative" read as the caption of the lender's name | a text label that a longer caption continues ("Lender representative ...") is not that field's caption |
| Bank statement | no transactions | a description that wraps above its row, and a reference number ending the table | a text-only line before a row with no description is that row's lead-in; only an amount-shaped cell ends a table |
| Receipt photo | items unread, the receipt's totals unchecked | items printed without a header row | runs of "label amount" lines before the totals are read as the item table |
| Bank statement | totals never confirmed | no check tied the totals together | `totals_balance`: opening + credits − debits = closing |
| Any | a table code cannot read stays unread | | **AI fallback** (`engines/table_ai.py`, prompt `table_ai.v1`): the table's lines go to the text AI, at most 80, starting at the line that names the table; each row cites its lines and is kept only if its normalized values are in them (the resolver's own evidence check). A row that fails is dropped and the reading rejected, so no check can pass on it |

The fallback had two bugs that recorded answers exposed and that the guard tests had not (both fixed before
calibration): it started the deductions region at the earnings header, because both tables share column names; and
it checked cells as the model wrote them (`11/09`, `-$41.85`) against an evidence check that expects canonical values.

The site now states the green rule as built: green only when a check confirms the value and values with the same
kind of evidence measured right at least 99% of the time on calibration (the exact one-sided 95% lower bound, on at
least 30 examples).

## Results

### Test set (second run, after fixes found on the development samples)

The test split ran once with the rates rebuilt on calibration; nothing was changed after seeing it.

| Corpus | Accuracy, phase 5 | Accuracy, phase 8 | Green, phase 5 | Green, phase 8 | False green, phase 8 (95% upper bound) |
| --- | --- | --- | --- | --- | --- |
| generated | 84.5% | **90.2%** | 193 | **406** | 0 of 406 (0.74%) |
| hard | 83.5% | **85.0%** | 192 | **475** | 2 of 475 (1.32%) |
| breadth | 84.8% | **92.6%** | 129 | 131 | 0 of 131 (2.26%) |

The two false greens are on hard receipts (`receipt/html/E/003` and `016`): the header-less item reader kept a
leading `→` bullet in each item's label. Every amount was right and the sum check passed, so the table went green.
Not fixed: the test set is never tuned on. The fix (strip a leading bullet from an item label) is left for the
owner's word. The cross-file runs replayed fully from recordings with the same false greens (0 of 406, 2 of 473).

Per colour on test: green 99.6–100% right, yellow 94.1–99.8%, red 61.8–80.9%.

### Calibration (in-sample)

Rates: 270 pattern levels from 18,043 values on 2,960 documents (6 runs). Replayed with them: 3,649 green values,
0 wrong (upper bounds 0.37–0.98% per run). The fallback's own patterns: native tables it read and a check
confirmed, 165 right of 168 (shown yellow: the lower bound is under 99%); OCR tables, 18 of 24.

### The fallback

On test it was asked for 89 of 240 generated documents (134 requests, $0.0137), 72 hard (127, $0.0090) and 58
breadth (58, $0.0110). On the development split, once fixed, it read 82 more tables right and 6 wrong, and nothing
that was right before became wrong.

### Development split, start to end of the phase

Against the development runs before any phase 8 change: 161 values more right (102 generated, 35 hard, 24 breadth),
6 right before and not after. None of the six is green. Four are code readings that a check now flags red: two
scanned pay stubs' `period_end` (rules read a date before the period start; `date_order` fails), one scanned pay
stub's deductions (rules read part of the table where vision used to read it all; `sum_equals` fails), one receipt
photo's total (`sum_equals` fails). Two are yes/no questions of meaning whose re-recorded answer changed (an overdraft
fee now UNKNOWN; a lease's rent-rise answer rejected by the quote check). Each task's own comparison showed none
lost; they come from the combined changes and new recordings. Left for phase 9: no engine change after the test run.

### Real set

| Set | Phase 5 | Phase 8 |
| --- | --- | --- |
| CORD receipts, type given | 35.0%, 2 green | 34.6%, 0 green |
| CORD receipts, classified | | 32.1%, 0 green |
| W-2 forms, classified | 20 green, 0 wrong | 85.5%, 20 green, 0 wrong |
| CFPB agreements, 10 questions each | 89.5% of 107 answered | 89.5% of 107 answered |

Real receipts are still the gap: their items are not matched row for row (row recall 0%), and the two CORD greens
of phase 5 are now yellow. The real set never tunes the engine.

### Samples

Re-bundled: 7 samples, 22 recordings, 0 requests not recorded (Windows).

| Sample | Before | After |
| --- | --- | --- |
| Pay stub | 5 green, 7 yellow | 5 green, 7 yellow |
| Bank statement (planted instruction) | 9 yellow, transactions unread | **5 green**, 5 yellow; 121 rows; no field took the planted 0.00 |
| Scanned pay stub | 9 yellow, 1 red, 2 unread | 10 yellow, 1 red, 1 unread |
| Receipt photo | 6 yellow, 2 unread | 7 yellow (items read, sum check passes), 1 unread (tip, not printed) |
| Loan (planted bad math) | 4 yellow, 5 red | 5 yellow, 4 red (the amortization values stay red; the lender is no longer red) |
| Transactions XML | 4 yellow | 4 yellow |
| Lease with questions | 10 yellow, 1 red | 11 yellow |

**Linux recordings:** in the Docker image, OCR reads the scanned pay stub and the receipt photo slightly differently,
so some of their AI requests have other keys. They were recorded once inside the local container (8 requests, 2 new,
$0.0001 on the container's ledger) and added to `samples/recordings/`; replayed from the bundle alone in the image,
both samples make every request from recordings. On Linux the scanned pay stub shows 11 yellow and 1 unread (one
fewer red than on Windows, from the OCR difference); the receipt photo matches Windows.

The local `docker compose` check also found the service failing every run when its approved-schemas folder exists
but is empty; fixed (`service/steps.py`).

## Spend

| What | OpenAI |
| --- | --- |
| Development sets (twice: before and after the fallback fix) | $0.0412 |
| Calibration | $0.2447 |
| Test and real sets (run side by side) | $0.0520 |
| **Phase 8** | **$0.3379** of the $2.00 approved |

Ledger after: $2.2525 of the $4.50 cap. The Gemini comparison has its own ledger and results
(`docs/results/model-comparison.md`).

## Left for phase 9

The demo page: one scrolling story with a step-by-step replay inside it (the owner's pick). Before it: the Linux
recordings for the two OCR samples, and the owner's word on the item-label bullet.
