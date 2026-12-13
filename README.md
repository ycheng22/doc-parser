# doc-parser

[![The demo page replaying a scanned pay stub: the engine's steps light up, values arrive with notes, and clicking net pay shows its quote and the check that passed](docs/media/demo.gif)](https://docparser.vectorlab.me)

**[See the demo](https://docparser.vectorlab.me)**: recorded runs, replayed step by step, with the evidence for every value.

Reads an ordinary person's financial documents (PDF, scan, photo, Excel, CSV, Word and more) and returns values,
dates and yes/no answers. Every answer shows how sure it is, where it came from, and which steps produced it.

Code reads first. OCR and AI are used only where they are measured to help. A value is green only when values with
the same evidence were measured right at least 99% of the time (lower bound) and a check confirms it. On the test set,
run a second time after the phase 8 fixes, 2 of 1,012 green values were wrong (both a bullet kept in a receipt item's
label, every amount right); accuracy is 85–93% depending on the corpus.

**Status: phase 9 (demo page).** The engine runs as an API, a worker and a local app with one command, and live at
https://docparser.vectorlab.me. The front page is a demo built from recorded runs: watch it read a scanned pay stub
step by step, try the documents made to break it, see how it is built and the numbers behind it. The app itself is at
https://docparser.vectorlab.me/app, where you can run the bundled samples and ask your own questions about them (no
uploads; a few AI runs per visitor). The AI layer has two providers; the default model is Gemini 4 Hydrogen, with gpt-6-luna
still supported.

All documents here are made up. There is no real person's data in this repository.

## Run it

You need Docker. Then:

```
docker compose up
```

Open http://localhost:8080 for the demo page and http://localhost:8080/app for the app. The first start builds the
backend image (about 1.5 GB, with OCR and CPU-only PyTorch) and installs the app's packages, so it takes a few
minutes; later starts take about 30 seconds.

Pick one of the seven **samples** on the app's Runs page: a pay stub, a bank statement with a planted prompt
injection, a scanned pay stub, a receipt photo, a loan agreement whose numbers do not add up, an XML transaction export, and a
lease with two custom questions. Their AI answers are recorded in `samples/`, so they run at no cost and with no
OpenAI key. You can also upload your own file; without paid AI it runs through code and OCR only, and the AI steps
show as unavailable.

If port 8080 or 8000 is taken (or reserved by Windows), set `DOCPARSER_WEB_PORT` or `DOCPARSER_API_PORT` in `.env`.
Everything binds to localhost. Data stays in Docker volumes (`docker compose down -v` removes it).

## Paid AI (optional)

Copy `.env.example` to `.env`, set `GEME_API_KEY`, and set `DOCPARSER_PAID_AI=on`. Answers the recordings do not
have are then sent to Gemini (`gemini-4-hydrogen`, the default; `DOCPARSER_MODEL=gpt-6-luna` with `OPENAI_API_KEY`
switches to OpenAI) and recorded, so nothing is paid for twice. Recordings are per model, so the bundled samples
(recorded with gpt-6-luna) replay only under that model until Gemini runs are recorded. A new Gemini document is
capped at $0.10 (gpt-6-luna: $0.002).

Spending stops at `DOCPARSER_SERVICE_CEILING_USD` (default $0.05), a total over the whole ledger, and at a hard cap of
$4.50. No prompt asks before the service spends, so these caps are the guard; use a separate OpenAI project with a
low limit. The app shows a banner whenever paid AI is on. Do not run paid CLI commands and the paid service at the
same time against different ledgers.

## Command line

```
uv sync
uv run docparser run path/to/file.pdf          # parse one file with code and OCR only
uv run docparser run file.pdf --ai vision      # add the AI engines, replayed from recordings
                                               # (--provider live pays for answers not recorded)
uv run docparser run file.pdf --ai vision --provider live --model gemini-4-hydrogen   # Gemini (GEME_API_KEY)
uv run docparser evaluate --help               # accuracy runs over a data set
uv run docparser calibrate --help              # rebuild config/rates.json from calibration runs
uv run docparser budget                        # what each ledger has spent
uv run python scripts/compare_models.py --help # two models side by side on the same documents
```

For development: `uv run pre-commit install` and `uv run playwright install chromium` (the generator renders
documents with it).

## Layout

| Path | What |
|---|---|
| `src/docparser/` | the engine: intake, parsers, OCR, classifier, engines, resolver, checks, confidence, AI |
| `src/docparser/service/` | API, worker, Postgres queue and stores, logs |
| `web/` | the Angular 21 + Tailwind 4 app |
| `schemas/`, `prompts/`, `config/` | document types, AI prompts, thresholds and measured rates |
| `samples/` | the bundled samples and their recorded AI answers |
| `scripts/` | generators and the public-repo check |
| `docs/` | design, plans, and measured results per phase |

## Docs

- [Design](docs/superpowers/specs/2026-11-30-doc-parser-design.md) and
  [phase 6 design](docs/superpowers/specs/2026-12-10-phase-6-service-design.md)
- Results: [phase 5 confidence](docs/results/phase-5-confidence.md),
  [phase 6 service](docs/results/phase-6-service.md), and earlier phases in [docs/results](docs/results)
- [Working rules](docs/working-rules.md)
