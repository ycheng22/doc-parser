# Phase 4: Breadth, measured

Measured 2026-12-07 and 2026-12-08. Phase 4 adds eight document types to the three of phases 0–3: bill, credit card
statement, insurance policy, lease, loan agreement, notice (tax letter or traffic ticket), tax form (W-2 only) and
transaction export. It also adds three new paths:

- **A classifier** names the type. Rules decide when one type clearly wins and explains the document; otherwise text
  AI picks from the registered types or "unknown".
- **Unknown documents** get a schema drafted by AI, checked by code, and read by the same engines.
- **Custom questions** a user adds to any document go to text AI and must quote a line.

The new types have plain documents only: 26 type-and-format cells, 10 documents per cell, 520 development documents
(layouts A and B) and 520 calibration documents (layouts C and D). The core three keep their plain and hard sets of
480 per split. Model `gpt-6-luna` throughout; prompts `text_ai.v2` (registry fields, unchanged since phase 3),
`text_ai.v3` (drafted schemas and custom questions), `column_map.v2`, `vision.v1`, `classify.v1`, `schema_draft.v1`.

Every run below classifies the document itself (`--classify`): the truth's type is not given. A document classified
as the wrong type scores every field as missed.

## The claim this phase tests

The question is the same as before: **when this system shows a value as confirmed (green), is it right?** The new
paths add new ways to be wrong, so they add rules for green:

- **A value is at most yellow** when the type was not a clear rules decision (AI picked it, or rules were unsure
  without AI), when the file may hold more than one document, when the schema was drafted by AI or approved from a
  draft, and for every custom question. The path says why.
- **A clear rules decision must explain the document.** The winner needs at least half of its labelled fields, and
  two keywords, its structure, or no caption-and-value line its labels do not explain. Without this, unseen types
  were claimed by a similar known type and shown green (11 values in the first leave-one-out run).
