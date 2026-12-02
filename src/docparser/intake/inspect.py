"""Decide whether a file may be read, and as what, before any parser opens it.

The type comes from the content, never from the name alone; the name must agree with it. Archives are measured from
their directory before anything is unpacked. Nothing in a file is executed. Messages are safe to show and never
contain document text.
"""

import hashlib
import io
import json
import re
import zipfile
from enum import StrEnum
from pathlib import Path

import pikepdf
import puremagic
from PIL import Image

from docparser.contracts.base import Model


class Reason(StrEnum):
    empty = "empty"
    too_large = "too_large"
    unknown_type = "unknown_type"
    type_mismatch = "type_mismatch"
    encrypted = "encrypted"
    corrupt = "corrupt"
    too_many_pages = "too_many_pages"
    expands_too_much = "expands_too_much"
    legacy_office = "legacy_office"
    unsafe = "unsafe"  # asks the reader to fetch or expand something, such as an XML entity


class Rejected(Exception):
    def __init__(self, reason: Reason, message: str):
        super().__init__(f"{reason}: {message}")
        self.reason = reason
        self.message = message


class Inspected(Model):
    path: Path
    document_id: str  # SHA-256 of the bytes
    media_type: str
    size: int
    warnings: list[str] = []


MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 200
MAX_UNPACKED = 200 * 1024 * 1024
MAX_RATIO = 100
MAX_SHEET_CELLS = 500_000
MAX_PIXELS = 60_000_000

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
BY_EXTENSION = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".xlsx": XLSX,
    ".docx": DOCX,
    ".csv": "text/csv",
    ".json": "application/json",
    ".xml": "application/xml",
    ".html": "text/html",
    ".htm": "text/html",
    ".md": "text/markdown",
    ".txt": "text/plain",
}
LEGACY = {".xls", ".doc", ".ppt"}
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
TEXT_TYPES = {"text/csv", "application/json", "application/xml", "text/html", "text/markdown", "text/plain"}


def inspect(path: Path) -> Inspected:
    try:
        size = path.stat().st_size
    except OSError as error:
        raise Rejected(Reason.corrupt, "the file cannot be opened") from error
    if size == 0:
        raise Rejected(Reason.empty, "the file is empty")
    if size > MAX_BYTES:
        raise Rejected(Reason.too_large, f"the file is over {MAX_BYTES // 1024 // 1024} MB")
    data = path.read_bytes()
    extension = path.suffix.lower()
    if extension in LEGACY:
        raise Rejected(
            Reason.legacy_office, f"old Office files ({extension}) are not read; save as .xlsx or .docx"
        )
    claimed = BY_EXTENSION.get(extension)
    if claimed is None:
        raise Rejected(Reason.unknown_type, f"files ending in '{extension or 'nothing'}' are not read")
    warnings: list[str] = []
    if data.startswith(OLE):
        if claimed in {XLSX, DOCX} and "EncryptionInfo".encode("utf-16-le") in data:
            raise Rejected(Reason.encrypted, "the file is password protected")
        raise Rejected(Reason.legacy_office, "this is an old Office file; save as .xlsx or .docx")
    found = _content_type(data, claimed)
    if found != claimed:
        raise Rejected(
            Reason.type_mismatch, f"the name says {claimed} but the content is {found or 'unknown'}"
        )
    if claimed == "application/pdf":
        warnings += _check_pdf(data)
    elif claimed.startswith("image/"):
        _check_image(data)
    elif claimed in {XLSX, DOCX}:
        warnings += _check_zip(data, claimed)
    else:
        _check_text(data, claimed)
    return Inspected(
        path=path,
        document_id=hashlib.sha256(data).hexdigest(),
        media_type=claimed,
        size=size,
        warnings=warnings,
    )


def _content_type(data: bytes, claimed: str) -> str | None:
    """What the bytes are, as far as the claimed type matters."""
    head = data[:16]
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
        except zipfile.BadZipFile:
            return (
                claimed if claimed in {XLSX, DOCX} else "application/zip"
            )  # a damaged archive: reported later
        if "xl/workbook.xml" in names:
            return XLSX
        if "word/document.xml" in names:
            return DOCX
        return "application/zip"
    if claimed in TEXT_TYPES:
        return claimed if decode_text(data) is not None else _guess(data)
    return _guess(data)


