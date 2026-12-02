# Phase 2: OCR and Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Read scans and photos: route each page to native text or OCR, clean the image, turn OCR words into the same lines, cells and tables as native PDF text, and measure "+ OCR" beside native, + rules and the baseline.

**Architecture:** The PDF parser already decides per page (`needs_ocr:<page>`). Those pages, and image files, are rendered, cleaned (deskew, page outline, lighting) and read by one local OCR engine behind a small adapter. OCR words, mapped back to the original image's coordinates, go through the layout code the PDF parser already uses, so engines, resolver and evidence work unchanged. Blocks carry `origin=ocr` and `ocr_score`; the colour rules learn that a reading of OCR text can be misread. No AI in this phase.

**Deviation from the spec (owner to approve):** spec 6.2 names Docling for layout and tables. This plan does **not** add Docling. Phase 1 already builds tables from word boxes, and OCR gives word boxes; Docling would add PyTorch, several models with licenses to check, and slow CPU runs for layouts we already handle. If Task 5's table numbers on OCR pages fall well short of native PDF ones, Docling is reconsidered then, with numbers.

**Tech Stack:** Phase 1 stack plus the chosen OCR engine (RapidOCR on ONNX Runtime or docTR, decided in Task 2). OpenCV and Pillow are already present.

**Spec:** [2026-11-30-doc-parser-design.md](../specs/2026-11-30-doc-parser-design.md), sections 3, 6.2, 6.5 (independence on OCR text), 6.9, 8, 10 (phase 2 row)

## Global Constraints

