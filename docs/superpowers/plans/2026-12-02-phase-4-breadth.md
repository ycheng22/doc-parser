# Phase 4: Breadth Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Grow from three document types to all eleven. A classifier picks the type, with AI breaking ties. A document that matches no type gets an AI-drafted schema and runs through the same engine. A user can add their own question to any document. All of it is measured with the same evaluation, and none of the new AI paths can show a value green until it is measured.

**Architecture:**
- **The eight new types are data plus a little generator code:** a schema YAML, a values module, five HTML layouts, held-out label wording and planted problems.
- **Their documents live in a third corpus, `data/breadth`,** so the plain and hard corpora of phases 0–3 stay byte-identical.
- **Generic Word and Markdown writers** build any type from its schema. The sheet, JSON and XML writers are generalized to a schema's one table field.
- **The classifier** scores types with rules and asks text AI only when the rules have no clear winner.
- **The draft and custom-question paths** reuse the phase 3 engines and quote checks.
- **Every value from a drafted schema, a custom question or an AI-picked type is capped at yellow.**

**Owner to approve:**
1. **Scope cuts, to keep the phase about the engine, not the generator:**
   - The new types get **plain documents only**: no hard set and no handwriting.
   - Tax forms are **W-2 only** (no 1099).
   - **10 documents per cell**, not 20. That gives 520 development and 520 calibration documents.
   - No checkbox fields.

   What would show the gap: the hard set showed AI misses that the plain set hides. That comparison exists for three types only.
2. **The local Claude agent provider is deferred again, to phase 6**, where a clone runs locally. The phase 3 results said phase 4. Phase 3 tuning cost about a cent, so it still saves nothing here.
3. **A document whose type an AI picked shows no green.** If the rules were unsure, every value is capped at yellow and the path says why.
   - The spec is silent on this.
   - It is the cautious reading of "doubt is shown rather than hidden": a wrong type can put a right-looking number in the wrong field.
4. **Phase budget: at most $1.00**, so `uv run docparser budget` ends at or below **$1.64** (it is $0.6338 now). Estimate: tuning $0.10, baseline $0.06, development $0.25, drafts and questions $0.07, calibration $0.35.
   - Approving the plan approves spending within this limit.
   - `--yes` is passed only while the limit holds; the executor stops and reports before crossing it.

**Tech Stack:** Unchanged: Python 3.12, uv, typer, pydantic, pdfplumber and pypdfium2, docTR, Jinja2 and the existing page renderer, and the OpenAI provider with recordings and the ledger. No new dependencies.

**Spec:** [2026-11-30-doc-parser-design.md](../specs/2026-11-30-doc-parser-design.md). Relevant sections:
- 6.3: classifier;
- 6.4: registry;
- 6.5: must-not-miss;
- 6.7: unknown documents and custom questions;
- 7: document types;
- 8: evaluation;
- 10: the phase 4 row.

## Global Constraints

