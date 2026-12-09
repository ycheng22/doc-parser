"""XLSX: one block per non-empty cell, with its saved value. Formulas are never calculated. Pictures and charts are
not read: their count is the warning image_not_read:<n>, so nothing is reported absent."""

from datetime import date, datetime
from decimal import Decimal
from importlib.metadata import version

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from docparser.contracts.document import Block, BlockKind, CanonicalDocument, Origin
from docparser.contracts.locations import Cell
from docparser.intake.inspect import Inspected
from docparser.parsers.base import Grid, find_tables


def _decimals(number_format: str) -> int | None:
    """Decimal places the cell's format shows; None for General."""
    if "0" not in number_format:
        return None
    section = number_format.split(";")[0]
    return len(section.split(".")[1].rstrip(")_\\ ").replace("#", "0").rstrip("%")) if "." in section else 0


def display(raw: object, number_format: str) -> tuple[str, str | None]:
    """(text as shown, canonical value). Dates become ISO; numbers keep the places their format shows."""
    if isinstance(raw, datetime):
        raw = raw.date() if raw.time() == datetime.min.time() else raw
    if isinstance(raw, datetime):
        return raw.isoformat(sep=" "), raw.date().isoformat()
    if isinstance(raw, date):
        return raw.isoformat(), raw.isoformat()
    if isinstance(raw, bool):
        return ("TRUE" if raw else "FALSE"), None
    if isinstance(raw, int | float):
        amount = Decimal(repr(raw)) if isinstance(raw, float) else Decimal(raw)
        places = _decimals(number_format)
        if "%" in number_format:  # the format scales by 100 before it rounds: 0.0525 at 0.00% shows 5.25%
            shown = amount * 100
            if places is not None:
                shown = shown.quantize(Decimal(1).scaleb(-places))
            return f"{shown:f}%", f"{amount:f}"
        if places is not None:
            amount = amount.quantize(Decimal(1).scaleb(-places))
        commas = "#,##" in number_format
        text = f"{amount:,f}" if commas else f"{amount:f}"
        return text, f"{amount:f}"
    return str(raw), None


def _invisible(cell) -> bool:
    """White text, or a number format that shows nothing (";;;")."""
    if (
        cell.number_format
        and all(not part.strip() for part in cell.number_format.split(";"))
        and ";" in cell.number_format
    ):
        return True
    colour = cell.font.color if cell.font is not None else None
    rgb = (
        getattr(colour, "rgb", None)
        if colour is not None and getattr(colour, "type", None) == "rgb"
        else None
    )
    return isinstance(rgb, str) and rgb.upper().endswith("FFFFFF")


def parse_xlsx(inspected: Inspected) -> CanonicalDocument:
    formulas = load_workbook(inspected.path, data_only=False)
    saved = load_workbook(inspected.path, data_only=True)
    blocks: list[Block] = []
    tables = []
    warnings: list[str] = []
    for sheet in formulas.worksheets:
        values = saved[sheet.title]
        hidden_sheet = sheet.sheet_state != "visible"
        hidden_rows = {r for r, d in sheet.row_dimensions.items() if d.hidden or d.height == 0}
        hidden_columns = {
            c for d in sheet.column_dimensions.values() if d.hidden for c in range(d.min, d.max + 1)
        }
        grid: Grid = {}
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value is None:
                    continue
                raw = values[cell.coordinate].value
                formula = cell.data_type == "f" or (
                    isinstance(cell.value, str) and cell.value.startswith("=")
                )
                if formula and raw is None:
                    warnings.append(f"formula_without_value:{sheet.title}!{cell.coordinate}")
                    continue
                text, value = display(raw, cell.number_format)
                if not text.strip():
                    continue
                hidden = (
                    hidden_sheet
                    or cell.row in hidden_rows
                    or cell.column in hidden_columns
                    or _invisible(cell)
                )
                block = Block(
                    id=f"{sheet.title}!{cell.coordinate}",
                    kind=BlockKind.cell,
                    text=text,
                    value=value,
                    location=Cell(sheet=sheet.title, address=f"{get_column_letter(cell.column)}{cell.row}"),
                    origin=Origin.native,
                    hidden=hidden,
                )
                blocks.append(block)
                grid[cell.row, cell.column] = block
        tables += find_tables(grid, f"{sheet.title}!")
    if any(b.hidden for b in blocks):
        warnings.insert(0, "hidden_content")
    if images := sum(len(ws._images) + len(ws._charts) for ws in formulas.worksheets):
        warnings.append(f"image_not_read:{images}")
    return CanonicalDocument(
        document_id=inspected.document_id,
        source_name=inspected.path.name,
        media_type=inspected.media_type,
        pages=len(formulas.worksheets),
        blocks=blocks,
        tables=tables,
        warnings=warnings,
        parser_versions={"openpyxl": version("openpyxl")},
    )