def _guess(data: bytes) -> str | None:
    try:
        return puremagic.from_string(data, mime=True) or None
    except puremagic.PureError:
        return "text/plain" if decode_text(data) is not None else None


def decode_text(data: bytes) -> str | None:
    """Text in UTF-8 (with or without byte-order mark) or UTF-16 with one; None for binary content."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if b"\x00" in data[:8192]:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1252")
        except UnicodeDecodeError:
            return None


def _check_pdf(data: bytes) -> list[str]:
    try:
        with pikepdf.open(io.BytesIO(data)) as pdf:
            pages = len(pdf.pages)
            encrypted = pdf.is_encrypted
    except pikepdf.PasswordError as error:
        raise Rejected(Reason.encrypted, "the PDF is password protected") from error
    except pikepdf.PdfError as error:
        raise Rejected(Reason.corrupt, "the PDF is damaged and cannot be opened") from error
    if pages == 0:
        raise Rejected(Reason.corrupt, "the PDF has no pages")
    if pages > MAX_PAGES:
        raise Rejected(Reason.too_many_pages, f"the PDF has {pages} pages; the limit is {MAX_PAGES}")
    return ["encrypted_without_password"] if encrypted else []


def _check_image(data: bytes) -> None:
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            if width * height > MAX_PIXELS:
                raise Rejected(
                    Reason.too_large, f"the image has over {MAX_PIXELS // 1_000_000} million pixels"
                )
            image.verify()
    except Rejected:
        raise
    except Exception as error:  # Pillow raises many kinds for damaged images
        raise Rejected(Reason.corrupt, "the image is damaged and cannot be opened") from error


def _check_zip(data: bytes, media_type: str) -> list[str]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            packed = sum(e.compress_size for e in entries)
            unpacked = sum(e.file_size for e in entries)
            if unpacked > MAX_UNPACKED or unpacked > MAX_RATIO * max(packed, 1):
                raise Rejected(Reason.expands_too_much, "the file would unpack to far more than its size")
            if archive.testzip() is not None:
                raise Rejected(Reason.corrupt, "the file is damaged")
            names = {e.filename for e in entries}
            if media_type == XLSX:
                for name in sorted(n for n in names if n.startswith("xl/worksheets/") and n.endswith(".xml")):
                    if _sheet_cells(archive.open(name)) > MAX_SHEET_CELLS:
                        raise Rejected(Reason.too_large, f"a sheet has over {MAX_SHEET_CELLS:,} cells")
    except zipfile.BadZipFile as error:
        raise Rejected(Reason.corrupt, "the file is damaged and cannot be opened") from error
    except (EOFError, OSError, ValueError) as error:
        raise Rejected(Reason.corrupt, "the file is damaged and cannot be opened") from error
    return ["macros_present_not_run"] if any(n.endswith("vbaProject.bin") for n in names) else []


def _sheet_cells(stream) -> int:
    """Cells the sheet's XML actually holds, counted while streaming, stopping once over the limit. The declared
    <dimension> is not trusted: a file can say A1:A1 and hold a million cells."""
    count, tail = 0, b""
    while chunk := stream.read(1 << 20):
        data = tail + chunk
        cut = len(data) - 8  # a tag cut at the chunk's end is counted with the next chunk
        count += sum(1 for m in _CELL_TAG.finditer(data) if m.start() < cut)
        tail = data[max(cut, 0) :]
        if count > MAX_SHEET_CELLS:
            return count
    return count + len(_CELL_TAG.findall(tail))


_CELL_TAG = re.compile(rb"<(?:\w+:)?c[ >/]")


def _cell(address: str) -> tuple[int, int]:
    letters = "".join(ch for ch in address if ch.isalpha())
    digits = "".join(ch for ch in address if ch.isdigit())
    column = 0
    for ch in letters.upper():
        column = column * 26 + ord(ch) - 64
    return column, int(digits or 1)


def _check_text(data: bytes, media_type: str) -> None:
    text = decode_text(data)
    if text is None:
        raise Rejected(Reason.corrupt, "the file is not readable text")
    if media_type == "application/json":
        try:
            json.loads(text)
        except (ValueError, RecursionError) as error:
            raise Rejected(Reason.corrupt, "the JSON is not valid") from error
    elif media_type == "application/xml" and not text.lstrip().startswith("<"):
        raise Rejected(Reason.corrupt, "the XML does not start with a tag")