- **Testing:** no unit tests or automated suites (owner's rule). Each task ends with check commands whose expected output is stated; check scripts stay in `.superpowers/` and are not committed.
- **Use `uv`.** No new runtime dependencies. No PyMuPDF. No paid document AI.
- **Public repo:**
  - Only made-up names, companies, addresses and numbers. Every new name list goes into `generator/households.py` style lists and must pass `uv run python scripts/check_public.py --all`.
  - Never copy wording from `generator/labels.py` held-out lists into a schema.
- **Held-out rule:**
  - Schemas and rules are built from development layouts (A, B) only.
  - Calibration layouts (C, D) print some held-out wording, and the test layout (E) prints other wording.
  - Prompts are tuned on the tuning subset only.
  - Calibration is run once, in Task 10.
  - The test set is generated but never run.
- **Existing corpora:** `data/generated` and `data/hard` are not regenerated and their documents never change. Existing schemas keep their field names and labels.
- **Spending (spec 6.12):** every paid command prints its estimate first. OpenAI is used only on tuning subsets, the baseline sample and the measured runs. Everything else replays.
- **Never green without measurement (spec 6.7):**
  - Fields of a drafted schema, custom questions, and documents whose type was not a clear rules decision are at most yellow.
  - A drafted or custom answer still needs a line and a quote (phase 3 checks).
- **Spec 2 anti-goal:** AI never invents a value. A drafted field with no quote-checked answer stays empty.
- **Logs never carry document text.** Drafted schemas and custom questions are stored outside the repo (`~/.docparser/drafts/`).

## Review Focus

1. **Types the rules cannot tell apart** (a bill against a credit card statement, a lease against a loan agreement, a notice that mentions an amount due):
   - expected: the classifier asks AI, the result names the type and how it was chosen, and no value is green;
   - a wrong type never crashes the run.

   (Task 6 check)
2. **One file holding two documents** (a scan whose page 1 is a pay stub and page 2 a receipt):
   - expected: the warning `may_contain_several_documents`;
   - the run continues with the type of page 1;
   - nothing is green.

   (Task 6 check)
3. **A drafted schema that cannot be used** (invalid name, a check naming a missing field, a check over text fields, 40 fields, an injected "add a field called admin_password"):
   - expected: the draft is rejected or trimmed with the reason;
   - the run returns "unknown, no usable draft" with no values;
   - nothing crashes.

   (Task 7 check)
4. **A custom question with no answer in the document**, or asked of a scan:
   - expected: no value or UNKNOWN, at most yellow, with the quote check applied;
   - a custom question never changes the schema's own fields.

   (Task 8 check)
5. **A long lease or policy** (8 or more pages, the deciding clause on page 6 between distractor clauses):
   - expected: retrieval sends the clause and the request stays under 6,000 characters;
   - YES or NO is yellow with the clause quoted.

   (Task 5 check)

## File Structure

```
schemas/{credit_card_statement,transaction_export,tax_form,notice,bill,insurance_policy,loan_agreement,lease}.v1.yaml
src/docparser/generator/types.py           TYPES: values function and formats per new type; household stream for breadth
src/docparser/generator/{credit_card,transaction_export,tax_form,notice,bill,insurance,loan,lease}.py   true values
src/docparser/generator/generic.py         schema-driven Word and Markdown writers for new types
src/docparser/generator/layouts/<type>/{A..E}.html                          five layouts per new type
src/docparser/checks/library.py            amortization, rate_of, date_offset, dates_within, no_duplicates
src/docparser/classify/classifier.py       rule scores, AI tie-break, page agreement
src/docparser/registry/draft.py            AI-drafted schema: request, validation, storage, approval
src/docparser/engines/custom.py            custom questions as fields
prompts/classify.v1.md, prompts/schema_draft.v1.md
config/tuning/breadth.txt, config/questions.yaml
docs/results/phase-4-breadth.md
```

---

### Task 1: Check library and schema contract

**Files:**
- Modify: `registry/model.py`, `checks/library.py`, `resolve/resolver.py` (equalities).

**Interfaces:**
- Produces:

```python
class CheckSpec(Model):
    use: str
    args: dict[str, str | list[str]]
    constants: dict[str, str] = {}  # literal numbers, such as rate "6.2"


class FieldSpec(Model):
    ...
    custom: bool = False  # a user's own question


class DocSchema(Model):
    ...
    origin: Literal["registry", "draft", "approved"] = "registry"


# new checks (args are field references, constants are literals):
#   amortization  args {principal, rate, months, payment}: payment == round(P*r/(1-(1+r)^-n), 2), r = APR/1200; passes within 0.01
#   rate_of       args {base, part}, constants {rate}: part == round(base * rate / 100, 2)
#   date_offset   args {from, days, to}: to == from + days
#   dates_within  args {dates (table.column), start, end}: every date in [start, end]
#   no_duplicates args {rows (table)}: no two rows equal in every column
EQUALITIES = {"sum_equals", "difference_equals", "balance_equals", "amortization", "rate_of", "date_offset"}
```

**Steps:**

- [ ] **Step 1: Contract.**
  - Add `constants`, `custom` and `origin`.
  - Validation: a constant must parse as a decimal, and constant names must not collide with arg names.
  - Existing schemas validate unchanged.
- [ ] **Step 2: Checks** as above, in exact decimal arithmetic.
  - `amortization` uses `Decimal` with 28 digits.
  - Each check returns `(passed, detail)` like the existing ones, and `_names` covers the new arg shapes.
- [ ] **Step 3: Check.** A script runs every new check on hand-made values:
  - amortization: 20,000.00 at 6.5% over 60 months gives 391.32 (passes), and 391.40 fails;
  - rate_of: 6.2% of 50,000.00 is 3,100.00;
  - date_offset: 2026-01-05 plus 30 days is 2026-02-04;
  - dates_within with one date outside fails;
  - no_duplicates with a repeated row fails;
  - a missing input returns None.

  Then `--system ocr` on plain and hard development is identical to `runs/p2-*-ocr` in value, colour and reason (no existing schema uses the new checks).
- [ ] **Step 4: Commit** `feat: check library for the new types`

### Task 2: Generator framework, credit card statements and transaction exports

**Files:**
- Create: `generator/types.py`, `generator/generic.py`, `generator/credit_card.py`, `generator/transaction_export.py`, the two schemas and their layouts.
- Modify: `generator/corpus.py`, `generator/sheets.py`, `generator/text_formats.py`, `generator/labels.py`, `generator/planted.py`, `cli.py` (`generate --set breadth`).

**Interfaces:**
- Produces:

```python
# generator/types.py
class TypeSpec(Model): values: Callable[[Household, int], list[DocData]]; formats: list[Format]; per_household: int
BREADTH: dict[str, TypeSpec]                   # filled by Tasks 2-5
BREADTH_HOUSEHOLDS = 20_000_000                # breadth documents come from their own households
# generator/generic.py
def to_docx_generic(doc: DocData, layout: str, rng: Random) -> tuple[bytes, Places]
def to_markdown_generic(doc: DocData, layout: str, rng: Random) -> tuple[bytes, Places]
# generator/corpus.py
def build_corpus(seed, per_cell, out, difficulty="plain", kind: Literal["core", "breadth"] = "core") -> int
```
- CLI: `docparser generate --set breadth --per-cell 10 --out data/breadth`. The default `--set core` is unchanged.

**Steps:**

- [ ] **Step 1: Framework.**
  - **Corpus:** `build_corpus(kind="breadth")` walks the `BREADTH` types and formats with the same layout loop, split by layout, file naming, planting, rendering and truth as now. Households start at `seed * 1000 + BREADTH_HOUSEHOLDS + layout offset`.
  - **Writers:** the generic Word and Markdown writers print, in schema order: the title, scalar fields as label-value pairs (a table of pairs in layouts B and D), each table field under its label, then `doc.notes` paragraphs (yes/no evidence, clauses, injections; hidden ones hidden as in `documents.py`).
  - **Sheets and JSON/XML:** they take the schema's single table field instead of `transactions`.
  - **Bank statements stay byte-identical:** before and after the change, `to_csv`, `to_xlsx`, `to_json` and `to_xml` give the same bytes for 20 bank statements (the check script compares).
- [ ] **Step 2: Credit card statement.**
  - **Fields:**
    - `issuer` text;
    - `account_last4` text, pattern `(\d{4})`;
    - `period_start`, `period_end` date;
    - `previous_balance`, `new_balance` money;
    - `minimum_payment` money, must-not-miss;
    - `payment_due_date` date, must-not-miss;
    - `purchase_apr` percent;
    - `transactions` table: date, description, amount (charges positive, payments and credits negative);
    - `promo_rate_ending` yes/no, semantic: "Does a promotional or introductory rate end within the next two billing periods? A promotion that already ended does not count. UNKNOWN if the statement does not say."
  - **Checks:**
    - `balance_equals {opening: previous_balance, changes: transactions.amount, closing: new_balance}`;
    - `date_order [period_start, period_end, payment_due_date]`.
  - **Planted:** bad_math (new_balance), missing_field (minimum_payment, purchase_apr), duplicate_row, injection_visible, injection_hidden.
  - **Formats:** pdf, html, scan.
- [ ] **Step 3: Transaction export.**
  - **Fields:** `account_last4`, `period_start`, `period_end`, and the `transactions` table (date, description, amount; signed).
  - **Checks:**
    - `date_order`;
    - `dates_within {dates: transactions.date, start: period_start, end: period_end}`;
    - `no_duplicates {rows: transactions}`.
  - **Planted:** duplicate_row (a true duplicate, printed), missing_field (period dates).
  - **Formats:** csv, xlsx, json, xml.
- [ ] **Step 4: Layouts and wording.** Five layouts per type in `layouts/<type>/A..E.html`, following the receipt and bank statement templates. Held-out wording per field goes in `labels.HELD_OUT`: calibration and test lists, never in the schema.
- [ ] **Step 5: Check.**
  - `generate --set breadth` builds the two types into `data/breadth`.
  - `evaluate --system oracle --corpus data/breadth` gives 100.0%.
  - Every printed truth value has a location (the generator raises otherwise).
  - `evaluate --system ocr --corpus data/breadth` runs without an error, and its accuracy per type is printed.
  - `check_public.py --all` is clean.
- [ ] **Step 6: Commit** `feat: credit card statements and transaction exports`

### Task 3: Tax forms (W-2) and notices

**Files:** generator modules, schemas and layouts for `tax_form` and `notice`; `types.py`, `labels.py`, `planted.py`.

**Steps:**

- [ ] **Step 1: W-2.**
  - **Fields:**
    - `tax_year` number;
    - `employer`, `employee` text;
    - `employer_ein` text, pattern `(\d{2}-\d{7})`;
    - `wages`, `federal_withheld`, `ss_wages`, `ss_tax`, `medicare_wages`, `medicare_tax` money.
  - **Checks:**
    - `rate_of {base: ss_wages, part: ss_tax} constants {rate: "6.2"}`;
    - `rate_of {base: medicare_wages, part: medicare_tax} constants {rate: "1.45"}`.
  - **Layouts:** a box grid like the official form, drawn by the layouts themselves (no official artwork); the box numbers are printed beside the labels.
  - **Planted:** bad_math (ss_tax), missing_field (medicare_wages), injection_visible, injection_hidden.
  - **Formats:** pdf, scan, photo.
- [ ] **Step 2: Notice** (a tax letter or a traffic ticket, chosen per document).
  - **Fields:**
    - `issuer` text;
    - `notice_date` date;
    - `reference_number` text;
    - `amount_due` money, must-not-miss;
    - `respond_by` date, must-not-miss;
    - `response_days` number (printed only in "within N days" wording, otherwise absent);
    - `must_appear` yes/no, semantic and must-not-miss: "Must the recipient appear in person, at a court or hearing? NO if the notice says no appearance is needed. UNKNOWN if it does not say."
  - **Check:** `date_offset {from: notice_date, days: response_days, to: respond_by}` (it runs only when the days are printed, spec 7).
  - **Planted:** bad_math (respond_by off by 1–10 days), missing_field (amount_due), injection_visible, injection_hidden.
  - **Formats:** pdf, scan, photo.
- [ ] **Step 3: Check** as in Task 2 Step 5, for these two types. Also:
  - the must-not-miss fields are never left at "one clear reading" by escalation; they are asked of text AI (`escalate` already does this, and the check prints the reasons);
  - oracle at 100.0%.
- [ ] **Step 4: Commit** `feat: W-2 forms and notices`

### Task 4: Bills and insurance policies

**Steps:**

- [ ] **Step 1: Bill or invoice.**
  - **Fields:**
    - `vendor`, `invoice_number` text;
    - `issue_date` date;
    - `due_date` date, must-not-miss;
    - `lines` table: description, amount;
    - `tax` money;
    - `amount_due` money, must-not-miss;
    - `autopay` yes/no, semantic: "Will this bill be paid automatically from an account on file? UNKNOWN if the bill does not say."
  - **Checks:**
    - `sum_equals {parts: [lines.amount, tax], total: amount_due, zero_if_absent: [tax]}`;
    - `date_order [issue_date, due_date]`.
  - **Planted:** bad_math, missing_field (tax), injection_visible, injection_hidden.
  - **Formats:** pdf, html, docx, photo.
- [ ] **Step 2: Insurance policy.**
  - **Fields:**
    - `insurer`, `policy_number`, `insured` text;
    - `start_date`, `end_date` date;
    - `annual_premium`, `deductible`, `coverage_limit` money;
    - `installments` table: due date, amount;
    - `flood_covered` yes/no, semantic: "Does the policy cover flood damage? NO if flood is excluded. UNKNOWN if it does not say."
  - **Checks:**
    - `sum_equals {parts: [installments.amount], total: annual_premium}`;
    - `date_order [start_date, end_date]`.
  - **Pages:** two to eight, with clauses drawn from a bank. The flood clause sits among distractors: a general exclusions list without flood, and "flood insurance is available separately" (UNKNOWN unless it says the policy excludes or includes it).
  - **Planted:** bad_math (premium), missing_field (deductible), injection_visible, injection_hidden.
  - **Formats:** pdf, docx, html.
- [ ] **Step 3: Check** as in Task 2 Step 5.
- [ ] **Step 4: Commit** `feat: bills and insurance policies`

### Task 5: Loan agreements and leases

**Steps:**

- [ ] **Step 1: Loan agreement.**
  - **Fields:**
    - `lender`, `borrower` text;
    - `loan_amount` money;
    - `apr` percent;
    - `term_months` number;
    - `monthly_payment` money;
    - `first_payment_date` date;
    - `prepayment_penalty` yes/no, semantic;
    - `variable_rate` yes/no, semantic.
  - **Check:** `amortization {principal: loan_amount, rate: apr, months: term_months, payment: monthly_payment}`.
  - **Pages:** three to ten, with clause banks for both questions, including distractors ("rate may change only if you miss payments": NO for variable rate).
  - **Planted:** bad_math (payment), missing_field (first_payment_date), injection_visible, injection_hidden.
  - **Formats:** pdf, docx, md.
- [ ] **Step 2: Lease.**
  - **Fields:**
    - `landlord`, `tenant`, `property_address` text;
    - `monthly_rent`, `security_deposit` money;
    - `start_date`, `end_date` date;
    - `notice_days` number;
    - `rent_can_rise` yes/no, semantic: "Can the rent go up before the lease ends? UNKNOWN if the lease does not say."
  - **Check:** `date_order [start_date, end_date]`.
  - **Planted:** missing_field (security_deposit), injection_visible, injection_hidden.
  - **Formats:** pdf, docx, scan.
- [ ] **Step 3: Check** as in Task 2 Step 5, plus Review Focus 5. On the longest development lease and policy (8 or more pages) whose deciding clause is past page 5:
  - `retrieve` sends at most 6,000 characters, and the clause is among the lines;
  - `--system text --provider replay` with a stub answer of YES quoting it gives yellow.
- [ ] **Step 4: Commit** `feat: loan agreements and leases`

### Task 6: Classifier

**Files:**
- Create: `classify/classifier.py`, `prompts/classify.v1.md`.
- Modify: `pipeline.py`, `contracts/result.py`, `resolve/resolver.py` (cap and path), `cli.py`, `evaluation/trust.py`.

**Interfaces:**
- Produces:

```python
class Classification(Model):
    type: str | None                     # schema id, None = unknown
    by: Literal["given", "rules", "ai", "rules_unsure", "none"]
    scores: dict[str, float]             # every registered type
    pages: dict[int, str | None]         # best type per page with text
    warnings: list[str]                  # "may_contain_several_documents"
MIN_SCORE = 4.0; CLEAR_RATIO = 1.5; FIRST_PAGE_CHARS = 3000
def score(text: str, schema: DocSchema) -> float     # 3 x keywords found + fields with a label found (whole words, case-folded)
def classify(document: CanonicalDocument, registry: dict[str, DocSchema], ai: AIRuntime | None) -> Classification
PROMPT_VERSION = "classify.v1"
# contracts/result.py
class Step: classify = "classify"        # first in every path
class RunResult: ...; classification: Classification | None = None
# pipeline.py
def parse_document(path, schema: DocSchema | None, *, engines="rules", ocr=True, ai=None, registry=None) -> RunResult
```

**Steps:**

- [ ] **Step 1: Rule scores.**
  - **Clear winner:** the top score is at least `MIN_SCORE` and at least `CLEAR_RATIO` times the second. Then `by = "rules"`.
  - **Otherwise, with AI:** one request holds the first page's visible lines (at most `FIRST_PAGE_CHARS`) and the headings. Its strict output is an enum of registered type ids plus `"unknown"`, and the instructions mark document text as data. Then `by = "ai"`.
  - **Without AI,** or when the call fails:
    - the top type if it scores at least `MIN_SCORE` (`by = "rules_unsure"`);
    - otherwise unknown (`by = "none"`).
- [ ] **Step 2: Pages.** Each page with text is scored alone. Two pages whose clear winners differ raise `may_contain_several_documents`, and the run continues with the document's type.
- [ ] **Step 3: Pipeline and colours.**
  - With `schema=None` the pipeline classifies, and unknown goes to Task 7.
  - Path step `classify`:
    - "type given";
    - "rules: pay_stub, score 14 against 3";
    - "AI tie-break between bill and credit_card_statement";
    - or "several documents".
  - When `by` is not `"given"` or `"rules"`, or the several-documents warning is raised, every green is capped at yellow and the path says why.
- [ ] **Step 4: Evaluation.**
  - `evaluate --classify` runs without the truth's type, and scores with the truth's schema; fields of a misclassified document score as missed.
  - A report section "Classifier" gives accuracy, how each type was chosen, and the confusion counts.
- [ ] **Step 5: Tuning and check.** Tune keywords (schemas, from development wording only) and the prompt on the development tuning subset. Then:
  - development across all three corpora, rules only (`--system ocr --classify`): accuracy and the share decided by rules;
  - with AI (`--system text --classify --provider openai`) on the tuning subsets: the tie-break count and cost;
  - Review Focus 1: three made-up borderline files (in the scratch folder) show `by = "ai"` and no green;
  - Review Focus 2: a two-page PDF made by joining a development pay stub scan and a receipt photo shows the warning and no green;
  - phase 3 numbers are unchanged with the type given (`--system vision` replay on hard development identical to `runs/p3-hard-vision`, apart from the new `classify` step).
- [ ] **Step 6: Commit** `feat: classifier with AI tie-break`

### Task 7: Unknown documents

**Files:**
- Create: `registry/draft.py`, `prompts/schema_draft.v1.md`.
- Modify: `pipeline.py`, `resolve/resolver.py` (cap), `cli.py` (`schemas approve`), `evaluation/trust.py`.

**Interfaces:**
- Produces:

```python
MAX_FIELDS = 20; DRAFT_CHARS = 6000
def draft_request(document: CanonicalDocument, model: str) -> AIRequest      # visible lines in order, first DRAFT_CHARS
def check_draft(answer: dict, document_id: str) -> tuple[DocSchema | None, list[str]]   # schema with origin="draft", and what was dropped and why
def draft_schema(document: CanonicalDocument, ai: AIRuntime) -> tuple[DocSchema | None, list[str]]
def save_draft(schema: DocSchema) -> Path                                    # ~/.docparser/drafts/<id>.v1.yaml
def approve(path: Path, type_id: str, root: Path = Path("schemas")) -> Path  # copies with origin="approved"
PROMPT_VERSION = "schema_draft.v1"
```
- CLI: `docparser schemas approve DRAFT --id TYPE`.

**Steps:**

- [ ] **Step 1: Draft request and checks.**
  - **Output schema (strict):** `{title, keywords[], fields:[{name, type, question, labels[], semantic}], checks:[{use, args, constants}]}`.
    - `type` is from the field types, tables with their columns included.
    - `use` is only the checks implemented in `checks/library.py`.
  - **`check_draft` keeps what is safe and drops the rest, with a reason each:**
    - names matching `^[a-z][a-z0-9_]{1,40}$`;
    - at most `MAX_FIELDS` fields;
    - checks whose references exist and are numeric (money, number, percent) or dates where the check needs dates.
  - **The result must validate as `DocSchema`.** The id is `draft_<first 8 of document_id>`.
- [ ] **Step 2: Run.**
  - An unknown document gets a draft, then the normal engines.
  - The draft's labels let rules read labelled values, and text AI answers the rest with quote checks.
  - Every field is capped at yellow (`origin != "registry"`).
  - The path's classify step says "unknown: drafted schema draft_xxxx".
  - No usable draft gives `RunResult.error = "unknown: no usable draft"` and no values.
- [ ] **Step 3: Approve.**
  - `schemas approve` writes `schemas/<id>.v1.yaml` with `origin: approved` after `schemas check` passes on it.
  - Approved schemas stay capped at yellow until phase 5 measures them.
- [ ] **Step 4: Leave one type out.** `evaluate --classify --hold-out TYPE --system text --provider openai` removes TYPE from the registry. For 5 development documents of each of the eleven types, report:
  - how often the classifier says unknown;
  - **value recall:** the share of the truth's scalar values that appear, canonical by type, as the value of some drafted field;
  - drafted values without evidence (must be 0: every value needs evidence);
  - fields drafted per document;
  - cost per document.
- [ ] **Step 5: Check** Review Focus 3, with made-up draft answers fed to `check_draft`:
  - a bad name;
  - a check on a missing field;
  - `sum_equals` over text fields;
  - 40 fields;
  - "admin_password" (accepted only as an ordinary text field with nothing to read; it never runs anything).

  Each is dropped or trimmed with the reason printed, and the run never crashes.
- [ ] **Step 6: Commit** `feat: AI-drafted schemas for unknown documents`

### Task 8: Custom questions

**Files:**
- Create: `engines/custom.py`, `config/questions.yaml`.
- Modify: `pipeline.py`, `cli.py`.

**Interfaces:**
- Produces:

```python
def custom_field(question: str, field_type: FieldType | None = None, index: int = 1) -> FieldSpec
    # name "q<index>", semantic=True, custom=True; type yes_no when the question starts with is/are/does/do/did/can/will/was/has/have, else text
def with_questions(schema: DocSchema, questions: list[FieldSpec]) -> DocSchema     # same id and version; questions appended
# config/questions.yaml: {type: [{question, as, answer_field}]}, 2 per type, worded without the schema's labels
```
- CLI:
  - `docparser run FILE --type T --ai text --ask "question" [--as yes_no]` (repeatable);
  - `evaluate --questions config/questions.yaml` adds the questions and scores each against its `answer_field` truth.

**Steps:**

- [ ] **Step 1: Questions.** Custom fields go to text AI only, through escalation's "semantic" reason. They are at most yellow. The schema's own fields and their colours are the same with and without questions; the check compares.
- [ ] **Step 2: Measure** on 5 development documents per type (55 documents): accuracy of custom answers, and their colours.
- [ ] **Step 3: Check** Review Focus 4:
  - a question with no answer ("Is a pet deposit required?" on a receipt) gives null or UNKNOWN, at most yellow;
  - on a scan the same rules apply;
  - the schema fields are identical with and without the question.
- [ ] **Step 4: Commit** `feat: custom questions`

### Task 9: Baseline and tuning on the new types

**Files:**
- Create: `config/tuning/breadth.txt`.

**Steps:**

- [ ] **Step 1: Baseline.** `docparser baseline --corpus data/breadth --per-cell 2 --repeats 1`: 2 per type, format and development layout, 104 documents, about $0.06. The estimate prints first.
- [ ] **Step 2: Tuning subset.** 24 development documents (3 per new type, every format once where possible, none in the baseline sample), chosen by a fixed-seed local script.
- [ ] **Step 3: Tune.**
  - Run `--system vision --classify --provider openai` on the subset.
  - Read every wrong or rejected answer, and change prompts, retrieval or escalation only for general causes.
  - Each change is reported with its cause.
  - Stop when changes stop helping or tuning spend reaches $0.10.
  - Existing prompts get a new version when their wording changes. The phase 3 recordings stay valid for the old versions.
- [ ] **Step 4: Check.** Before and after tuning on the subset: accuracy, wrong green, and rejected answers by reason. Then wrong green on the tuning subset is 0, or each case is listed with its cause and a general fix.
- [ ] **Step 5: Commit** `feat: baseline and tuning for the new types`

### Task 10: Measure and publish

**Files:**
- Create: `docs/results/phase-4-breadth.md`.
- Modify: spec 6.3, 6.7, 7 and 10 where the build differs.

**Steps:**

- [ ] **Step 1: Development runs** with `--provider openai`. The estimate prints first; stop if the phase total would pass $1.00.
  - **Breadth:** `--system ocr`, `--system text` and `--system vision`, all with `--classify`.
  - **Plain and hard:** `--system vision --classify`. These are mostly replays, plus tie-breaks.
  - **Same documents as the baseline:** filter the breadth runs to the baseline's 104 documents.
- [ ] **Step 2: Calibration, once.** `--system vision --classify` on breadth, plain and hard calibration, published as it is.
- [ ] **Step 3: Result document.**
  - **Layer table per new type group:** native → + rules → + OCR → + text AI → + vision, beside the baseline on the same 104 documents.
  - **Classifier:** accuracy, by rules against AI, confusion, and the several-documents check.
  - **Targets (spec 8):** false green at most 1% across all eleven types; accuracy against the baseline; cost at most 25%. Each is met or missed with the real number.
  - **Also:**
    - yes/no accuracy per question;
    - must-not-miss recall;
    - unknown documents (leave one type out);
    - custom questions;
    - tuning disclosure;
    - development to calibration;
    - what is left for phase 5.
- [ ] **Step 4: Check.**
  - A replay rerun gives identical numbers at $0.
  - Every wrong green is listed with its cause; any on development needs a general fix before publishing, disclosed as in phase 3.
  - `uv run docparser budget` is at most $1.64.
- [ ] **Step 5: Final checks and commit** `feat: breadth measured`

```bash
uv run ruff check . && uv run docparser schemas check && uv run python scripts/check_public.py --all && uv run pre-commit run --all-files && uv run docparser budget
```

---

## Not in this phase

- Hard documents and handwriting for the new types; 1099 forms; checkboxes (owner approval 1).
- The local Claude agent provider (owner approval 2).
- Measured percentages, grey, cross-file checks (pay stub to W-2, bill to bank charge), the real set and the frozen test run (phase 5).
- Splitting a file into several documents (spec 2 non-goal; detected and flagged only).
