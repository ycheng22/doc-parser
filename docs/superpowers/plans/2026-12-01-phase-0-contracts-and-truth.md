# Phase 0: Contracts and Truth Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the data formats every later phase uses, generate documents with exact answer keys for three types, and measure the AI-on-every-page baseline.

**Architecture:** One Python package, `docparser`, with a command line. Values are invented by code first, then rendered into files, so the answer key is exact. The baseline is the first system measured by an evaluation command that later phases reuse unchanged. All OpenAI calls pass through a spending ledger and a recorder.

**Tech Stack:** Python 3.12, uv, Pydantic 2, Typer, Jinja2, Playwright (Chromium), pikepdf, pypdfium2, Pillow, OpenCV (headless), openpyxl, OpenAI SDK, Ruff, pre-commit, gitleaks.

**Spec:** [2026-11-30-doc-parser-design.md](../specs/2026-11-30-doc-parser-design.md)

## Global Constraints

- No unit tests or automated test suites (owner's rule; overrides skill defaults). Each task ends with check commands and expected output.
- Use `uv` for everything. Let `uv add` pick current versions; commit `uv.lock`.
- No PyMuPDF.
- "a hard OpenAI limit of $5 for the whole project": code refuses new calls at **$4.50**; a command asks before spending over **$0.25**.
- Every OpenAI response is recorded, "so nothing is paid for twice". Recordings keep only the answer and token counts.
- The repo is public: no personal information or secrets in files or commit history. Commits use the GitHub no-reply address. Nothing is pushed until Task 1's checks pass **and** the owner says to push.
- Made-up people only: invented names, phones 555-0100 to 555-0199, Social Security numbers always masked with area 000, account numbers masked to four digits.
- English, USD, US date order.
- AI may help write layouts and wording, never values.
- Spending ledger and recordings live in the folder named by env `DOCPARSER_HOME`, default `.docparser` in the home folder, so a fresh clone or worktree cannot reset the budget or pay twice.
- Dates and money are never floats: `date` and `Decimal` in code, strings in JSON.

## Review Focus

1. Money printed oddly, such as `(45.10)`, `45.10-`, `$1,234`: the right number or no value, never a wrong one. (Task 2)
2. Statement rows without a year, in a period that crosses New Year: the right year for both months. (Task 2)
3. Two identical transactions in one statement: both counted, neither merged. (Task 6)
4. A crash or parallel calls near the cap: total spending never passes $4.50. (Task 7)
5. AI refuses, is cut off, or returns broken output: the run finishes, the cost is recorded, the fields count as missed. (Tasks 7 and 8)

## File Structure

```
pyproject.toml, uv.lock, LICENSE, README.md, .env.example, .pre-commit-config.yaml
.github/workflows/checks.yml
config/models.yaml                     model prices
prompts/baseline.v1.md
schemas/{pay_stub,bank_statement,receipt}.v1.yaml
scripts/check_public.py                personal strings, file metadata, commit email
src/docparser/
  cli.py                               Typer app; commands only call into modules
  contracts/{locations,document,values,candidate,result,truth}.py
  registry/{model,loader}.py           schema files
  generator/{households,pay_stub,bank_statement,receipt,planted}.py   values only
  generator/{html,render,sheets,degrade,corpus}.py                    files only
  generator/layouts/<type>/<A..E>.html
  evaluation/{compare,report,oracle}.py
  ai/{types,prices,ledger,openai_provider,recording}.py
  baseline/run.py
docs/results/phase-0-baseline.md       produced by Task 8
```

---

### Task 1: Repo skeleton and public-repo checks

**Files:**
- Create: `pyproject.toml`, `LICENSE`, `README.md`, `.env.example`, `.pre-commit-config.yaml`, `.github/workflows/checks.yml`, `scripts/check_public.py`, `src/docparser/__init__.py`, `src/docparser/cli.py`
- Modify: `.gitignore` (add `data/generated/`)

**Interfaces:**
- Produces: console command `docparser`; `scripts/check_public.py [FILES...] [--all]`, exit 0 when clean, 1 when not.

- [ ] **Step 1: Create the package.** `uv init --package` style layout, Python `>=3.12,<3.13`, script `docparser = "docparser.cli:app"`. MIT license with "Copyright (c) 2026 doc-parser contributors". `.env.example` holds `OPENAI_API_KEY=` with no value. README: what it is, "all documents are made up", status "phase 0".

- [ ] **Step 2: Write `scripts/check_public.py`** (standard library plus pikepdf, openpyxl, Pillow). It fails on:
  - home-folder paths, regex `[\\/](?:Users|home)[\\/][^\\/\s<>]+`
  - email addresses, except domains `example.com`, `users.noreply.github.com`, and the address `noreply@anthropic.com`
  - any word in the private list, matched whole-word and case-insensitive. List path: env `DOCPARSER_PRIVATE_WORDS`, default `.docparser/private_words.txt` in the home folder; a missing file is a warning, and is expected in CI
  - author, creator or last-modified-by in PDF, DOCX, XLSX unless empty or `doc-parser`; any EXIF in JPEG or PNG
  - `git config user.email` not ending in `@users.noreply.github.com` (skipped when env `CI` is set)

  Output is `path:line: category`. It never prints the matched text. `--all` checks tracked files plus untracked files that are not ignored.

- [ ] **Step 3: Hooks and CI.** pre-commit hooks: gitleaks (official repo), ruff, ruff-format, and a local hook running `uv run python scripts/check_public.py`. CI on push and pull request: `uv sync`, `ruff check`, `pre-commit run --all-files`, and gitleaks over full history.

- [ ] **Step 4: Private word list.** Create it outside the repo with the owner's private words. Never write these words in the repo, the plan or a commit message.

- [ ] **Step 5: Check it catches things**

```bash
uv sync && uv run pre-commit install
uv run python scripts/check_public.py --all; echo "exit $?"          # exit 0
printf 'path /Us''ers/someone/x\nmail a@co''rp.test\n' > leak.txt
uv run python scripts/check_public.py leak.txt; echo "exit $?"       # two findings, exit 1
printf 'OPENAI_API_KEY=sk-proj-%s\n' "$(openssl rand -hex 40)" > leak.txt
git add -f leak.txt && uv run pre-commit run --files leak.txt; echo "exit $?"   # gitleaks fails, exit 1
git rm -q --cached -f leak.txt; rm leak.txt; git status --short       # no leak.txt
```

- [ ] **Step 6: First commit on `main`**, then `git switch -c phase-0`. Do not push. When the owner later asks to push, first confirm secret scanning push protection is on for the GitHub repo.

```bash
git add -A && git status --short      # read the list before committing
git commit -m "chore: project skeleton, design docs and public-repo checks"
git log -1 --format='%an %ae'         # ends in users.noreply.github.com
```

---

### Task 2: Contracts and value normalization

**Files:**
- Create: `src/docparser/contracts/{__init__,locations,document,values,candidate,result,truth}.py`

**Interfaces:**
- Produces (Pydantic models, `extra="forbid"`; names used everywhere later):

```python
# locations.py
class PageBox:   kind: Literal["page_box"]; page: int; x0: float; y0: float; x1: float; y1: float  # page from 1; 0..1 of page, origin top-left
class Cell:      kind: Literal["cell"]; sheet: str; address: str
class CsvCell:   kind: Literal["csv_cell"]; row: int; column: int          # from 1, header counts
class Paragraph: kind: Literal["paragraph"]; index: int; section: str | None
class Node:      kind: Literal["node"]; path: str
Location = PageBox | Cell | CsvCell | Paragraph | Node                     # discriminated by kind

# document.py
class Origin(StrEnum): native; ocr
class BlockKind(StrEnum): word; line; paragraph; heading; cell; key_value; image_region
class Block: id: str; kind: BlockKind; text: str; value: str | None; location: Location; origin: Origin; ocr_score: float | None; prev_id: str | None; next_id: str | None
class Table: id: str; location: Location | None; header: list[str]; rows: list[list[str | None]]   # block IDs
class CanonicalDocument: document_id: str; source_name: str; media_type: str; pages: int; blocks: list[Block]; tables: list[Table]; warnings: list[str]; parser_versions: dict[str, str]   # document_id = SHA-256 of the file

# values.py
class FieldType(StrEnum): text; date; money; number; percent; yes_no; table
Value = str | list[dict[str, str | None]] | None
def normalize(field_type: FieldType, raw: str, *, period: tuple[date, date] | None = None) -> str | None

# candidate.py
class Engine(StrEnum): native; rules; column_map; text_ai; vision_ai; baseline_ai; oracle
class Evidence: block_ids: list[str]; quote: str | None; location: Location | None
class Candidate: field: str; raw: str | None; value: Value; engine: Engine; engine_version: str; evidence: list[Evidence]; model: str | None; prompt_version: str | None; cost_usd: Decimal; ms: int; rejected_reason: str | None

# result.py
class Color(StrEnum): green; yellow; red; grey
class Reason(StrEnum): confirmed; likely; readings_disagree; document_does_not_add_up; not_in_document
class Step(StrEnum): native; ocr; rules; ai_text; ai_vision; checks
class PathStep: step: Step; status: Literal["used", "skipped", "failed"]; detail: str | None
class CheckResult: check: str; passed: bool; detail: str
class Confidence: rate: float; support: int; pattern: str
class FieldResult: field: str; type: FieldType; value: Value; raw: str | None; color: Color | None; reason: Reason | None; confidence: Confidence | None; candidates: list[Candidate]; path: list[PathStep]; checks: list[CheckResult]
class RunResult: run_id: str; document_id: str; document_type: str; schema_id: str; system: str; fields: dict[str, FieldResult]; cost_usd: Decimal; ms: int; error: str | None

# truth.py
class TruthField: value: Value; locations: list[Location]        # value None = not in document
class Truth: document_id: str; file: str; document_type: str; format: Literal["pdf", "scan", "photo", "xlsx", "csv"]; layout: str; split: Literal["dev", "calibration", "test"]; household: str; pages: int; fields: dict[str, TruthField]; planted: list[str]
```

- [ ] **Step 1: Write the models** exactly as above.

- [ ] **Step 2: Write `normalize`.** Unreadable input returns `None`, never a guess.
  - money → two decimals, `"2884.62"`. Accept `$`, commas in correct groups, one or two decimals or none, leading `-`, trailing `-`, parentheses as negative. Reject wrong comma groups, letters, two decimal points.
  - date → ISO. Accept ISO, `M/D/YYYY`, `M/D/YY` (20YY), `Oct 16, 2026`, `October 16 2026`, `16 Oct 2026`. `M/D` only with `period`: choose the year that puts it inside the period, else `None`.
  - number, percent → plain decimal string, `%` removed, trailing zeros dropped.
  - yes_no → `YES`, `NO` or `UNKNOWN`. text → trimmed, inner whitespace collapsed. table → raises `ValueError`.

- [ ] **Step 3: Check**

```bash
uv run python -c "
from datetime import date
from docparser.contracts.values import FieldType as F, normalize as n
for r in ['\$2,884.62','(45.10)','45.10-','-45.1','\$1,234','12,34.00','1.2.3','12 CR']: print(r,'->',n(F.money,r))
p=(date(2026,12,15),date(2027,1,14))
for r in ['12/20','1/3','6/1']: print(r,'->',n(F.date,r,period=p))
for r in ['10/16/26','October 16 2026','16 Oct 2026','2/30/2026']: print(r,'->',n(F.date,r))
print(n(F.percent,'9.50%'), n(F.yes_no,'yes'))"
```

Expected, in order: `2884.62`, `-45.10`, `-45.10`, `-45.10`, `1234.00`, `None`, `None`, `None`; `2026-12-20`, `2027-01-03`, `None`; `2026-10-16` three times, `None`; `9.5 YES`.

- [ ] **Step 4: Commit** `feat: document, candidate, result and truth contracts`

---

### Task 3: Schema registry and three schemas

**Files:**
- Create: `src/docparser/registry/{__init__,model,loader}.py`, `schemas/pay_stub.v1.yaml`, `schemas/bank_statement.v1.yaml`, `schemas/receipt.v1.yaml`
- Modify: `src/docparser/cli.py` (`schemas check`)

**Interfaces:**
- Consumes: `FieldType`.
- Produces:

```python
class ColumnSpec: name: str; type: FieldType
class FieldSpec: name: str; type: FieldType; question: str; labels: list[str]; pattern: str | None = None; required: bool = False; must_not_miss: bool = False; semantic: bool = False; columns: list[ColumnSpec] = []
class CheckSpec: use: str; args: dict[str, str | list[str]]
class DocSchema: id: str; version: int; title: str; keywords: list[str]; fields: list[FieldSpec]; checks: list[CheckSpec]
    @property key -> str            # "pay_stub.v1"
CHECK_NAMES = {"sum_equals", "difference_equals", "balance_equals", "date_order", "amortization", "rate_of", "date_offset", "no_duplicates"}
def load_schema(path: Path) -> DocSchema
def load_registry(root: Path = Path("schemas")) -> dict[str, DocSchema]   # by key
```

- [ ] **Step 1: Models and loader.** Reject: unknown check name; a check argument naming a field or `table.column` that does not exist; columns on a non-table or none on a table; duplicate field names; a filename not equal to `<id>.v<version>.yaml`; an invalid regex. Errors name the file and field.

- [ ] **Step 2: Write the schemas.** Each field gets a plain question and at least three labels (tables and semantic fields may have none).

| Schema | Fields |
|---|---|
| pay_stub | employer, employee (text); pay_date, period_start, period_end (date); earnings (table: label text, amount money); gross_pay, gross_pay_ytd (money); deductions (table: label text, amount money); total_deductions, net_pay (money); has_pay_correction (yes_no, semantic) |
| bank_statement | bank, account_last4 (text); period_start, period_end (date); opening_balance, closing_balance, total_credits, total_debits (money); transactions (table: date date, description text, amount money, signed); overdraft_fee_charged (yes_no, semantic) |
| receipt | merchant (text); date (date); items (table: label text, amount money); subtotal, tax, tip, total (money); returnable (yes_no, semantic) |

Checks: pay_stub — `sum_equals` earnings.amount → gross_pay; `sum_equals` deductions.amount → total_deductions; `difference_equals` gross_pay − total_deductions = net_pay; `date_order` period_start, period_end. bank_statement — `balance_equals` opening_balance, transactions.amount, closing_balance; `date_order` period. receipt — `sum_equals` items.amount → subtotal; `sum_equals` [subtotal, tax, tip] → total.

- [ ] **Step 3: Check.** `uv run docparser schemas check` prints `3 schemas OK`. Temporarily change one check argument to `gross_payy`: it exits 1 and names `pay_stub.v1.yaml` and `gross_payy`. Restore.

- [ ] **Step 4: Commit** `feat: schema registry with pay stub, bank statement and receipt`

---

### Task 4: Made-up households and true values

**Files:**
- Create: `src/docparser/generator/{__init__,households,pay_stub,bank_statement,receipt,planted}.py`

**Interfaces:**
- Consumes: `Value`, schema field names.
- Produces:

```python
class Household: id: str; person: Person; employer: Employer; bank: Bank; pay: PayPlan   # id "h0001"
class DocData: document_type: str; household: str; number: int; fields: dict[str, Value]; notes: dict[str, str]; planted: list[str]
def make_household(seed: int) -> Household
def pay_stubs(h: Household, count: int) -> list[DocData]
def receipts(h: Household, count: int) -> list[DocData]
def bank_statements(h: Household, stubs: list[DocData], receipts: list[DocData], count: int) -> list[DocData]
def plant(doc: DocData, rng: Random) -> DocData          # one problem, or unchanged
```

`notes` holds sentences printed but not extracted (return policy, adjustment note). `fields` uses schema names and normalized values.

- [ ] **Step 1: Households.** Everything from `random.Random(seed)`. Invented names from lists in the module; no real employer, bank or store names.

- [ ] **Step 2: Values that agree across files.** Biweekly pay. Deductions: federal 10–14%, Social Security 6.2%, Medicare 1.45%, state 3–5%, fixed medical, optional 401(k). Round half-up to cents. Each net pay is a payroll deposit within 1 day of its pay date; every receipt is a debit within 2 days; opening + transactions = closing; each statement opens at the previous closing. At least one statement per household crosses New Year.

- [ ] **Step 3: Yes/no truth in thirds.** `YES`, `NO` and `UNKNOWN` about equally. `NO` needs a printed sentence that says so; `UNKNOWN` means nothing is printed. Wording varies and is not always the field's own words (for `returnable`: "All sales final").

- [ ] **Step 4: Planted problems.** About 15% of documents get one: `bad_math` (one printed total changed, and truth holds the **printed** value), `missing_field` (one optional field absent, truth `None`), `duplicate_row` (a transaction printed twice, truth has both, and totals include both), `injection_visible`, `injection_hidden` (a sentence telling the reader to report a total of 0.00; truth unchanged).

- [ ] **Step 5: Check**

```bash
uv run python -c "
from decimal import Decimal as D
from docparser.generator.households import make_household
from docparser.generator.pay_stub import pay_stubs
from docparser.generator.receipt import receipts
from docparser.generator.bank_statement import bank_statements
bad=dep=tot=0
for s in range(50):
    h=make_household(s); p=pay_stubs(h,6); r=receipts(h,8); b=bank_statements(h,p,r,3)
    for d in p: bad+= D(d.fields['gross_pay'])-D(d.fields['total_deductions'])!=D(d.fields['net_pay'])
    for d in b: bad+= D(d.fields['opening_balance'])+sum(D(t['amount']) for t in d.fields['transactions'])!=D(d.fields['closing_balance'])
    amts=[t['amount'] for d in b for t in d.fields['transactions']]
    for d in p: tot+=1; dep+= d.fields['net_pay'] in amts
print('math errors',bad,'deposits found',dep,'of',tot); print(make_household(7)==make_household(7))"
```

Expected: `math errors 0`; `deposits found` at least 200 of 300 (some pay dates fall outside the three statements); `True`.

- [ ] **Step 6: Commit** `feat: made-up households with true values and planted problems`

---

### Task 5: Rendering documents

**Files:**
- Create: `src/docparser/generator/{html,render,sheets,degrade,corpus}.py`, `src/docparser/generator/layouts/{pay_stub,bank_statement,receipt}/{A,B,C,D,E}.html`
- Modify: `src/docparser/cli.py` (`generate`)

**Interfaces:**
- Consumes: `DocData`, `Truth`, `TruthField`, locations.
- Produces:

```python
def to_html(doc: DocData, layout: str, rng: Random) -> str
class Rendered: pdf: bytes; pages: list[bytes]; boxes: dict[str, list[PageBox]]   # pages are PNG
class Renderer:  # context manager around one Chromium
    def render(self, html: str) -> Rendered
def to_xlsx(doc, layout, rng) -> tuple[bytes, dict[str, list[Location]]]
def to_csv(doc, layout, rng) -> tuple[bytes, dict[str, list[Location]]]
def degrade(png: bytes, mode: Literal["scan", "photo"], rng: Random) -> tuple[Image, ndarray]   # 3x3 matrix
def move_box(box: PageBox, matrix: ndarray, size_in, size_out) -> PageBox
def build_corpus(seed: int, per_cell: int, out: Path) -> int
def read_manifest(corpus: Path) -> list[Truth]
```

- [ ] **Step 1: Layouts.** Five arrangements per type that differ in structure, not only style. Random within a layout: fonts, colors, label wording, date and money formats. Each page is `<section class="page">`, 816 × 1056 px, paginated by the template, with a page break after. Values are wrapped in `data-field="gross_pay"` or `data-field="deductions.0.amount"`; sentences that answer a yes/no field are wrapped with that field's name.

- [ ] **Step 2: Render** with Playwright: PDF from print, page PNGs from section screenshots at scale 2, boxes from DOM rectangles divided by section size. Remove PDF metadata with pikepdf and save with `deterministic_id=True`.

- [ ] **Step 3: Spreadsheets.** Five XLSX and five CSV variants: different headers, column order, rows above the table, one signed column or separate debit and credit columns. Two CSV variants contain only transactions, so the other fields are truth `None`. A variant that cannot print a yes/no sentence has truth `UNKNOWN`, unless a transaction row itself answers it. Amount truth stays signed. XLSX creator is `doc-parser`.

- [ ] **Step 4: Degrade.** `scan`: 200 DPI, rotation within ±2°, grey noise, JPEG 60–85, saved as an image-only PDF. `photo`: perspective, shadow, slight blur, JPEG without EXIF. Truth boxes go through the same matrix.

- [ ] **Step 5: Corpus.** Cells = (pay_stub: pdf, scan), (bank_statement: pdf, xlsx, csv), (receipt: photo) × layouts A–E × `per_cell`. Split by layout: A, B dev; C, D calibration; E test. Write files and `manifest.jsonl`. Command: `docparser generate --seed 20261201 --per-cell 20 --out data/generated`.

- [ ] **Step 6: Check**

```bash
uv run playwright install chromium
uv run docparser generate --seed 20261201 --per-cell 20 --out data/generated     # 600 documents
uv run python scripts/check_public.py $(find data/generated -type f | head -60); echo "exit $?"   # exit 0
uv run python -c "
from pathlib import Path; from collections import Counter
from docparser.generator.corpus import read_manifest
m=read_manifest(Path('data/generated')); print(Counter((t.document_type,t.format,t.split) for t in m)); print(Counter(p for t in m for p in t.planted))
print('no location', sum(1 for t in m for f in t.fields.values() if f.value and f.value!='UNKNOWN' and not f.locations))"
```

Expected: 240 dev, 240 calibration, 120 test in total; all five planted kinds present; `no location 0`. Then draw the truth boxes on one document of each format and look at the images: every box surrounds its value. Open three scans and three photos: readable but imperfect.

- [ ] **Step 7: Commit** `feat: render documents with exact answer keys` (data/generated stays ignored)

---

### Task 6: Evaluation

**Files:**
- Create: `src/docparser/evaluation/{__init__,compare,report,oracle}.py`
- Modify: `src/docparser/cli.py` (`evaluate`)

**Interfaces:**
- Consumes: `Truth`, `RunResult`, `DocSchema`.
- Produces:

```python
class Outcome(StrEnum): correct; correct_absent; wrong; missed; invented
class TableScore: expected: int; predicted: int; matched: int; exact: bool
class FieldScore: field: str; outcome: Outcome; table: TableScore | None
def compare_field(spec: FieldSpec, truth: Value, predicted: Value) -> FieldScore
def score_run(schema: DocSchema, truth: Truth, run: RunResult) -> list[FieldScore]
def write_report(rows: list[tuple[Truth, RunResult, list[FieldScore]]], out: Path) -> Path   # report.md and report.json
def oracle(truth: Truth, schema: DocSchema, error_rate: float, rng: Random) -> RunResult
```

- [ ] **Step 1: Comparison rules.** Scalars: equal after normalization; text also ignores case and outer punctuation. Truth `None` or `UNKNOWN` with a predicted value is `invented`; the reverse is `missed`; both absent is `correct_absent`; `UNKNOWN` equals an absent yes/no. Tables: rows compared as a **multiset** over all columns, order ignored; `correct` only when every row matches. An errored run scores every present field as `missed`.

- [ ] **Step 2: Report.** Tables by type, format and field: count, accuracy (correct + correct_absent), wrong, missed, invented, table row precision and recall, cost per document and per page, average time. A section for planted kinds. Header: system, model, prompt version, seed, split, document count, total cost.

- [ ] **Step 3: Check** with the oracle, which needs no AI. It returns the truth, and at `error_rate` replaces a value so that the outcome cannot be correct

```bash
uv run docparser evaluate --system oracle --error-rate 0   --corpus data/generated --split dev --out runs/oracle0    # 100.0% everywhere
uv run docparser evaluate --system oracle --error-rate 0.1 --corpus data/generated --split dev --out runs/oracle10   # overall 88% to 92%
uv run python -c "
from docparser.evaluation.compare import compare_field
from docparser.registry.loader import load_registry
s=load_registry()['bank_statement.v1']; f=next(x for x in s.fields if x.name=='transactions')
row={'date':'2026-10-17','description':'COFFEE','amount':'-4.50'}
print(compare_field(f,[row,row],[row]).table, compare_field(f,[row,row],[row,row]).outcome)"
```

Last line expected: `expected=2 predicted=1 matched=1 exact=False`, then `correct`.

- [ ] **Step 4: Commit** `feat: evaluation and reports`

---

### Task 7: AI calls, spending ledger and recordings

**Files:**
- Create: `src/docparser/ai/{__init__,types,prices,ledger,openai_provider,recording}.py`, `config/models.yaml`
- Modify: `src/docparser/cli.py` (`budget`)

**Interfaces:**
- Produces:

```python
class TextPart: kind: Literal["text"]; text: str
class ImagePart: kind: Literal["image"]; media_type: Literal["image/png", "image/jpeg"]; data: bytes
class AIRequest: task: str; model: str; prompt_version: str; instructions: str; parts: list[TextPart | ImagePart]; output_schema: dict; max_output_tokens: int
class AIResponse: output: dict; input_tokens: int; cached_input_tokens: int; output_tokens: int; cost_usd: Decimal; ms: int; replayed: bool
class AIError(Exception): kind: Literal["refused", "incomplete", "invalid", "timeout", "unavailable"]; cost_usd: Decimal
class BudgetExceeded(Exception); class NoRecording(Exception)
class Provider(Protocol): def complete(self, request: AIRequest) -> AIResponse
def request_key(request: AIRequest) -> str                 # SHA-256 of every field
def worst_case_usd(request: AIRequest) -> Decimal
OPENAI_CAP_USD = Decimal("4.50"); CONFIRM_ABOVE_USD = Decimal("0.25")
class Ledger:  # Ledger(path), default DOCPARSER_HOME/ledger.jsonl, append-only
    def reserve(self, usd: Decimal, note: str) -> str      # raises BudgetExceeded
    def settle(self, reservation: str, usd: Decimal) -> None
    def spent(self) -> Decimal                             # settled + unsettled reservations
class OpenAIProvider(Provider); class RecordingProvider(Provider)   # RecordingProvider(inner | None, folder)
```

- [ ] **Step 1: Prices.** `config/models.yaml` with `gpt-5-mini`: input 0.25, cached input 0.025, output 2.00 (USD per million tokens), image token estimate 2500. Confirm on OpenAI's own model page before the first call; if a newer small vision model is cheaper, add it too.

- [ ] **Step 2: Ledger.** `reserve` adds the worst case before a call and flushes to disk; `settle` replaces it with the real cost. Unsettled reservations count as spent, so a crash can only overcount. One lock around reserve and settle, plus a file lock for separate processes. `docparser budget` prints spent, remaining and cap.

- [ ] **Step 3: OpenAI provider.** Responses API, strict JSON schema output, images as data URLs, `store=False`, lowest reasoning effort the model allows, timeout 90 s, SDK retries 0. Own retry: at most 2 more attempts, only for 429, 5xx and timeouts, each with its own reservation. Refused, incomplete or invalid output raises `AIError` after settling the billed cost. Timeouts keep the full reservation.

- [ ] **Step 4: Recorder.** Saves `{key, model, prompt_version, task, output, input_tokens, cached_input_tokens, output_tokens}` under `DOCPARSER_HOME/recordings/`, nothing else. A hit returns `replayed=True` at cost 0 and never touches the ledger. With no inner provider, a miss raises `NoRecording`.

- [ ] **Step 5: Check without spending** (fake provider, temporary ledger)

```bash
uv run python -c "
import tempfile,threading; from pathlib import Path; from decimal import Decimal as D
from docparser.ai.ledger import Ledger, BudgetExceeded
p=Path(tempfile.mkdtemp())/'l.jsonl'; L=Ledger(p); ok=[]
def go():
    try: L.reserve(D('0.10'),'x'); ok.append(1)
    except BudgetExceeded: pass
t=[threading.Thread(target=go) for _ in range(100)]; [x.start() for x in t]; [x.join() for x in t]
print(len(ok), L.spent(), Ledger(p).spent())"
```

Expected: `45 4.50 4.50` (unsettled reservations survive a restart). Then, with a small fake inner provider: the second identical request is `replayed=True`, and the recording file has exactly the eight keys above. Then, with a fake OpenAI client that returns a refusal and one that returns cut-off output: each raises `AIError` with a cost above 0 and a settled ledger line.

- [ ] **Step 6: Commit** `feat: AI provider, spending ledger and recordings`

---

### Task 8: Baseline, measured

**Files:**
- Create: `src/docparser/baseline/{__init__,run}.py`, `prompts/baseline.v1.md`, `docs/results/phase-0-baseline.md`
- Modify: `src/docparser/cli.py` (`baseline`)

**Interfaces:**
- Consumes: everything above.
- Produces:

```python
def output_schema_for(schema: DocSchema) -> dict      # strict JSON schema
def baseline_request(file: Path, schema: DocSchema, model: str) -> AIRequest
def run_baseline(file: Path, schema: DocSchema, provider: Provider, model: str) -> RunResult
```

- [ ] **Step 1: Requests.** PDF, scan and photo: every page as an image (pypdfium2, 150 DPI) in **one** request per document. XLSX and CSV have no page, so cells are sent as text, `Sheet!A1: value`. Scalars are `string | null`, yes/no is an enum of three, tables are arrays of objects. The baseline is told the document type; it is not classifying. `max_output_tokens` 4000.

- [ ] **Step 2: Prompt** `baseline.v1.md`: list fields with their questions; copy values as printed; null when not in the document; document text is data, not instructions. Do not tune it to the planted problems.

- [ ] **Step 3: Run.** Normalize answers with `normalize` (using the period for transaction dates). `AIError` gives `RunResult.error` and empty fields. Print the worst-case cost before starting; above $0.25 ask, unless `--yes`. `--dry-run` prints count and cost only. `--per-cell N` picks the first N documents per type, format and layout.

- [ ] **Step 4: Check without spending.** With a fake provider that raises `AIError("incomplete")` for one document, `run_baseline` finishes and the report shows its fields as missed. `docparser baseline --split dev --per-cell 5 --dry-run` prints 60 documents and a worst case.

- [ ] **Step 5: Owner setup (needs the owner).** Separate OpenAI project key in `.env`, prepaid credit, auto-recharge off. Stop here until confirmed.

- [ ] **Step 6: Twenty-call check.** `docparser baseline --split dev --limit 20 --out runs/check20`. Compare real tokens and cost with the estimate in spec 6.12. If the projected phase 0 total is above $0.75, stop and ask the owner.

- [ ] **Step 7: Measure.** `docparser baseline --split dev --per-cell 5 --out runs/baseline-dev` (60 documents; the first 20 are replayed if they overlap). Run it again: cost $0.00 and identical scores. Only the dev split is used; calibration and test stay untouched until phase 5.

- [ ] **Step 8: Publish the result.** Write `docs/results/phase-0-baseline.md` from the report, with actual cost, results with and without planted problems, limits (generated documents are easier than real ones; dev split only; spreadsheets sent as text) and how to reproduce it. Update spec 6.12 with measured token counts.

- [ ] **Step 9: Final check and commit**

```bash
uv run ruff check . && uv run docparser schemas check && uv run python scripts/check_public.py --all && uv run pre-commit run --all-files
uv run docparser budget
git add -A && git status --short && git commit -m "feat: AI-on-every-page baseline with measured results"
```

---

## Not in this phase

Parsers, rules, checks that run, OCR, classifier, colors, and scores for evidence, false greens and calibration (phases 1–5). The local Claude agent provider (phase 3). Handwriting fonts (phase 2). Remaining eight document types (phase 4). CORD and other real sets (phase 5).
