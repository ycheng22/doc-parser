"""Common OCR slips, fixed on OCR words before lines and tables are built (parsers/ocr.py), so a misread "$" or a
dash for a decimal point does not break a table. A block's text is the OCR reading after these repairs; each page
counts its repaired words in a warning, ocr_repaired:<page>:<count>. Native text is never repaired. Fixes are narrow, so a repaired token reads one way
only:
- a date or number split at a dash or slash is joined: "2025-12- 18" -> "2025-12-18";
- inside a token that holds at least two digits and only number-like characters: O or o next to a digit -> 0, l or I
  next to a digit -> 1, S or s between digits or right after "$" -> 5, and a dash before the last two digits of an
  amount that shows it is money ("$", a thousands comma or brackets) -> a decimal point ("4,347-54" -> "4,347.54";
  "2025-12" and "12-18" stay as they are);
- a colon, semicolon or comma at the end of a number-like token, or at the end of the whole text, is dropped
  ("Medicare:", "54,085.70:"); inside a name ("Smith, Jo") it stays.
A leading S before an amount may be "$" or "5". It is read as "$" only on a page where at least 80% of the OCR
amounts start with "$"; otherwise it is left alone and the amount stays unread. When that guess is wrong the amount
is off by 500 or more, and a sum check over it fails.
"""

import re

_SPLIT = re.compile(r"(?<=\d)([-/]) (?=\d)")
_NUMBERISH = re.compile(r"[$(+\-]?[\dOolISs,.\-]*\d[\dOolISs,.\-]*\)?")
_DASH_DECIMAL = re.compile(r"(\(?\$?(?:\d{1,3}(?:,\d{3})+|\d+))-(\d{2})(\)?)")
_AMOUNT = re.compile(r"[$S]?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}")
_S_AMOUNT = re.compile(r"^S(?=(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}$)")
DOLLAR_SHARE = 0.8


def _token(token: str, dollars: bool) -> str:
    core = token.rstrip(":;,")
    if dollars:
        core = _S_AMOUNT.sub("$", core)
    if sum(ch.isdigit() for ch in core) < 2 or not _NUMBERISH.fullmatch(core):
        return token
    fixed = core
    fixed = re.sub(r"(?<=\$)[Ss]", "5", fixed)
    for _ in range(2):  # letters next to letters that become digits
        fixed = re.sub(r"(?<=\d)[Oo]|[Oo](?=\d)", "0", fixed)
        fixed = re.sub(r"(?<=\d)[lI]|[lI](?=\d)", "1", fixed)
        fixed = re.sub(r"(?<=[\d,.])[Ss](?=[\d,.])", "5", fixed)
    if (match := _DASH_DECIMAL.fullmatch(fixed)) and any(mark in match[1] for mark in "$,("):
        fixed = f"{match[1]}.{match[2]}{match[3]}"
    return fixed


def repair(text: str, *, dollars: bool = False) -> str:
    """`dollars`: the document writes its amounts with "$", so a leading S on an amount is a misread "$"."""
    joined = _SPLIT.sub(r"\1", text)
    if not joined.strip():
        return joined
    fixed = " ".join(_token(t, dollars) for t in joined.split(" "))
    return fixed.rstrip(":;,") or fixed


def dollar_share(texts: list[str]) -> float:
    """Share of amount-shaped tokens that start with "$"."""
    amounts = [t for text in texts for t in text.split() if _AMOUNT.fullmatch(t.rstrip(":;,"))]
    return sum(t.startswith("$") for t in amounts) / len(amounts) if amounts else 0.0