- No unit tests or automated test suites (owner's rule). Each task ends with check commands and expected output.
- Use `uv`; commit `uv.lock`. No PyMuPDF, no paid OCR services, no Tesseract system install (the clone must work with `uv sync` alone).
- "OCR and layout may use a small consumer GPU but must also run on CPU." Default is CPU; numbers are reported on CPU.
- **$0 OpenAI** in this phase. `uv run docparser budget` stays at $0.2975.
- Public repo: hooks stay on, no-reply address, no push without the owner. OCR models are downloaded to a cache outside the repo and never committed; each model's license is recorded in the results.
- **Held-out rule** (as phase 1): cleanup settings, OCR settings and rule changes come from development layouts (A, B) only. Calibration is run once, in Task 6, and not tuned on. Test stays frozen.
- OCR text is never treated as native text: rules plus any later reading of the same OCR text count as **one** reading (spec 6.5).
- Every candidate carries evidence; locations are boxes on the **original** file's page, 0..1, as truth boxes are.
- Logs never contain document text. Dates and money are never floats.

## Review Focus

1. **Money misread by OCR** ("1,234.56" as "1.234.56", "$" as "S", "O" for 0, a lost decimal point): left unread or shown red, never green. (Task 5 check)
2. **Mixed PDF**, native pages plus one scanned page: only the scanned page is OCR'd; native pages give the same blocks and results as phase 1. (Task 4 check)
3. **Searchable scan**, a page image with an invisible text layer from someone else's OCR: its text is treated as OCR origin (or the page is re-read), never as native text that "cannot be misread". (Task 4 check)
4. **Page turned 90° or 180°**: read after turning, or marked `low_ocr` with nothing green; never confident nonsense. (Task 3 check)
5. **Blank page, a photo with no document, a 60-megapixel image, a 200-page scan**: no crash, bounded time (per-document OCR time limit), and pages past the limit stay `needs_ocr`, not reported as read. (Task 4 check)

## File Structure

```
src/docparser/ocr/engine.py        OcrWord, read_image(): the one adapter around the OCR library
src/docparser/ocr/cleanup.py       prepare(): deskew, page outline, lighting, scale; returns the matrix back
src/docparser/ocr/cache.py         results keyed by image hash + engine version + settings
src/docparser/parsers/layout.py    words -> lines, cells, tables (moved out of parsers/pdf.py, origin-aware)
src/docparser/parsers/ocr.py       ocr_page(), parse_image(): OCR route for PDF pages and image files
scripts/ocr_bakeoff.py             Task 2 comparison, kept for the record
docs/results/phase-2-ocr.md
```

---

### Task 1: Phase 1 leftovers

Small fixes from the phase 1 final review (hand-off note M1, M2, M4, M5, M6), done first so the remeasure in Task 6 includes them. M3 belongs to page routing and is in Task 4.

**Files:** Modify `parsers/xlsx.py`, `intake/inspect.py`, `parsers/csv.py`, `resolve/resolver.py`, `engines/rules.py`, wherever `_holds` lives.

**Interfaces:**
- Produces: `PathStep.detail` for a field not read carries the engine's note (for example "amount column unreadable") instead of a bare "no value found".

- [ ] **Step 1: M1.** XLSX percent formats scale before rounding: 0.0525 in `0.00%` gives 5.25%.
- [ ] **Step 2: M2.** The 500,000-cell limit counts cells actually present in the sheet XML (streamed), not the declared `<dimension>`; the workbook is loaded once per mode.
- [ ] **Step 3: M4.** Engine notes reach the path detail of unread fields.
- [ ] **Step 4: M5.** A semicolon CSV whose amounts use a decimal comma ("1,500" with no other separators in the column, other amounts like "12,40") reads 1.5, not 1500.00. Decide per column from all its values; a column that is ambiguous gives a warning and no values.
- [ ] **Step 5: M6.** Remove the `period_free` parameter that is always True and the unreachable `return False` in `rules._other_account`.
- [ ] **Step 6: Check.** Made-up files: XLSX 0.0525 at `0.00%`; XLSX whose `<dimension>` says A1:A1 but holds 600,000 cells (rejected, under 5 s); semicolon CSV with "1,500" and "12,40" (1.5 and 12.4); semicolon CSV with only "1,500" (warning, no value). `uv run docparser evaluate --system rules --corpus data/hard --split dev` gives the same or better numbers than phase 1's published dev numbers; any change is explained.
- [ ] **Step 7: Commit** `fix: phase 1 leftovers`

### Task 2: OCR engine choice and adapter

The spec leaves the engine to the builder. Two candidates, both installable with `uv` alone, Apache-2.0 code, CPU capable, giving word boxes with scores: **RapidOCR** (PP-OCR models on ONNX Runtime) and **docTR** (PyTorch). Compare on our own development images, choose by numbers, and hide the choice behind one adapter.

**Files:** Create `ocr/engine.py`, `ocr/cache.py`, `scripts/ocr_bakeoff.py`. Modify `pyproject.toml` (winner only).

**Interfaces:**
- Produces:

```python
class OcrWord(Model): text: str; box: tuple[float, float, float, float]   # pixels in the image given, x0 y0 x1 y1
                      score: float                                          # 0..1, the engine's own
def read_image(image: np.ndarray) -> list[OcrWord]    # RGB uint8; words, not lines (split lines on spaces, boxes
                                                      # by character share, when the engine returns lines)
ENGINE_ID: str                                        # name + package version + model names; goes in parser_versions
def cached(key_parts: tuple[str, ...], compute: Callable[[], list[OcrWord]]) -> list[OcrWord]   # ~/.docparser/ocr/
```

- [ ] **Step 1: Bake-off script.** For 20 plain and 20 hard development scans and photos (fixed seed, both types), run each engine on the page image (scans rendered at 300 DPI), with no cleanup. For every truth field with a page box, join the OCR words overlapping that box and normalize as the field's type. Print per engine and difficulty: truth values read exactly, character error rate on those boxes, median and 95th-percentile seconds per page on CPU, install size, model names and licenses. Candidates the bake-off runs through `uv run --with ...` so `pyproject.toml` changes only for the winner.
- [ ] **Step 2: Choose.** Highest exact-value rate wins unless it is over 3× slower per page than the other at under 3 points better; record the table and the reason in `.superpowers/phase2-ledger.md` and later in the results. If both are under 50% exact on plain scans, stop and report before going on.
- [ ] **Step 3: Adapter and cache.** `read_image` wraps the winner only. The cache key is the SHA-256 of the image bytes after cleanup, `ENGINE_ID` and the settings; a rerun reads the cache and gives identical words.
- [ ] **Step 4: Check.** `uv run python scripts/ocr_bakeoff.py` prints the table; `read_image` on one plain scan returns words whose boxes, drawn on the image, sit on the printed words (look at 3 images); a second call is served from cache in under 50 ms.
- [ ] **Step 5: Commit** `feat: OCR engine chosen by measurement`

### Task 3: Image cleanup

**Files:** Create `ocr/cleanup.py`.

**Interfaces:**
- Consumes: `read_image`.
- Produces:

```python
class Prepared(Model): image: np.ndarray; matrix: np.ndarray   # 3x3, original pixels -> prepared pixels
                       turned: int                              # 0, 90, 180 or 270 applied
def prepare(image: np.ndarray, *, kind: Literal["scan", "photo"]) -> Prepared
def to_original(box: tuple[float, float, float, float], prepared: Prepared) -> tuple[float, float, float, float]
```
  `to_original` maps the four corners through the inverse matrix and returns the upright box around them, as `generator/degrade.move_box` does the other way.

- [ ] **Step 1: Steps, each switchable for the ablation.** Photo: find the page outline (largest four-sided contour) and warp it flat; skip with a note when none is found. Both: estimate skew from text lines and turn upright; even out lighting (divide by a heavily blurred copy) to remove shadows, stains and glare; scale so text height lands where the engine reads best (from Task 2's runs). Fax-style black-and-white scans skip the lighting step.
- [ ] **Step 2: Quarter turns.** If the mean OCR score is low, try 90°, 180°, 270° and keep the turn with the best mean score, only when it beats the upright score clearly; otherwise keep upright and let `low_ocr` mark the page (Task 4).
- [ ] **Step 3: Check.** On the 40 development images from Task 2: exact-value rate with all steps, and with each step switched off in turn (a small table, kept for the results). A step that does not help on development is switched off, not tuned further. On 6 images, OCR boxes mapped back by `to_original` and drawn on the **original** image sit on the printed words. Three development scans turned 90°, 180° and 270° by a script read the same values as upright, or end `low_ocr`.
- [ ] **Step 4: Commit** `feat: image cleanup for OCR`

### Task 4: Page routing and OCR blocks

**Files:** Create `parsers/layout.py`, `parsers/ocr.py`. Modify `parsers/pdf.py`, `parsers/base.py`, `pipeline.py`, `cli.py`, `resolve/resolver.py` (path step).

**Interfaces:**
- Consumes: `read_image`, `prepare`, `to_original`, `cached`.
- Produces:

```python
# parsers/layout.py, moved from parsers/pdf.py, with `origin` and per-word `score`
def build_page(number: int, words: list[dict], width: float, height: float, origin: Origin) -> tuple[list[Block], list[Table]]
# parsers/ocr.py
def ocr_page(image: np.ndarray, number: int, kind: Literal["scan", "photo"]) -> tuple[list[Block], list[Table], list[str]]
def parse_image(inspected: Inspected, *, ocr: bool = True) -> CanonicalDocument
def parse(inspected: Inspected, *, ocr: bool = True) -> CanonicalDocument           # parsers/base.py
def parse_document(path, schema, *, engines="rules", ocr: bool = True) -> RunResult    # pipeline.py
OCR_SECONDS_PER_DOCUMENT = 120                                                         # CPU; pages past it stay needs_ocr
LOW_OCR_SCORE = <median word score below which a page is low_ocr, set from development in this task>
```
  Warnings: `ocr:<page>` (read by OCR), `low_ocr:<page>`, `needs_ocr:<page>` (only when OCR is off, failed or out of time). Line and cell blocks from OCR take the lowest `ocr_score` of their words. `system` names: `no-ai-native`, `no-ai-rules`, `no-ai-ocr` (rules plus OCR). `docparser run FILE --no-ocr` keeps phase 1 behaviour.

- [ ] **Step 1: Move layout.** `_lines`, `_cells`, `_tables`, `_page` move to `layout.py` unchanged in behaviour; PDF parsing calls `build_page(..., Origin.native)`. Check that development PDFs give byte-identical canonical documents before and after the move.
- [ ] **Step 2: OCR route.** PDF pages flagged by routing are rendered at 300 DPI by PDFium (under the existing lock), prepared, read, mapped back and passed to `build_page(..., Origin.ocr)` with a word size in points derived from box height. Image files go the same way as one page with `kind="photo"` (JPEG/PNG) or `"scan"` (TIFF, first page only, with a warning when there are more). Words below a minimum score stay in blocks with their score; nothing is dropped silently.
- [ ] **Step 3: Routing gaps (M3).** A page also goes to OCR when: U+FFFD counts as garbled; text is drawn as vector paths (many curve or path objects, almost no characters); a large image (over 15% of the page) holds no native words (only that region is OCR'd, its blocks added beside the native ones); the page's only text is invisible (render mode 3) over a page-sized image, that is, a searchable scan (Review Focus 3: re-read by our OCR, the invisible layer marked hidden).
- [ ] **Step 4: Path.** The `ocr` step says used (pages, engine, median score), skipped ("text is native"), or failed (why, for example "time limit reached on pages 41–200").
- [ ] **Step 5: Check.** Development scans and photos, plain and hard: share of truth boxes overlapped by OCR blocks whose joined text normalizes to the truth, printed by format and difficulty. Made-up files: a PDF with 2 native pages and 1 scanned page (only page 3 OCR'd; pages 1–2 blocks identical to `--no-ocr`); a searchable scan (blocks have `origin=ocr`); a vector-text page; a blank white page and a photo of a table top with no document (no crash, "no text found" on the path); a 60-megapixel image and a 200-page scanned PDF (finish under 150 s on CPU, later pages `needs_ocr`).
- [ ] **Step 6: Commit** `feat: page routing and OCR blocks`

### Task 5: Rules and colours on OCR text

**Files:** Modify `engines/rules.py`, `contracts/values.py`, `contracts/result.py`, `resolve/resolver.py`, `resolve/colors.py`, `evaluation/report.py`.

**Interfaces:**
- Produces: `Reason.may_be_misread` (red: a check fails and at least one input was read from OCR text); `color_for(..., inputs_on_ocr: bool)` replaces `needs_ocr` semantics where a page was OCR'd; candidate note `ocr_fixed` when a character fix was applied.

- [ ] **Step 1: OCR-tolerant reading, OCR blocks only.** Labels match with spacing and case ignored and one character edit allowed for labels of 6 or more letters. In money-shaped tokens only: `O`→0, `l`/`I`→1, `S`→5 or `$`, a space inside digits removed; each fix noted `ocr_fixed`. A token that still does not parse is left unread, not guessed. Native blocks keep phase 1 behaviour exactly.
- [ ] **Step 2: Colours** (still interim, spec 6.9):
  - green on OCR text needs a passing sum, difference or balance check covering the value, as before; one unambiguous OCR reading alone is yellow at most;
  - a failing check with any input from OCR text is red `may_be_misread`, not `document_does_not_add_up` (one reading of the print cannot tell a misread from a wrong document);
  - an input on a `low_ocr` or `needs_ocr` page blocks green from any check it is part of;
  - handwriting is not detected in this phase; it gets no special rule, and its results are reported apart (Task 6).
- [ ] **Step 3: Check.** Development scans and photos, plain and hard: coverage, precision and the ten most common errors, printed; work until no wrong value is green on development and plain-scan precision is at least 95%; do not chase hard-photo coverage with one-off patterns. Made-up OCR cases (Review Focus 1), each a scan rendered from an edited document: total printed "1.234.56", "$" printed as "S", "O" for 0 in tax, decimal point lost in net pay. None green; a failing check shows `may_be_misread`. On native development PDFs, results identical to `--no-ocr`.
- [ ] **Step 4: Commit** `feat: rules and colours on OCR text`

### Task 6: Measure and publish

**Files:** Modify `contracts/truth.py`, `generator/corpus.py`, `evaluation/report.py`, `cli.py`. Create `docs/results/phase-2-ocr.md`. Update `docs/superpowers/specs/2026-11-30-doc-parser-design.md` section 6.2 (Docling line) to match what was built.

**Interfaces:**
- Produces: `Truth.handwritten: list[str] = []` (fields written by `pen_marks`); `docparser evaluate --system native|rules|ocr`; report groups by format, difficulty and handwritten; OCR seconds per page (median, 95th percentile, CPU).

- [ ] **Step 1: Handwritten fields in truth.** Set by the generator; regenerate `data/hard` and confirm documents are byte-identical and only the manifest gains the field.
- [ ] **Step 2: Development run** on plain and hard: `native`, `rules`, `ocr`. Then **one** calibration run of `ocr`. Publish as they are.
- [ ] **Step 3: Result document.** Layer table: native → + rules → + OCR, beside the baseline, with accuracy, wrong but confirmed, confirmed share, cost, time. Scans and photos alone; handwritten fields alone; the cleanup ablation from Task 3; the engine bake-off from Task 2 with model licenses; OCR time per page on CPU; development-to-calibration drop; what OCR cannot do yet (handwriting, low-score pages) and which phase picks it up. State that the fonts are not real handwriting.
- [ ] **Step 4: Check.** Rerunning gives identical numbers (cache cold and warm). Every green value that is wrong on development is listed with its cause. False green on calibration is reported even if above 1%.
- [ ] **Step 5: Final checks and commit** `feat: OCR measured`

```bash
uv run ruff check . && uv run docparser schemas check && uv run python scripts/check_public.py --all && uv run pre-commit run --all-files && uv run docparser budget
```

---

## Not in this phase

Any AI, including vision reading of handwriting and low-score regions (phase 3). Classifier, remaining types, unknown documents (phase 4). Percentages, grey and cross-file checks (phase 5). GPU setup beyond what the chosen engine does without extra system installs. Docling, unless Task 5's numbers call for it.
