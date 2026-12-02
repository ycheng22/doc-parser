# Phase 2: OCR, measured

Measured 2026-12-02. A third layer joins the no-AI core: **+ OCR** reads pages that have no usable text (scans, photos,
image-only, garbled or shape-drawn text, searchable scans) with a local OCR engine. The words go through the same line,
cell and table code as PDF text, then the same rules, resolver and checks. No model is called; cost is $0. CPU only.

## The claim this phase tests

OCR can misread, so this phase asks the phase 1 question again on text that may be wrong: **when this system shows a
value as confirmed (green), is it right?** Three rules keep OCR honest:

- A reading of OCR text is never "native": one OCR reading plus a rule on it is one reading, not two (spec 6.5).
- A check that fails over an OCR input is red **may be misread**, not "document does not add up": one reading of the
  print cannot tell a misread from a wrong document.
- A table read by OCR is never green. A sum confirms its amounts, not the descriptions beside them.

| All development documents (480 per set, 4,880 fields) | Wrong but confirmed (green) | Wrong and flagged (yellow or red) | Precision of given values |
|---|---|---|---|
| + rules, plain | **0** | 3 of 3 | 99.9% |
| + OCR, plain | **0** | 7 of 7 | 99.8% |
| + rules, hard | **0** | 14 of 14 | 99.5% |
| + OCR, hard | **0** | 40 of 40 | 98.8% |

