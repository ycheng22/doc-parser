# doc-parser

Reads an ordinary person's financial documents (PDF, scan, photo, Excel, CSV, Word and more) and returns values,
dates and yes/no answers. Every answer shows how sure it is, where it came from, and which steps produced it.

Code reads first. OCR and AI are used only where they are measured to help.

**Status: phase 0.** Data formats, made-up test documents with exact answer keys, and a measured baseline.

All documents here are made up. There is no real person's data in this repository.

- [Design](docs/superpowers/specs/2026-11-30-doc-parser-design.md)
- [Phase 0 baseline result](docs/results/phase-0-baseline.md)
- [Phase 0 plan](docs/superpowers/plans/2026-12-01-phase-0-contracts-and-truth.md)

## Setup

```
uv sync
uv run pre-commit install
uv run playwright install chromium
```