- **Vision confirms a code reading only when the code's label is on the value's line.** On a form drawn as boxes,
  rules can take the value of the box above or below; vision then re-reads the crop of that same box and agrees. That
  is one reading, not two (see [Disclosures](#disclosures-and-what-moved)).

| `--system vision --classify` | Documents | Green values | Wrong but confirmed (green) | Wrong and flagged (yellow or red) | Precision of given values |
|---|---|---|---|---|---|
| New types, development | 520 | 835 | **0** | 138 of 138 | 96.6% |
| Plain core, development | 480 | 1,555 | **0** | 3 of 3 | 99.9% |
| Hard core, development | 480 | 1,521 | **0** | 28 of 28 | 99.4% |
| New types, calibration | 520 | 519 | **0** | 131 of 131 | 96.6% |
| Plain core, calibration | 480 | 581 | **0** | 79 of 79 | 97.9% |
| Hard core, calibration | 480 | 796 | **0** | 163 of 163 | 95.8% |

All eleven types: **0 wrong green of 3,911 green values on development and 0 of 1,896 on calibration.** Calibration
was run once, with the final code, and is published as it is.

## Layers on the baseline's 104 documents

The AI baseline (AI on every page, phase 0's method) read 104 development documents of the new types: files 000 and
001 of each type, format and layout cell. The system's rows are the full development runs cut to those documents.
Every layer classifies; without AI the classifier is rules only (all 520 new-type development documents are clear
rules decisions, so the type is the same in every row).

| New types, 104 documents | Accuracy | Coverage | Precision | Shown green | Wrong but confirmed | Wrong and flagged | AI cost per document |
|---|---|---|---|---|---|---|---|
| Native | 10.4% | 7.7% | 100.0% | 0.0% | 0 | 0 of 0 | $0 |
| + rules | 55.7% | 56.5% | 97.4% | 24.8% | 0 | 12 of 12 | $0 |
| + OCR | 74.0% | 76.3% | 95.4% | 20.0% | 0 | 29 of 29 | $0 |
| + text AI | 95.6% | 98.4% | 96.9% | 19.5% | 0 | 25 of 25 | $0.00014 |
| **+ vision** | **95.5%** | **98.4%** | **96.8%** | 19.7% | **0** | 26 of 26 | $0.00016 |
| AI baseline (one pass) | 98.0% | 100.0% | 98.0% | (all) | **17** | 0 of 17 | $0.00054 |

Accuracy by type, same 104 documents:

| Type | Native | + rules | + OCR | + text AI | + vision | AI baseline |
|---|---|---|---|---|---|---|
| bill | 5.5% | 60.2% | 79.7% | 100.0% | 100.0% | 98.4% |
| credit card statement | 0.8% | 48.5% | 72.7% | 94.7% | 93.9% | 100.0% |
| insurance policy | 5.0% | 79.2% | 79.2% | 95.0% | 95.0% | 92.5% |
| lease | 3.7% | 50.9% | 75.0% | 96.3% | 96.3% | 100.0% |
| loan agreement | 4.6% | 66.7% | 66.7% | 95.4% | 95.4% | 97.2% |
| notice | 3.6% | 28.6% | 82.1% | 95.2% | 95.2% | 97.6% |
| tax form (W-2) | 0.0% | 25.0% | 50.0% | 90.0% | 90.0% | 99.2% |
| transaction export | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

On all 520 development documents: 11.2% → 57.3% → 75.3% (+ OCR) → 95.8% (+ text AI) → 95.8% (+ vision). The
paid `--system vision` run took a median 1.15 seconds per document; the baseline a median 1.6.

About the baseline: PDFs, scans and photos are sent as page images and CSV/XLSX as cells, as in phase 0. Files the
phase 0 baseline could not open are sent as text: HTML, Markdown, JSON and XML as the raw file (markup included), Word
as its paragraphs and table rows. The baseline's 17 wrong or invented answers (5 insurance installment tables, 4 flood
answers, 2 autopay, 2 variable rate, 2 must-appear, 1 prepayment penalty, 1 employer) are all shown as confirmed;
none sits inside a failing check.

Where the new types lose accuracy (development, `--system vision`): every wrong value is yellow or red.

- **W-2s (74 wrong or invented, 73 of them on scans and photos).** Layout B prints a box's value above its
  caption; rules take the box below, checks catch the Social Security and Medicare boxes (red), the others stay
  yellow. On photos, OCR loses the box numbers and rules take the next caption ("Employee's SSN") as the employee.
- **Lease scans (20).** OCR drops the comma in the address ("565 Alder St Stonebrook"); the scorer counts it wrong.
- **Loan PDF lender (11, 10 of them layout B).** The signature row "Lender representative / Date signed": the
  label "Lender" starts the caption and rules take the next cell.
- **Credit card issuer (12).** On layout B the brand line ("Velmora Bank Card") is the issuer; text AI answers the
  bank's name.
- **Missed tables (33).** Insurance installments and credit card rows print the month and day only; rules take the
  year from a `period_start`/`period_end` field, which the policy does not have and the card prints as a range.
  Missed, never wrong.

## Targets (spec 8)

| Target | New types | Plain core | Hard core | Met? |
|---|---|---|---|---|
| False green at most 1% | 0 of 835 green on development, 0 of 519 on calibration | 0 of 1,555; 0 of 581 | 0 of 1,521; 0 of 796 | **Met** on all eleven types |
| Accuracy at least the baseline's | 95.5% against 98.0% (104 documents) | 94.8% against 99.5–99.7% (60 documents) | 94.5% against 95.6–96.8% | **Missed**, by 2.5, 5 and 1–2 points |
| ... at no more than 25% of its AI cost | $0.00016 is 30% of $0.00054 | $0.00017 is 57% of $0.0003 | $0.00018 is 18% of $0.0010 | Missed on new types and plain; met on hard |

The core rows use phase 3's 60-document baseline sample and its three baseline passes, with `--system vision
--classify` cut to the same documents. The accuracy target is missed again; on the new types the gap (2.5 points) is smaller than phase 3's gap on the core types.
The baseline shows its 17 wrong answers as right; this system shows none of its 26 wrong values as right. The cost
target is missed narrowly on the new types: one text AI call per document is most of the cost, and many of the new
documents are short.

## Classifier

| Set | Documents | Type right | Decided by rules | Rules decisions wrong | AI tie-breaks (right) | Unknown | Green values on wrong-type documents |
|---|---|---|---|---|---|---|---|
| New types, development | 520 | 100.0% | 100.0% | 0 | 0 | 0 | 0 |
| Plain core, development | 480 | 100.0% | 91.7% | 0 | 40 (40) | 0 | 0 |
| Hard core, development | 480 | 99.6% | 93.1% | 0 | 31 (31) | 2 | 0 |
| New types, calibration | 520 | 100.0% | 72.3% | 0 | 144 (144) | 0 | 0 |
| Plain core, calibration | 480 | 91.5% | 53.5% | 0 | 223 (182) | 0 | 0 |
| Hard core, calibration | 480 | 90.8% | 69.4% | 0 | 146 (103) | 2 | 0 |

- **Rules decisions wrong: 0, green fields on them: 0**, on every set. Every rules decision was right.
- **Tie-breaks** cost $0.00004–0.0001 each. On development they are the receipts the coverage rule leaves unsure
  and 5 hard pay stub scans; on calibration they come from every format of the new layouts.
- **The calibration miss is one confusion:** every bank statement CSV of layouts C and D (40 plain, 40 hard) and 2
  hard XLSX files were tie-broken to **transaction export**. A bank's CSV of dated, signed rows is close to what an
  export is; the development CSVs were rules decisions, so this was not seen before calibration. These 82 documents
  are 8% of the core calibration fields, all scored missed, and none shows a green value: an AI-picked type is capped
  at yellow. The other misses are 3 receipt photos (1 to bill, 2 unknown, one of them with no text at all) and the
  2 textless hard receipt photos on development.
- **Several documents:** 0 of 2,960 files were flagged. The made-up file that joins a pay stub scan and a receipt
  photo is flagged, and its 3 values that would be green are shown yellow ("the file may contain several
  documents").
- **Held-out wording of one type in another type's schema.** Ten schema labels and keywords equal, as whole phrases, wording that only
  another type's held-out layouts print (`generator/labels.py`, `HELD_OUT`): the notice keyword "balance due" and the
  bill label "Balance due" are receipt total wording (calibration); bill "Vendor" is receipt merchant wording (test);
  bill "Issue date" is pay stub pay date wording (calibration); bill "Service" is receipt tip wording and pay stub
  "Company" is bill vendor wording (both calibration); the credit card money-in label "Purchases" is receipt items
  wording (calibration); and the "Transaction date" column label of bank statements, credit card statements and
  exports is receipt date wording (calibration). No type carries its own held-out wording as a whole phrase; the classifier also matches words inside longer text, so
  a few generic keywords appear within held-out wording too (pay stub "gross pay" inside a W-2 calibration label,
  pay stub "deductions" inside its own "Pay before deductions"). This breaks the plan's
  literal rule (no held-out wording in any schema). Its effect is to make calibration documents harder to tell apart
  (a calibration receipt that prints "Balance due" gives a point to bill and notice), not to raise a type's accuracy
  on its own documents. The labels are not changed after calibration, since that would need calibration again; they
  are replaced in phase 5.

## Yes/no questions

Every yes/no answer is yellow: a quote proves the text exists, not that it was understood. Truth is YES, NO or
UNKNOWN (the document does not say); right means the same answer.

| Question | Development | Calibration |
|---|---|---|
| bill: autopay on? | 80 of 80 | 80 of 80 |
| credit card: promotional rate ending? | 56 of 60 | 55 of 60 |
| insurance: flood covered? | 57 of 60 | 59 of 60 |
| lease: can rent rise mid-lease? | 60 of 60 | 60 of 60 |
| loan: prepayment penalty? | 60 of 60 | 59 of 60 |
| loan: variable rate? | 58 of 60 | 55 of 60 |
| notice: must appear? | 60 of 60 | 60 of 60 |
| bank statement: overdraft fee? (plain / hard) | 199 of 200 / 200 of 200 | 159 of 200 / 157 of 200 |
| pay stub: pay correction? (plain / hard) | 160 of 160 / 160 of 160 | 158 of 160 / 158 of 160 |
| receipt: returnable? (plain / hard) | 120 of 120 / 117 of 120 | 119 of 120 / 117 of 120 |

Of the bank statement calibration misses, 40 and 42 are the misclassified CSVs (their answer is not given). The
promotional-rate misses on development include one deciding sentence that retrieval did not send: BM25 ranked
shorter lines with the question's common words higher. Lease rent rise, loan prepayment and variable rate find their
clause through labels taken from development clause headings, and the generator prints the same clause texts in
every layout, A to E; **calibration does not show that these three hold on other clause wording.**

## Must-not-miss fields

Recall of must-not-miss values present in the document (amount due, due or respond-by date, minimum payment, must
appear), new types, `--system vision`:

| Field | Development | Calibration |
|---|---|---|
| bill amount due | 80 of 80 | 80 of 80 |
| bill due date | 80 of 80 | 80 of 80 |
| credit card minimum payment | 59 of 59 | 58 of 59 |
| credit card payment due date | 60 of 60 | 60 of 60 |
| notice amount due | 56 of 58 (1 wrong, red) | 54 of 54 |
| notice respond-by date | 58 of 60 | 60 of 60 |
| notice must appear (YES or NO) | 30 of 30 | 40 of 40 |
| **All** | **423 of 427 (99.1%)** | **432 of 433 (99.8%)** |

Without AI (`--system ocr`) development recall is 390 of 427 (91.3%); every "must appear" answer comes from text AI.
The table counts values present in the document; on calibration a notice amount due was also given on 2 of the 6
notices that have none (invented, both yellow, counted among the wrong and flagged values).

## Unknown documents (leave one type out)

For each of the eleven types, 5 documents of that type are run with the type removed from the registry the
classifier sees (`--system text --classify --hold-out TYPE`). The right outcome is "unknown", a drafted schema, and
no green value on any schema.

| Held out (5 documents each) | Development: said unknown | Development: value recall of drafts | Calibration: said unknown | Calibration: value recall of drafts |
|---|---|---|---|---|
| bank statement | 0 | – | 0 | – |
| bill | 5 | 96.7% | 5 | 100.0% |
| credit card statement | 0 | – | 0 | – |
| insurance policy | 5 | 97.5% | 5 | 100.0% |
| lease | 5 | 94.9% | 5 | 97.4% |
| loan agreement | 5 | 100.0% | 5 | 100.0% |
| notice | 4 | 77.3% | 5 | 92.6% |
| pay stub | 5 | 93.3% | 5 | 91.1% |
| receipt | 4 | 100.0% | 3 | 76.5% |
| tax form | 5 | 85.7% | 3 | 55.2% |
| transaction export | 0 | – | 0 | – |
| **all 55** | **38 (69%)** | **93.3%** | **36 (65%)** | **90.8%** |

Value recall is the share of the truth's values (not tables or yes/no) equal to some drafted field's value. Bank
statements, credit card statements and transaction exports are never called unknown: with their own type removed, AI
picks one of the other two, which is a fair reading, and the values are capped at yellow.

**Green values on held-out documents, under any schema: 0 on development and 0 on calibration** (55 documents
each; the calibration documents were drawn the same way, 5 per type with a fixed seed). Drafted values without
evidence: 0. On calibration, documents not called unknown went to a neighbouring type by AI tie-break (2 tax forms to
pay stub, 2 receipts to bill, 1 credit card statement to bill, and the three tabular types among themselves), all
capped at yellow. The weak drafts are W-2s: a draft's labels can pick up printed box numbers as amounts (yellow, with
evidence).

The coverage rule behind these numbers was chosen on the development documents above, so the development 0 is
in-sample; the calibration documents were not seen. A drafted document costs $0.0005–0.0011 at list prices; it gets
$0.002 of AI allowance more than other documents, for the draft (spec 6.7, 6.12).

After these runs, review found that the column map still put a drafted schema's AI-written title and table
descriptions into its request as instructions; it now uses a generic title and marks the descriptions as data, as
text AI does. The development leave-one-out runs were re-recorded with the fix ($0.0008, the column-map requests of 9 documents): the
table above is unchanged (only two rejection reasons of column-map answers that were not used anyway changed). The
calibration leave-one-out runs were measured before this fix; the change touches only the column-map request for
drafted tables, and every value from those runs is at most yellow.

## Custom questions

Two questions per type (`config/questions.yaml`), worded without the schema's labels, scored against a schema
field's truth. Every answer is yellow and has a line and a quote.

| | Questions | Right | Wrong or invented (yellow) | Missed |
|---|---|---|---|---|
| Development sample, first rule (55 documents) | 110 | 82 (74.5%) | 0 | 28 (23 not found in the lines sent) |
| Development sample, final rule (same 55) | 110 | 100 (90.9%) | 2 | 8 |
| Calibration, new types (520) | 1,040 | 910 (87.5%) | 31 | 99 |
| Calibration, plain core (480) | 960 | 865 (90.1%) | 3 | 92 |
| Calibration, hard core (480) | 960 | 721 (75.1%) | 8 | 231 |

The first measure sent questions through the same lexical search as schema fields, which cannot find a line the
question does not name. The rule "send the whole document when its visible lines fit in 6,000 characters" was
chosen after that measure, on the same 55 documents, so **90.9% is in-sample**; calibration is the honest number. The
misses there are long documents that do not fit and go through search (hard bank statements: 214 of 400; insurance
policies: 42 of 120), and the 82 misclassified bank CSVs, whose questions count as missed. The invented answers are
mostly "the earliest day this file covers" on exports that print no period start (answered with the first row's
date). A failed or rejected question is empty, never a made-up value. Questions cost $0.0001 per document.

## Core three since phase 3

| `--system vision` | Plain: accuracy | Plain: shown green | Plain: wrong | Hard: accuracy | Hard: shown green | Hard: wrong |
|---|---|---|---|---|---|---|
| Phase 3, development, type given | 95.9% | 37.5% | 6 | 95.9% | 35.0% | 39 |
| Phase 4, development, type given | 96.0% | 37.6% | 3 | 96.2% | 35.6% | 28 |
| Phase 4, development, `--classify` | 96.0% | 35.1% | 3 | 96.2% | 34.0% | 28 |
| Phase 3, calibration, type given | 88.8% | 26.1% | 79 | 88.6% | 25.2% | 164 |
| Phase 4, calibration, `--classify` | 81.4% | 15.4% | 79 | 81.0% | 20.6% | 163 |

What moved, type given: a table rule (a heading line that carries an amount is never a direction heading) fixed 3
plain and 11 hard bank PDFs whose rows were wrong; quotes that begin with the cited line's own label ("L29: ...") are
no longer rejected, adding 5 plain and 6 hard correct yellow values; and 4 pay stub `gross_pay_ytd` values went from
green to yellow under the vision rule above (the caption prints below the amount). With `--classify`, the receipts
the coverage rule leaves unsure go to an AI tie-break and are capped at yellow: green falls 2.5 points on plain and
1.6 on hard. On calibration the drop is mostly the bank CSV confusion (8% of fields missed) and the caps on the 223
and 146 AI-picked documents. Wrong values barely moved on calibration (79 to 79, 164 to 163), and wrong green stayed
0.

## Development to calibration

| `--system vision --classify` | Accuracy | Coverage | Precision | Shown green | Wrong but confirmed | Wrong and flagged | AI cost per document |
|---|---|---|---|---|---|---|---|
| New types, development | 95.8% | 98.9% | 96.6% | 20.7% | 0 | 138 of 138 | $0.00016 |
| New types, calibration | 92.0% | 94.7% | 96.6% | 13.5% | 0 | 131 of 131 | $0.00022 |
| Plain core, development | 96.0% | 95.9% | 99.9% | 35.1% | 0 | 3 of 3 | $0.00013 |
| Plain core, calibration | 81.4% | 88.7% | 97.9% | 15.4% | 0 | 79 of 79 | $0.00019 |
| Hard core, development | 96.2% | 96.6% | 99.4% | 34.0% | 0 | 28 of 28 | $0.00014 |
| Hard core, calibration | 81.0% | 90.4% | 95.8% | 20.6% | 0 | 163 of 163 | $0.00027 |

Calibration costs are without the custom questions asked in the same runs ($0.0001 per document more).

The new types lose 4 points on new layouts, less than the core three did in phase 3 (7 points). Rules know fewer
labels, so text AI chooses 46% of the values shown (22% on development) and is right 97.7% of the time. The losses
are mostly tables: credit card rows, mostly on layout C (headers matched by labels, so the column map is not
asked, yet no row was read), transaction exports on layout C (the same) and D (the sign is an XML attribute, so
amounts are read without it; red by the duplicate check), and insurance installments. Shown green falls from 20.7% to 13.5%, mostly because
28% of the documents were AI tie-breaks. Every wrong value is still flagged.

## Disclosures and what moved

- **No wrong green was found in the measured runs**, so no fix was made after them. One rule was changed before
  calibration because review found it could make one: on W-2 box grids, vision re-reading the box rules had chosen
  was counted as a second reading. On the 40 development W-2 scans and photos it had turned 10 right values green
  and given 34 red values the reason "document does not add up" on documents that add up. Under the rule (vision
  confirms a code reading only when the label is on the value's line) those are yellow and "may be misread". The
  cost: W-2 scans and photos show almost no green (0.0% and 0.5% on development), and 4 core pay stub values lose
  green.
- **Tuning.** The tuning subset is 24 development documents of the new types (`config/tuning/breadth.txt`, none in the
  baseline sample), tuning spend $0.0037. Two changes came from it: the cited line's label is removed from a quote
  before it is checked, and the receipt-shaped "nothing unexplained" way to a clear rules decision. Earlier tasks
  tuned on development documents too: classifier keywords from development wording (`purchases` was replaced by
  `purchases and fees`, since "purchases" is calibration wording); the coverage rule (on development documents and
  the leave-one-out set); clause-heading labels for three yes/no fields; the whole-document rule for questions.
  None changed after calibration. The test set (layout E) was generated and not run.
- **Drafted documents' text requests** moved to `text_ai.v3` (descriptions framed as data); the leave-one-out runs
  were re-recorded for $0.0038 with the same drafted-value recall. The column map's requests for drafted tables now
  frame the descriptions as data too (after the measured runs; see [Unknown documents](#unknown-documents-leave-one-type-out)).
- **Prompts for registry fields did not change** (`text_ai.v2`), so phase 3's recordings still replay.

## Spending

Phase 4 spent **$0.55** of its $1.00 budget:

| Step | Spent |
|---|---|
| Classifier, drafts, questions and fixes (tasks 6–9) | $0.0721 |
| AI baseline, 104 documents | $0.0564 |
| Tuning subset | $0.0037 |
| Development runs | $0.0667 |
| Calibration, three sets, custom questions included | $0.3209 |
| Leave one type out on calibration | $0.0310 |
| Column-map fix: development leave-one-out re-recorded | $0.0008 |

The project ledger stands at **$1.18** of $4.50. Breadth development cost $0.06 to record; plain and hard development
were replays apart from 14 bank PDFs whose requests changed and 71 tie-breaks ($0.0045). Paid runs went through the
CLI with the ledger capped below the phase limit, so no run could pass $1.64.

A rerun of every published AI run with `--provider replay` gives identical results at $0: the seven development and
calibration runs (3,480 documents, every result equal apart from timing, the same report tables and the same cost)
and, before the column-map fix, the 11 calibration leave-one-out runs (55 documents); with the final code, 5 drafted
calibration documents that asked the column map have no recording for their changed request. The development leave-one-out runs, replayed with the
final code, give the table above unchanged (two documents differ from task 9b's runs only in a path's wording).
Every answer is recorded under `~/.docparser/`.

## Left for phase 5

- **Measured percentages** per evidence pattern, grey for "not in document", the frozen test run and the real set.
- **Classifier:** bank statement CSVs against transaction exports on new layouts; a rule from the file's own fields
  (balances) rather than the AI's choice.
- **Held-out wording:** replace the ten schema labels and keywords that equal another type's held-out wording (see
  [Classifier](#classifier)).
- **Tables:** short month/day dates when the period is a range or not a `period_*` field; reading a table whose headers
  matched but whose rows were not read (ask the column map); export amounts whose sign is an attribute (`type="debit"`).
- **Rules:** box grids that print the value above the caption; a label that only starts a longer caption; OCR that
  drops commas.
- **Retrieval** for long yes/no questions and long documents (the promotional-rate miss; custom questions on long
  documents), and clause wording other than the generator's.
- Hard documents and handwriting for the new types, 1099 forms and checkboxes (cut from this phase with the owner's
  approval); cross-file checks (pay stub to W-2, bill to bank charge).
