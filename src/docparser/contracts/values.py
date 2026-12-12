"""Field types and normalization. Unreadable input gives None, never a guess."""

import re
import unicodedata
from datetime import date
from decimal import Decimal
from enum import StrEnum

Value = str | list[dict[str, str | None]] | None


class FieldType(StrEnum):
    text = "text"
    date = "date"
    money = "money"
    number = "number"
    percent = "percent"
    yes_no = "yes_no"
    table = "table"


_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            "jan january",
            "feb february",
            "mar march",
            "apr april",
            "may",
            "jun june",
            "jul july",
            "aug august",
            "sep sept september",
            "oct october",
            "nov november",
            "dec december",
        ),
        1,
    )
    for name in names.split()
}
_DASHES = dict.fromkeys((0x00AD, 0x2010, 0x2011, 0x2012, 0x2013, 0x2212), "-")
_TIME = re.compile(r",? (?:at )?(?:[01]?[0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9])?(?: ?[AaPp][Mm])?$")
_DIGITS = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)"
_MONEY = re.compile(rf"({_DIGITS}(?:\.[0-9]{{1,2}})?|\.[0-9]{{2}})")
_NUMBER = re.compile(rf"-?{_DIGITS}(?:\.[0-9]+)?|-?\.[0-9]+")


def normalize(field_type: FieldType, raw: str, *, period: tuple[date, date] | None = None) -> str | None:
    """Turn printed text into its one canonical string, or None if it cannot be read for certain.

    `period` supplies the year for dates printed as month/day only.
    """
    if field_type is not FieldType.text:
        raw = raw.translate(_DASHES)  # before invisible characters go, because a soft hyphen can be a minus
    visible = "".join(c for c in raw if unicodedata.category(c) != "Cf")
    text = " ".join(visible.split())
    if field_type is FieldType.table:
        raise ValueError("tables are normalized column by column")
    if not text:
        return None
    if field_type is FieldType.text:
        return text
    if field_type is FieldType.yes_no:
        return text.upper() if text.upper() in {"YES", "NO", "UNKNOWN"} else None
    if field_type is FieldType.money:
        return _money(text)
    if field_type is FieldType.date:
        found = _date(text, period)
        return found.isoformat() if found else None
    return _plain_number(text.removesuffix("%").strip() if field_type is FieldType.percent else text)


_OCR_TAIL_MONEY = ".,:;"  # a trailing "-" is a minus sign ("45.00-"), so it is not stripped as noise
_OCR_TAIL_DATE = ".,-:;"
_DOT_GROUPED = re.compile(r"[0-9]{1,3}(?:\.[0-9]{3})+\.[0-9]{2}")  # "3.170.24": dots group thousands (OCR)


def _money(text: str) -> str | None:
    # OCR punctuation: one stray mark before or after an amount ("$2,772.51." or ";$45.00")
    if text and text[-1] in _OCR_TAIL_MONEY:
        text = text[:-1].rstrip()
    if text and text[0] in _OCR_TAIL_MONEY and not re.match(r"\.[0-9]{2}$", text):
        text = text[1:].lstrip()
    bracketed = text.startswith("(") and text.endswith(")")
    if bracketed:
        text = text[1:-1].strip()
    if text.count("$") > 1:
        return None
    signs = ""
    while text and text[0] in "+-$ ":
        signs += text[0] if text[0] in "+-" else ""
        text = text[1:]
    if text.endswith("-"):
        signs, text = signs + "-", text[:-1].strip()
    if _DOT_GROUPED.fullmatch(text) and not signs and not bracketed:  # one OCR defect is repaired, not two
        whole, cents = text.rsplit(".", 1)
        text = f"{whole.replace('.', '')}.{cents}"
    if len(signs) + bracketed > 1 or not _MONEY.fullmatch(text):
        return None
    amount = Decimal(text.replace(",", ""))
    if (bracketed or signs == "-") and amount:
        amount = -amount
    return f"{amount:.2f}"


def _plain_number(text: str) -> str | None:
    if not _NUMBER.fullmatch(text):
        return None
    plain = f"{Decimal(text.replace(',', '')):f}"
    plain = plain.rstrip("0").rstrip(".") if "." in plain else plain
    return "0" if plain in {"-0", ""} else plain


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _date(text: str, period: tuple[date, date] | None) -> date | None:
    text = _TIME.sub("", text)
    if text and text[-1] in _OCR_TAIL_DATE:  # OCR punctuation: "8 Dec 2025."
        text = text[:-1].rstrip()
    if m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text):
        return _safe_date(int(m[1]), int(m[2]), int(m[3]))
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})", text):
        year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        return _safe_date(year, int(m[1]), int(m[2]))
    if m := re.fullmatch(r"([A-Za-z]+)\.? (\d{1,2}),? (\d{4})", text):
        month = _MONTHS.get(m[1].lower())
        return _safe_date(int(m[3]), month, int(m[2])) if month else None
    if m := re.fullmatch(r"(\d{1,2}) ([A-Za-z]+)\.? (\d{4})", text):
        month = _MONTHS.get(m[2].lower())
        return _safe_date(int(m[3]), month, int(m[1])) if month else None
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})", text):
        return _in_period(int(m[1]), int(m[2]), period)
    if m := re.fullmatch(r"([A-Za-z]+)\.? (\d{1,2})", text):
        month = _MONTHS.get(m[1].lower())
        return _in_period(month, int(m[2]), period) if month else None
    return None


def _in_period(month: int, day: int, period: tuple[date, date] | None) -> date | None:
    if period is None:
        return None
    start, end = period
    options = (_safe_date(year, month, day) for year in range(start.year, end.year + 1))
    inside = [d for d in options if d and start <= d <= end]
    return inside[0] if len(inside) == 1 else None
