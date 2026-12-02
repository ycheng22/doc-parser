"""One document, start to finish, without AI: intake, parse (with OCR where a page needs it), engines, resolver."""

import time
from pathlib import Path
from typing import Literal

from docparser.contracts.result import RunResult
from docparser.engines.native import run_native
from docparser.engines.rules import run_rules
from docparser.intake.inspect import Reason, Rejected, inspect
from docparser.parsers.base import parse
from docparser.registry.model import DocSchema
from docparser.resolve.resolver import resolve

Engines = Literal["native", "rules"]


def _rejected(schema: DocSchema, engines: str, error: str) -> RunResult:
    return RunResult(
        run_id=f"{engines}-rejected",
        document_id="",
        document_type=schema.id,
        schema_id=schema.key,
        system=f"no-ai-{engines}",
        fields={},
        error=error,
    )


def parse_document(
    path: Path, schema: DocSchema, *, engines: Engines = "rules", ocr: bool = True
) -> RunResult:
    """engines="native" runs the native engine alone; "rules" runs native and then rules. `ocr=False` leaves scans
    and photos unread, for the layer comparison."""
    started = time.perf_counter()
    try:
        document = parse(inspect(path), ocr=ocr)
    except Rejected as error:
        return _rejected(schema, engines, f"{error.reason}: {error.message}")
    except Exception:  # a damaged file that passed intake; the message never carries document text
        return _rejected(schema, engines, f"{Reason.corrupt}: the file is damaged or too complex to read")
    system = "ocr" if ocr and engines == "rules" else engines
    runs = [run_native(document, schema)]
    if engines == "rules":
        runs.append(run_rules(document, schema))
    fields = resolve(document, schema, runs)
    return RunResult(
        run_id=f"{system}-{document.document_id[:12]}",
        document_id=document.document_id,
        document_type=schema.id,
        schema_id=schema.key,
        system=f"no-ai-{system}",
        fields=fields,
        ms=round((time.perf_counter() - started) * 1000),
        warnings=document.warnings,
    )
