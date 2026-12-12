# Phase 8, engine gaps: design

Date: 2026-12-11. Parent spec: `docs/superpowers/specs/2026-11-30-doc-parser-design.md` (the phase table). Rules:
`docs/working-rules.md`. Calls marked *[Call]* are the author's, made in this document; the owner can overturn any of
them. Decisions marked *[Owner]* were made in conversation on 2026-12-11.

## 1. Intent

The demo page (now phase 9) will send visitors to the seven bundled samples on the live site. Checking them live
showed that most values are yellow. Most of that is the design working: a value is green only when a check confirms
it and its evidence pattern measured at least 99% right. But four of the samples are weaker than they should be,
and in every case the cause is a general engine bug, not something about that one file. Phase 8 fixes those bugs,
adds an AI fallback for tables that code still cannot read, and measures everything again, so that the demo shows
the engine as it really is, at its best, with numbers that describe the engine that is live. [Owner: fix the engine
gaps before the demo; the demo becomes phase 9.]

**Done when:** the four bugs are fixed at their source; the totals check and the AI table fallback exist; the
development and calibration sets have been run again and the rates rebuilt; the frozen test set has been run once
more and its result is published beside the phase 5 result; the real set has been run again; the samples are
re-recorded; and the results are in `docs/results/phase-8-engine-gaps.md`. Deploying the new engine to the live site
follows the usual merge and push, which the owner decides.

## 2. Goals, non-goals, anti-goals

**Goals**
- Fix the four root causes in section 4 where they start (approach C, section 3).
- A totals check for bank statements: opening balance + total credits − total debits = closing balance.
- An AI fallback that reads a table field code could not read, with every row checked against the lines it cites.
- Measure each fix on the development sets, rebuild the rates from calibration, run the frozen test set once more
  [Owner], and run the real set again.
- Re-record the seven samples so the live site shows the new engine.
- Correct the green rule where the app states it wrongly ("right at least 95% of the time"; the rule is a lower bound
  of at least 99%), on the Runs and Accuracy pages. *[Call: it is a statement about the engine, so it belongs here,
  not in the demo phase.]*

**Non-goals**
- The demo page, its design, GIFs, diagrams and README rewrite (phase 9).
- Any other UI change, including the "Paid AI is on" banner (phase 9).
- New document types, new fields, a new model, or changes to the green threshold or the rates method.
- The small phase 7 review findings listed under "Left for later" in `docs/results/phase-7-live-server.md`.

**Anti-goals** (would make the phase a failure even if every sample looked better)
- Tuning to the seven samples or to the test set. Each fix must be a rule that holds for any document; a sample that
  still looks weak after the general fixes is reported, not patched.
- Any change that lets a wrong value turn green. The test set's wrong-green count is the headline; one new wrong
  green is published as it is.
- AI-read table rows shown green without a passing check.
- A prompt injection that works through the new fallback. The bank-statement sample's planted instruction sits in
  text the fallback may send, so it must keep failing.
- Spending OpenAI money beyond a budget the owner approves.

## 3. Approaches

| | Approach | Trade-off |
|---|---|---|
| A | Fix each bug in code at its source | Follows "code reads first"; every fix is confirmed by a check or measured; no AI cost per document. Leaves tables that code still cannot read unread. |
| B | Send the failures to AI instead (tables to the column map or text AI, rejected answers to vision) | Fewer engine changes, but every such document costs AI money, AI-read tables cannot be confirmed row by row the way a check confirms them, and the bugs stay hidden under the AI. |
| **C** | **A, plus an AI fallback for tables code still cannot read** | **Covers the most; a larger phase. [Owner: picked C.]** |

## 4. Root causes found

Each was reproduced locally by replay at $0, with the same colours as the live site.

| Sample | What breaks | Consequence |
|---|---|---|
| Receipt photo | The item list has no header row ("Item / Amount"), so no table is found and `items` is never read. | The items-to-subtotal check is skipped. Each item line ("Rice 5lb $3.62") counts as a caption-and-value line the receipt type does not explain, so the classifier is not sure, an AI tie-break picks the type, and every value is capped at yellow, including those whose total check passed. |
| Bank statement (injection sample) | On page 2, one row's description wraps both above and below the line that holds its date and amounts. The table reader joins continuation lines only below a row, so it stops at "row 9 of p2t1 incomplete" and drops the whole table. | No transactions, so `balance_equals` (which needs `transactions.amount`) is skipped. Nothing on the statement can be green. |
| Loan agreement and lease | The signature row "Borrower signature / Lender representative / Date signed": the rules match the label "Lender" at the start of the cell "Lender representative" and take the next cell, "Date signed", as the lender. The lease's tenant fails the same way. | A junk second reading disagrees with the right one; text AI agrees with the right one, but the field stays red (`readings_disagree`). |
| Scanned pay stub | The money and date readers do not allow common OCR punctuation: "8 Dec 2025." (a trailing dot) and "$3.170.24-" (dots as thousands separators, a stray dash). | Text AI's pay date ("8 Dec 2025.") does not normalise, so the quote check rejects it ("value not in the quote"); the earnings row is incomplete, so `earnings` is not read. |

