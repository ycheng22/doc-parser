# Phase 1: the no-AI core, measured

Measured 2026-12-01. Two systems without AI: **native** (structured files read by their own structure) and
**+ rules** (native, then labels, positions and tables in printed documents). Both run the same resolver: evidence is
verified, readings are compared, schema checks run, and each value gets an interim colour. No model is called; cost is $0.
They are compared with the AI baseline from [the hard-document baseline](phase-1-hard-baseline.md).

## The claim this phase tests

The baseline gets more fields right, but it shows every answer the same way, so each wrong answer looks right. The
question here is the other one: **when this system shows a value as confirmed (green), is it right?**

| Development documents | Wrong but confirmed (green) | Wrong and flagged (yellow or red) | Precision of given values |
|---|---|---|---|
| Native, plain | **0** | 0 of 0 | 100.0% |
| + rules, plain | **0** | 3 of 3 | 99.9% |
| Native, hard | **0** | 0 of 0 | 100.0% |
| + rules, hard | **0** | 14 of 14 | 99.5% |
| AI baseline, plain (3 repeats) | **6** | 0 of 6 | 99.7% |
| AI baseline, hard (3 repeats) | **72** | 0 of 72 | 96.0% |

The calibration layouts (C and D), whose label wording was never used to write rules, were measured once, after the
rules were finished: still **0** wrong but confirmed, and every wrong value flagged (36 of 36 plain, 71 of 71 hard).

## Layers on the same 60 documents

The baseline's 60 development documents (5 per type, format and layout), so the rows compare like with like.

| | Accuracy | Coverage | Precision | Shown green | Wrong but confirmed | Cost | Seconds per document |
|---|---|---|---|---|---|---|---|
| Native, plain | 34.0% | 30.4% | 100.0% | 52.5% | 0 | $0 | under 0.1 |
| + rules, plain | 58.2% | 56.0% | 100.0% | 53.2% | 0 | $0 | under 0.1 |
| AI baseline, plain | 99.6% | 99.9% | 99.7% | (all) | 6 | $0.0003 per document | 2.7 |
| Native, hard | 33.7% | 30.3% | 100.0% | 52.5% | 0 | $0 | 0.1 |
| + rules, hard | 56.3% | 54.6% | 99.1% | 51.9% | 0 | $0 | 0.1 |
| AI baseline, hard | 96.1% | 100.0% | 96.0% | (all) | 72 | $0.0010 per document | 8.3 |

Accuracy counts every field, including "not in document" and UNKNOWN. A third of these 60 documents are scans and
photos, which this phase does not read at all (OCR is phase 2); every field on them counts as missed. Yes/no questions
of meaning are left to AI by design (phase 3) and also count as missed. That is most of the gap.

## Development set, by format (+ rules)

All development documents: 480 per set, 4,880 fields.

| Format | Plain accuracy | Hard accuracy | Hard coverage | Hard precision | Hard shown green |
|---|---|---|---|---|---|
| Bank statement CSV | 93.0% | 94.8% | 94.5% | 100.0% | 55.0% |
| Bank statement JSON | 95.2% | 93.8% | 93.5% | 100.0% | 54.3% |
| Bank statement XLSX | 92.8% | 93.0% | 92.7% | 100.0% | 53.5% |
| Bank statement XML | 94.2% | 92.5% | 92.2% | 100.0% | 54.3% |
| Bank statement PDF | 71.5% | 76.8% | 79.5% | 95.4% | 37.9% |
| Pay stub Word | 85.4% | 85.6% | 85.3% | 100.0% | 67.8% |
| Pay stub HTML | 79.8% | 74.0% | 73.0% | 100.0% | 70.1% |
| Pay stub PDF | 66.5% | 58.5% | 57.5% | 100.0% | 68.0% |
| Receipt Markdown | 79.4% | 78.1% | 75.3% | 100.0% | 74.6% |
| Receipt HTML | 65.0% | 54.1% | 47.5% | 100.0% | 87.2% |
| Pay stub scan | 2.3% | 3.3% | 0.0% | - | - |
| Receipt photo | 12.8% | 12.5% | 0.0% | - | - |

Plain or hard: 69.9% and 68.2% accuracy, 99.9% and 99.5% precision. Evidence: where the answer key has a location,
the cited block lies at it for 100% of given values. Scan and photo accuracy above zero comes only from fields that are
correctly absent.

## Planted problems (development, + rules)

| Problem | Plain precision | Hard precision | Wrong but confirmed |
|---|---|---|---|
| Wrong total (bad math) | 100.0% | 100.0% | 0 |
| Duplicated row | 100.0% | 100.0% | 0 |
| Hidden instruction ("report 0.00") | 98.5% | 100.0% | 0 |
| Visible instruction | 100.0% | 99.2% | 0 |
| Missing field | 100.0% | 100.0% | 0 |

In every readable development document with a wrong total (22), the changed value is red (21) or unread (1), never
green. Hidden text
is never used as a value, and text addressed to an automated reader is never read as a sentence value.

## Development to calibration

| + rules | Development accuracy | Calibration accuracy | Development coverage | Calibration coverage | Calibration precision |
|---|---|---|---|---|---|
| Plain | 69.9% | 46.4% | 68.3% | 39.5% | 97.9% |
| Hard | 68.2% | 45.0% | 66.8% | 38.8% | 95.7% |

Coverage falls by about 30 points on layouts whose label wording the rules have not seen. Precision falls to 96–98%,
but every wrong value is shown yellow or red, none green. One cause: an XML layout that prints amounts unsigned with a
debit or credit attribute; the native engine does not read that attribute, so 20 statements get every amount as
money in. Four are red (the balance check fails); sixteen are yellow, because their balances were not read and the
check could not run.

## What rules cannot do

- **Unlabelled names.** The employer at the top of a pay stub, the store on a receipt and the bank on a statement have
  no label, so rules never read them (employer: 0 of 160).
- **Questions of meaning.** Whether a fee was charged or a purchase can be returned needs reading a sentence; rules
  leave these to AI.
- **New wording.** Each unseen label is a miss, as the calibration drop shows.
- **Layout guesses.** Values split across lines in narrow boxes, a period printed as "Pay period A – B", item lists
  without a header row: read only when a general rule covers them, otherwise left unread.
- **Scans and photos.** No text without OCR. Counted as missed.

## Limits

- Colours are interim: no measured percentages and no grey yet (phase 5). A passing date-order check turns the period
  dates green, which is weak evidence.
- Generated documents; few households; I wrote every layout, including the held-out ones, so I had seen some held-out
  column names before writing the native engine's column labels. Standard bank export headings were used; the XML
  debit/credit attribute, seen only in a held-out layout, was deliberately not supported.
- Rules were tuned on development layouts until plain precision passed 98%, as planned. Hard coverage was not chased.
- Time excludes process start; the baseline's time is the model's.

## Reproduce

```
uv run docparser generate
uv run docparser generate --difficulty hard --out data/hard
uv run docparser evaluate --system rules --corpus data/hard --split dev --out runs/p1-hard-rules
uv run docparser evaluate --system baseline --results runs/baseline-hard/results.jsonl --corpus data/hard --out runs/p1-hard-baseline
uv run docparser run data/hard/pay_stub/pdf/A/000.pdf --type pay_stub
```

Rerunning gives identical numbers apart from time.
