# gpt-6-luna against Gemini 4 Hydrogen

The AI engines ask through one request shape, so a second vendor is an adapter, not a rewrite
(`src/docparser/ai/gemini_provider.py`, chosen by model name in `src/docparser/ai/providers.py`; design in
`docs/superpowers/specs/2026-12-11-gemini-provider-design.md`). This compares the two models on the same documents.

## Setup

- **Documents:** 100 test documents from each of the three corpora (300 in all), seeded and proportional by document
  type, drawn before any result was seen (`config/gemini-sample/`).
- **Models:** `gpt-6-luna` (reasoning effort none, the project's default) and `gemini-4-hydrogen` with thinking level
  medium. Same prompts, same engine code, same order of steps: code reads first; only the AI steps differ.
- **Runs:** `runs/p8-test-*` (gpt-6-luna, the phase 8 test run) and `runs/gem-sample-*` (Gemini, `--rates none`).
  Table: `uv run python scripts/compare_models.py --model gpt-6-luna runs/p8-test-generated runs/p8-test-hard
  runs/p8-test-breadth --model gemini-4-hydrogen runs/gem-sample-generated runs/gem-sample-hard runs/gem-sample-breadth
  --only-files-dir config/gemini-sample`.
- **Not compared:** colours (rates are measured per model; Gemini has no calibration run, so it shows no green) and
  time (gpt-6-luna's answers were replayed from recordings).

## Results

| Corpus | Model | Docs | Fields | Accuracy | Coverage | Precision | Wrong | AI failures | AI calls/doc | Cost/doc | AI-only fields | AI-only right |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| generated | gpt-6-luna | 100 | 1016 | 90.5% | 88.9% | 99.7% | 3 | 0 | 2.5 | $0.00027 | 511 | 99.6% |
| generated | gemini-4-hydrogen | 100 | 1016 | **91.1%** | 89.4% | **99.9%** | 1 | 0 | 2.5 | $0.01548 | 516 | **100.0%** |
| hard | gpt-6-luna | 100 | 1016 | 85.5% | 89.1% | 94.1% | 53 | 0 | 3.3 | $0.00031 | 481 | 97.9% |
| hard | gemini-4-hydrogen | 100 | 1016 | **86.9%** | 90.2% | **94.7%** | 49 | 0 | 3.3 | $0.01986 | 492 | **98.8%** |
| breadth | gpt-6-luna | 100 | 835 | 93.2% | 93.9% | 98.1% | 15 | 0 | 1.9 | $0.00029 | 497 | 98.2% |
| breadth | gemini-4-hydrogen | 100 | 835 | 93.1% | 93.7% | 98.1% | 15 | 0 | 1.9 | $0.01494 | 495 | 98.2% |

*AI-only fields: values only an AI engine gave (no code reading agreed), where the two models can differ.*

**Field by field (2,867 fields):** both right 2,553; only Gemini right 33; only gpt-6-luna right 13; neither 268.
Pooled accuracy 90.2% against 89.5%. The 46 fields where they differ favour Gemini (two-sided sign test p = 0.005),
mostly on the hard corpus (net +14 fields there, +6 on generated, -1 on breadth).

**Cost:** Gemini costs about 58 times as much per document ($0.0168 against $0.0003 on average): its list price is 15
times higher and medium thinking adds output tokens to every call (on average, output plus thinking: 270 tokens on a vision
crop or a classification, 410 on a column map, 690 on a table, 1,010 on a text question). The comparison spent $4.97 on Gemini (the 300 documents, pilot included), on its own
ledger (`~/.docparser/ledger-gemini.jsonl`), within the owner's approved cap.

**Reliability:** 768 Gemini requests (749 distinct), no failed call, no reply cut short, no schema violation; structured output
through `responseJsonSchema` held every time.

## What it means

- The engine's design carries most of the accuracy: 89% of fields are right under both models, because code reads
  them first and checks them. The model changes the result on 1.6% of fields.
- Gemini 4 Hydrogen is measurably better on the fields the AI decides, most of all on the hard corpus, at about 58
  times the price.
- **Default:** gpt-6-luna stays the default. The live demo runs on a few cents a day, and a 0.7-point gain does not pay
  for 58 times the cost there.
- **Second call:** the natural use of Gemini is an escalation, not a default: ask it only where gpt-6-luna's answer is
  rejected (quote check fails, a check fails, readings disagree) on scans and photos. That would cost a fraction of a
  full Gemini run. Not built; it needs a calibration run per model before its answers can be green.