## 5. The changes

### 5.1 Item lists without a header (rules engine and classifier)

A table field whose columns are one text column and one money column (the receipt's `items` is the case today) can
also be read from a run of lines with no header: at least 2 consecutive lines, each made of text followed by exactly
one money amount at its end, holding no label of another field of the schema. The run ends at the first line that
holds another field's label (such as "Items total" or "Subtotal") or that does not have that shape. Each line becomes
one row, cited by its line. *[Call: at least 2 lines; only text-plus-one-amount tables, so a statement's dated rows
never take this path.]*

The classifier's count of unexplained lines (`classify/classifier.py`, `unexplained`) treats the lines of such a run
as explained when the schema has a table field of that shape, the same way it already treats the cells of a table
with a matching header.

Guard: the items-to-subtotal check (`sum_equals`) confirms the rows or turns them red.

### 5.2 Descriptions that wrap above their row (table reader)

In `engines/tables.py`, a row that holds only description text, directly followed by a row that has a date and an
amount but no description, belongs to that following row (its description comes first); a description-only row after
it still joins as a continuation, as today. *[Call: only a description-only line directly above a row whose own
description cell is empty; anything else stays a broken row.]*

Guard: `balance_equals` (opening + every transaction = closing) confirms the table or turns it red.

### 5.3 A label inside a longer caption (rules engine)

A label that is only the first word or words of a longer caption cell ("Lender" in "Lender representative",
"Borrower" in "Borrower signature") is not that field's caption: the rules take no value from the next cell for it,
and do not read the rest of the caption ("representative") as the value either. A label followed by its value in the
same cell, or a caption that is exactly the label (with or without a colon), works as today. *[Call: the builder
settles the exact test on the rules engine's existing caption matching; the outcome required is that neither "Date
signed" nor "representative" is read as a lender or a tenant, and that no field read today is lost on the
development sets.]*

### 5.4 OCR punctuation in money and dates (normalisers)

The normalisers in `contracts/values.py` accept, for money and dates only:
- for dates, one trailing `.`, `,`, `-`, `:` or `;`;
- for money, one trailing `.`, `,`, `:` or `;`. A trailing `-` keeps the meaning it already has in the money reader,
  a minus sign ("45.00-"), so the scan's "$3.170.24-" reads as −3,170.24 and its check then fails (red) rather than
  the row staying unread. *(Corrected while planning, 2026-12-11.)*
- dots used as thousands separators, only in the unambiguous form `1.234.567.89` (groups of exactly three digits,
  then a dot and exactly two digits).

Nothing else is loosened (a comma as the decimal mark, for one, stays unread). Because the quote check uses the same
normalisers, an AI answer copied with OCR punctuation now passes when its value is in the quoted line. The change
applies to native text as well; the development sets show whether it changes anything there.

### 5.5 Totals check for bank statements (schema and checks)

`bank_statement` gets a second balance check over its totals: opening balance + total credits − total debits =
closing balance, run when all four were read. A passing check confirms those four fields like any other check, so a
statement can be confirmed from its totals even when its table is unread. *[Call: bank statements only; whether the
credit card statement already has an equivalent is checked, and it gets one only if it uses the same four totals.]*
*[Call: whether this is a new check kind or `balance_equals` with signed parts is the builder's choice.]*

### 5.6 AI fallback for unread tables (text AI)

When a table field is still unread after code (no table found, or a broken row) and the AI engines are on, text AI is
asked to read it. Today text AI never reads tables (`engines/text_ai.py` skips them), so this is a new request:
- **What is sent:** the lines of the table's region, with their line ids: from the table's heading, label or broken
  table to the next line that holds another field's label, at most 80 lines. *[Call: 80 lines, one request per table
  field per document, output capped like vision's table answers.]*
- **What comes back:** the rows, each with its values and the id of the line or lines it was read from.
- **Checked before use:** every value of a row must be found in the lines it cites, with the same normalisers as the
  quote check. A row that fails is dropped and the table is marked incomplete, so no check over it can pass and it
  cannot be green.
- **Colour:** rows read this way are a new evidence pattern. They can be green only if the pattern is measured at
  least 99% right on calibration (at least 30 examples) and a check over the table passes, like any other value.
- **Recorded and replayed** like every AI answer, keyed by model, prompt version and content; the prompt is a new
  versioned file under `prompts/`. A replay miss is "AI unavailable", never a paid call.
- **Prompt injection:** the document's text is data, as in the other text AI prompts; the bank-statement sample must
  still show its planted instruction failing.
- Scans and photos keep using vision for OCR tables as today; the fallback is for the text path. *[Call]*

## 6. Measuring

Order, with the commands and sets the phase 5 plan (`docs/superpowers/plans/2026-12-08-phase-5-confidence.md`) used:

1. **Development sets, replay at $0**, before and after each fix: fields read, fields right, greens and wrong greens,
   per corpus. Each fix must not lose a field that was read right before; any loss is explained in the results.
2. **Price the new AI questions.** Changed readings change what is asked, so some questions will have no recording.
   Count the replay misses per set, price them at `gpt-6-luna` rates, and ask the owner for a budget before any paid
   run. The paid run records the answers; everything after replays.
3. **Calibration** (layouts C and D and the `data/cal2-*` sets, as in phase 5), then `docparser calibrate` rebuilds
   `config/rates.json` for the new fingerprint.
4. **Frozen test set (layout E), once more** [Owner], with the new rates frozen: the false-green table of phase 5,
   published beside the phase 5 result and labelled as the second run of the test set, after fixes found on the
   development samples. If it shows a wrong green, it is published as it is and the owner decides what follows; the
   test set is not used to tune anything.
5. **Real set again** (CORD receipts, CFPB agreements, W-2 forms), reported separately as in phase 5. The CORD
   receipts mostly have no item header, so 5.1 should show there.
6. **Layer comparison:** the system rows recomputed; the baseline rows are unchanged (the baseline does not use the
   engine).
7. **How often the fallback fires** and what it cost, per corpus.

## 7. Samples and the live site

- Re-bundle the samples (`scripts/bundle_samples.py`) and their recordings after the new rates exist.
- Expected, not forced: the receipt photo reads its items and is typed by the rules; the bank statement reads its
  transactions and passes its balance checks; the loan's lender and the lease's tenant are not red; the scanned pay
  stub reads its pay date and earnings. Whatever each sample really shows after the general fixes is what the results
  report.
- The live site must show the new results after deploy. A run's reuse key (`service/jobs.py`, `idempotency_key`)
  already holds the engine code hash and the rates file, so the new engine makes new sample runs by itself; no Neon
  row is deleted. *(Checked while planning, 2026-12-11.)*
- Merge and push are the owner's decision; the deploy workflows then put the new engine and app live.

## 8. Cost

- **OpenAI:** a budget the owner approves after step 6.2 prices the new questions. For scale: phase 3 priced a whole
  set of 480 documents at $0.05–0.12. Local ledger $1.91464728 and cloud ledger $0.0001 (ceiling $0.50) must together
  stay under $4.50.
- **Cloud:** none beyond today's; the new image replaces the old one (the registry keeps the 2 newest).

## 9. Constraints (from the working rules)

No automated tests unless the owner asks: checks are scripts under `.superpowers/` and replay runs. `uv` for Python.
Public repo: made-up names only, `scripts/check_public.py --all` clean; logs never carry document text; never print or
commit `.env` or a secret; never copy `~/.docparser/real/` or the private word list. Work on branch `phase-8`; commits
end with the co-author line; push only while the owner is in the session; merging is the owner's decision.

## 10. Docs to update

`docs/results/phase-8-engine-gaps.md` (new); the parent spec's phase table (8 becomes "Engine gaps", 9 "Demo"), its
section 6 notes where behaviour changed, and section 8's test-set note; `docs/working-rules.md` ("Next phases");
`README.md` status and headline numbers.

## 11. Left to the builder

The exact matching rules in 5.1–5.3 within the outcomes stated; the check's form in 5.5; the fallback's prompt
wording, region finding and output cap in 5.6; script names under `.superpowers/`; the order of fixes inside step 6.1.