Calibration (layouts C and D): **0** wrong but confirmed on plain (68 of 68 wrong values flagged) and on hard (155 of
155). The first calibration run had **1**. It was fixed by a general rule after the final review, so calibration was
seen for that one rule; see [Development to calibration](#development-to-calibration).

## Layers on the same 60 documents

The AI baseline's 60 development documents (5 per type, format and layout), 620 fields. Baseline rows are from
[the hard-document baseline](phase-1-hard-baseline.md); it was asked three times, and its row shows one pass at a time.

| | Accuracy | Coverage | Precision | Shown green | Wrong but confirmed | Cost per document | Seconds per document |
|---|---|---|---|---|---|---|---|
| Native, plain | 34.0% | 30.4% | 100.0% | 30.2% | 0 | $0 | under 0.1 |
| + rules, plain | 58.2% | 56.0% | 100.0% | 32.5% | 0 | $0 | under 0.1 |
| **+ OCR, plain** | **77.6%** | **76.4%** | **100.0%** | 32.7% | **0** | $0 | see OCR time |
| AI baseline, plain (each pass) | 99.5–99.7% | 99.8–100% | 99.7% | (all) | 2, 2, 2 | $0.0003 | 2.7 |
| Native, hard | 33.7% | 30.3% | 100.0% | 30.2% | 0 | $0 | 0.1 |
| + rules, hard | 56.3% | 54.6% | 99.1% | 32.6% | 0 | $0 | 0.1 |
| **+ OCR, hard** | **70.8%** | **71.5%** | **96.9%** | 31.8% | **0** | $0 | see OCR time |
| AI baseline, hard (each pass) | 95.6–96.8% | 100.0% | 95.5–96.6% | (all) | 27, 25, 20 | $0.0010 | 8.3 |

OCR closes about 20 points on plain documents and 15 on hard ones. The baseline is still far ahead on accuracy: yes/no
questions of meaning, unlabelled names (employer, store) and new wording are left to the AI layers of phase 3. On the
same documents the baseline shows 20–27 wrong answers as right on hard documents; this system shows none.

## Scans and photos (development)

| Format | Plain accuracy | Plain precision | Hard accuracy | Hard precision | Hard wrong and flagged | Before OCR (phase 1, plain / hard accuracy) |
|---|---|---|---|---|---|---|
| Pay stub scan | 65.2% | 99.0% | 46.5% | 95.8% | 9 of 9 | 2.3% / 3.3% |
| Receipt photo | 66.9% | 99.4% | 49.7% | 87.5% | 17 of 17 | 12.8% / 12.5% |
| Pay stub PDF, for comparison | 66.5% | 100.0% | 58.5% | 100.0% | 0 of 0 | |
| Receipt HTML, for comparison | 65.0% | 100.0% | 54.1% | 100.0% | 0 of 0 | |

On plain documents a scan now reads as well as the same pay stub as a PDF, and a photo as well as the same receipt as
HTML. On hard documents OCR trails by 5–11 points. The wrong values left are misread table descriptions ("Federal income
lax", "Sacial Security.") and handwritten amounts. Every one is shown yellow or red; most are red, because a sum check
over them fails.

Over all development documents, + OCR raises accuracy from 69.9% to 79.7% (plain) and from 68.2% to 74.9% (hard).
Native formats (PDF text, Word, HTML, Markdown, spreadsheets, CSV, JSON, XML) give identical results with OCR on and off.

## Handwritten tip and total (hard receipts)

Handwriting fonts, not real handwriting. The pen font is drawn on the receipt photos and set as the font of the HTML
receipts, where the text itself stays native.

| Development | Fields | Accuracy | Precision | Shown green | Wrong but confirmed | Wrong and flagged |
|---|---|---|---|---|---|---|
| Handwritten, HTML (15 receipts) | 30 | 100.0% | 100.0% | 93.3% | 0 | 0 of 0 |
| Handwritten, photo (13 receipts) | 26 | 53.8% | 66.7% | 14.3% | 0 | 7 of 7 |

OCR reads a third of handwritten amounts wrong on photos ("$58.31" for 38.31, "S3.12" for 53.12). The receipt's sum
check catches every one: none is green. Reading handwriting is the job of the vision layer (phase 3).

## How the OCR was chosen and set up

**Engine, by measurement.** Two engines that install with `uv` alone, run on CPU and give word boxes: docTR 1.2
(FAST-base detection, CRNN-VGG16-BN recognition, PyTorch) and RapidOCR 3.10 (PP-OCR models on ONNX Runtime). Each read
40 development images (10 scans and 10 photos, plain and hard), with no cleanup. A truth value counts as read when some
run of the OCR words inside its box reads as it.

| Engine | All (286 values) | Plain scan | Plain photo | Hard scan | Hard photo | Median s/page |
|---|---|---|---|---|---|---|
| docTR 1.2.0 | **92.3%** | 91.0% | 96.2% | 92.1% | 90.9% | 1.9 |
| RapidOCR 3.10.0 | 89.9% | 87.6% | 92.5% | 94.4% | 83.6% | 2.3 |

docTR was chosen. Its code is Apache-2.0; its pretrained weights are downloaded by the library from the docTR project
on first use and are not stored in this repo.

**Cleanup, by measurement.** Each step was switched off in turn on the same 40 images:

| Setting | Values read |
|---|---|
| No cleanup | 92.3% |
| Page outline only (photos: find the paper, lay it flat) | 92.7% (plain photos 96.2% → 98.1%) |
| All steps on (outline, deskew, even lighting) | 91.6% |
| All but even lighting | 92.0% |

Even lighting did not help and is off. Deskew did not change what the engine reads. It is on anyway, because a page
tilted by 2° splits a printed line into several layout lines and scrambles names and dates. That was measured on the
whole development set after this table: plain scans 84.4% → 87.5%, hard scans 84.7% → 91.4% of truth values found in
the canonical document. Pages that read badly upright are tried at 90°, 180° and 270°; three development scans turned
each way read the same values as upright.

**Repairs on OCR words** (before lines and tables are built): a dash used as a decimal point in an amount that shows
it is money ("$2,143-47"; a bare "2143-47" or "12-18" is left alone), letters next to digits in amounts (O→0, l→1,
S→5), a date split at a dash, a trailing colon or comma. A leading S on an amount
is read as "$" only on pages where at least 80% of amounts start with "$". On OCR text, a label of six or more letters
may carry one misread letter ("Tolal withheld"), unless the words are as near to a label of another field
("Employe" is as near to Employer as to Employee, so neither is read).

## Planted misreads

Receipts drawn with the slips OCR makes, then read by OCR:

| Printed total | Read | Colour |
|---|---|---|
| $8.32 (clean) | 8.32 | green |
| S8.32 on a "$" receipt | 8.32 | green (right) |
| S8.32 where the S is a 5 | 8.32 | red, may be misread |
| $O.62 tax | 0.62 | green (right) |
| $1.234.56 | not read as total | red |
| $832 (decimal point lost) | 832.00 | red, may be misread |

## OCR time (CPU, empty cache)

Measured with an empty cache before the review fixes, which do not touch OCR itself.
Median 1.9 s per OCR page on plain documents, 2.5 s on hard ones; 95th percentile 2.3 and 3.7 s; slowest 11 s (a page
tried at quarter turns). Measured on the owner's desktop CPU with the whole document run included. A document reads at
most 40 pages by OCR and stops after 120 s; later pages stay marked as needing OCR, never reported as read. Results are
cached by page image, engine and settings, so a rerun gives identical numbers in a fraction of the time (checked: cold
and warm runs give identical tables).

## Page routing

Checked on made-up files (the last three were added after the final review): a searchable scan drawn as three image
strips is still read by OCR, with its invisible layer unused; a three-page TIFF reads page 1 and marks pages 2 and 3
as needing OCR; a 200-inch PDF page renders within the 60-megapixel limit instead of running out of memory. Also: a PDF with two native pages and one scanned page reads only page 3 by OCR, and its native
pages are identical to a run without OCR; a searchable scan (page image plus an invisible text layer saying something
else) is read by OCR and the invisible layer is never used; a page of text drawn as shapes goes to OCR; a large image
of text on a native page is read beside the native text; a blank page and a photo of a bare table give "no text
found"; a 60-megapixel image reads in 7 s; a 200-page scan reads 40 pages and marks 160 as needing OCR.

## Development to calibration

| | Development accuracy | Calibration accuracy | Calibration precision | Wrong but confirmed (calibration) |
|---|---|---|---|---|
| + rules, plain | 69.9% | 46.4% | 97.9% | 0 |
| + OCR, plain | 79.7% | 50.4% | 96.4% | **0** (first run: 1) |
| + rules, hard | 68.2% | 45.0% | 95.7% | 0 |
| + OCR, hard | 74.9% | 48.4% | 91.9% | 0 |

The drop is the same one phase 1 showed: rules were written from development wording, and calibration layouts use
other labels. OCR adds 3–4 points on calibration, against 7–10 on development.

**The wrong green in the first calibration run** (plain receipt photo, layout C):
- OCR split the line "Items total 30.24" into separate cells, so a cell holding just "total" matched the Total label
  and gave 30.24.
- The real total line reads "Balance due 31.51", wording the rules have not seen.
- The receipt also has its tax line missing (a planted problem). With tax absent, the sum check became
  subtotal = total, 30.24 = 30.24, and passed. Both readings came from the same printed number.

The final review showed the hole is wider than this one receipt. When tax and tip are absent, the sum
"subtotal + tax + tip = total" only shows that two printed strings were read alike, and OCR misreads the same glyphs
the same way. The rule is now general, not tuned to this receipt: **an equality confirms nothing when two of its inputs
cite the same block, or when it has a single non-zero part against its total and any input was read by OCR.** The
receipt's total is now yellow. With all review fixes in, development still has no wrong green and native results are unchanged. Calibration was seen for
this one rule, which is why the table shows both runs.

Hard calibration photos are the weakest group: 19.7% accuracy and 33% precision, with every wrong value flagged.
Unseen receipt wording plus handwriting leaves rules reading the wrong amounts, and the sum check marks them red.

## What OCR cannot do yet

- **Handwriting**: a third of handwritten amounts on photos are misread (caught by checks). Phase 3, vision.
- **Misread descriptions** in tables ("Federal income lax"): the amount is right, the text is not; tables read by OCR
  are therefore never green. Phase 3, vision crops or text AI.
- **Low-score pages**: no development page scored below 0.97 (median word score), so the `low_ocr` mark at 0.8 is
  untested on real low-quality pages.
- Everything rules cannot do (unlabelled names, questions of meaning, new wording) is unchanged by OCR.

## Limits

- Generated documents; few households; handwriting fonts are not real handwriting. Real receipts (CORD) come in phase 5.
- Colours are still interim: no measured percentages and no grey (phase 5).
- OCR settings and repairs were chosen on development layouts A and B only. Calibration was run once at the end.
- Time is one desktop CPU; another machine will differ. No GPU was used.

## Reproduce

```
uv run docparser generate
uv run docparser generate --difficulty hard --out data/hard
uv run python scripts/ocr_bakeoff.py report        # after: uv run --with rapidocr --with onnxruntime python scripts/ocr_bakeoff.py run rapidocr; uv run python scripts/ocr_bakeoff.py run doctr
uv run docparser evaluate --system ocr --corpus data/hard --split dev --out runs/p2-hard-ocr
uv run docparser evaluate --system ocr --corpus data/hard --split dev --only-in runs/baseline-hard/results.jsonl --out runs/p2-hard-ocr-same60
uv run docparser run data/hard/receipt/photo/A/006.jpg --type receipt
```

Rerunning gives identical numbers apart from time.
