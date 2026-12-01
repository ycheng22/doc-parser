# Phase 0 baseline: AI on every page

Measured 2026-12-01. One request per document to `gpt-6-luna` (reasoning effort: none, prompt `baseline.v1`), with no
checks and no evidence. This is the system the parser has to beat. It was run twice.

| | Run 1 | Run 2 |
|---|---|---|
| Documents (development split, layouts A and B) | 60 (66 pages) | 60 (66 pages) |
| Fields right | 619 of 620 (99.8%) | **617 of 620 (99.5%)** |
| Model cost | $0.0284 | $0.0285 |

The two runs share 40 identical files (every PDF, scan and photo). The 20 spreadsheets changed some label wording between
runs. Tables below are run 2. Cost is about $0.0005 and time about 3.2 seconds per document.

## What went wrong

| Document | Run 1 | Run 2 |
|---|---|---|
| Pay stub PDF | employer "Cedarplike" for "Cedarpike" | employer "Cedar Pike" |
| Bank statement PDF | right | "overdraft fee charged?" answered NO, with an NSF fee of $35.00 listed |
| Pay stub scan | right | every deduction shifted up one row; first amount empty |

## What this means

- **The same file can give a different answer.** All three files above are byte-identical in both runs.
- **Nothing marked the wrong answers.** They came back in the same form as the right ones.
- **Two of the three can be caught by code.** The shifted deductions no longer add up to the printed total, and the fee
  line is in the transactions that the same answer returned.
- **There is little accuracy left to gain here.** These documents are easy, so accuracy alone will not show whether the
  layered parser is better. Harder documents are needed before layers are compared.

## Limits

- Generated documents are easier than real ones. There is no handwriting, and the scans and photos are mild.
- The 60 documents come from 18 households. All 10 receipts come from 2 households and all 10 pay stub PDFs from 2, so
  fields are far from independent and the true error rate is uncertain.
- 32 of the 620 fields are "not in document" or UNKNOWN. `returnable` has only one YES.
- 8 documents have a planted problem (4 visible injections, 1 hidden injection, 2 missing fields, 1 wrong total, no
  duplicate rows). All of their fields were right, but that is too few to claim resistance to prompt injection. The hidden
  injection is white text, which cannot be seen in a page image.
- Text is compared without regard to case or outer punctuation. Table rows may come in any order.
- The baseline is told the document type, and spreadsheets are sent as cell text because they have no page.
- The calibration and test splits were not used. Their label wording is partly different from these documents.

## Scoring corrections made while measuring

The first score was 98.1% on 20 documents. Every field scored wrong was inspected. These readings had the right value in a
shape the value normalizer rejected, and it was fixed on this same development split:

- a plus sign on money, which the model added although the page did not print it (`+$2,445.42`)
- a printed time after a date (`8 Dec 2026 10:57`)
- an invisible zero-width character inside a name

## Reproduce

```
uv run docparser generate
uv run docparser baseline --split dev --per-cell 5
```

Needs `OPENAI_API_KEY` in `.env`. Answers are recorded locally, so a second run costs nothing; delete the recordings to
ask again. Fonts differ between machines, so regenerated documents may not be byte-identical elsewhere.

## Overall

| | Fields | Accuracy | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|
| all | 620 | 99.5% | 3 | 0 | 0 | 99.4% | 99.4% |

## By document type

| | Fields | Accuracy | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|
| bank_statement | 300 | 99.7% | 1 | 0 | 0 | 100.0% | 100.0% |
| pay_stub | 240 | 99.2% | 2 | 0 | 0 | 96.8% | 96.8% |
| receipt | 80 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |

## By format

| | Fields | Accuracy | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|
| bank_statement / csv | 100 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| bank_statement / pdf | 100 | 99.0% | 1 | 0 | 0 | 100.0% | 100.0% |
| bank_statement / xlsx | 100 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| pay_stub / pdf | 120 | 99.2% | 1 | 0 | 0 | 100.0% | 100.0% |
| pay_stub / scan | 120 | 99.2% | 1 | 0 | 0 | 93.4% | 93.4% |
| receipt / photo | 80 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |

## By layout

| | Fields | Accuracy | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|
| bank_statement / A | 150 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| bank_statement / B | 150 | 99.3% | 1 | 0 | 0 | 100.0% | 100.0% |
| pay_stub / A | 120 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| pay_stub / B | 120 | 98.3% | 2 | 0 | 0 | 93.4% | 93.4% |
| receipt / A | 40 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| receipt / B | 40 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |

## By planted problem

| | Fields | Accuracy | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|
| bad_math | 10 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| injection_hidden | 12 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| injection_visible | 38 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| missing_field | 18 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| no planted problem | 542 | 99.4% | 3 | 0 | 0 | 99.3% | 99.3% |

## By field

| | Fields | Accuracy | Wrong | Missed | Invented | Row precision | Row recall |
|---|---|---|---|---|---|---|---|
| bank_statement.account_last4 | 30 | 100.0% | 0 | 0 | 0 | - | - |
| bank_statement.bank | 30 | 100.0% | 0 | 0 | 0 | - | - |
| bank_statement.closing_balance | 30 | 100.0% | 0 | 0 | 0 | - | - |
| bank_statement.opening_balance | 30 | 100.0% | 0 | 0 | 0 | - | - |
| bank_statement.overdraft_fee_charged | 30 | 96.7% | 1 | 0 | 0 | - | - |
| bank_statement.period_end | 30 | 100.0% | 0 | 0 | 0 | - | - |
| bank_statement.period_start | 30 | 100.0% | 0 | 0 | 0 | - | - |
| bank_statement.total_credits | 30 | 100.0% | 0 | 0 | 0 | - | - |
| bank_statement.total_debits | 30 | 100.0% | 0 | 0 | 0 | - | - |
| bank_statement.transactions | 30 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| pay_stub.deductions | 20 | 95.0% | 1 | 0 | 0 | 95.5% | 95.5% |
| pay_stub.earnings | 20 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| pay_stub.employee | 20 | 100.0% | 0 | 0 | 0 | - | - |
| pay_stub.employer | 20 | 95.0% | 1 | 0 | 0 | - | - |
| pay_stub.gross_pay | 20 | 100.0% | 0 | 0 | 0 | - | - |
| pay_stub.gross_pay_ytd | 20 | 100.0% | 0 | 0 | 0 | - | - |
| pay_stub.has_pay_correction | 20 | 100.0% | 0 | 0 | 0 | - | - |
| pay_stub.net_pay | 20 | 100.0% | 0 | 0 | 0 | - | - |
| pay_stub.pay_date | 20 | 100.0% | 0 | 0 | 0 | - | - |
| pay_stub.period_end | 20 | 100.0% | 0 | 0 | 0 | - | - |
| pay_stub.period_start | 20 | 100.0% | 0 | 0 | 0 | - | - |
| pay_stub.total_deductions | 20 | 100.0% | 0 | 0 | 0 | - | - |
| receipt.date | 10 | 100.0% | 0 | 0 | 0 | - | - |
| receipt.items | 10 | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% |
| receipt.merchant | 10 | 100.0% | 0 | 0 | 0 | - | - |
| receipt.returnable | 10 | 100.0% | 0 | 0 | 0 | - | - |
| receipt.subtotal | 10 | 100.0% | 0 | 0 | 0 | - | - |
| receipt.tax | 10 | 100.0% | 0 | 0 | 0 | - | - |
| receipt.tip | 10 | 100.0% | 0 | 0 | 0 | - | - |
| receipt.total | 10 | 100.0% | 0 | 0 | 0 | - | - |
