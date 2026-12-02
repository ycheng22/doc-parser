"""Block personal information from entering the public repo.

Usage: check_public.py [FILES...] [--all]
Also runs on commit messages, as a commit-msg hook.
Prints "path:line: category" and never the matched text. Exit 0 when clean, 1 when not.
"""

import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pikepdf
import pypdfium2
from PIL import Image

HOME_PATH = re.compile(r"[\\/]+(?:Users|home)[\\/]+[^\\/\s<>]+", re.IGNORECASE)
EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
EMAIL_DOMAINS = {"example.com", "users.noreply.github.com"}
EMAIL_ADDRESSES = {"noreply@anthropic.com"}
UTF16 = ((b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"))
OK_AUTHORS = {"", "doc-parser"}
PRIVATE_WORDS = Path(
    os.environ.get("DOCPARSER_PRIVATE_WORDS") or Path.home() / ".docparser" / "private_words.txt"
)
PDF_KEYS = ("/Author", "/Creator", "/LastModifiedBy")
XML_AUTHOR = re.compile(r"<(?:dc:creator|cp:lastModifiedBy)[^>]*>([^<]*)<")


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", check=False)
    return done.stdout


def private_pattern() -> re.Pattern[str] | None:
    if not PRIVATE_WORDS.is_file():
        print("warning: no private word list found", file=sys.stderr)
        return None
    lines = PRIVATE_WORDS.read_text(encoding="utf-8").splitlines()
    words = [w.strip() for w in lines if w.strip() and not w.startswith("#")]
    if not words:
        return None
    return re.compile(
        r"(?<![A-Za-z0-9])(?:" + "|".join(map(re.escape, words)) + r")(?![A-Za-z0-9])", re.IGNORECASE
    )


def scan_text(
    text: str, private: re.Pattern[str] | None, *, emails_allowed: bool = False
) -> list[tuple[int, str]]:
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        if HOME_PATH.search(line):
            found.append((number, "home-folder path"))
        for match in [] if emails_allowed else EMAIL.finditer(line):
            if match[1].lower() not in EMAIL_DOMAINS and match[0].lower() not in EMAIL_ADDRESSES:
                found.append((number, "email address"))
        if private and private.search(line):
            found.append((number, "private word"))
    return found


def metadata_problems(path: Path) -> list[str]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        with pikepdf.open(path) as pdf:
            bad = [k for k in PDF_KEYS if str(pdf.docinfo.get(k, "")) not in OK_AUTHORS]
            if "/Metadata" in pdf.Root:
                bad.append("XMP")
        return ["PDF author metadata"] if bad else []
    if suffix in {".docx", ".xlsx"}:
        with zipfile.ZipFile(path) as z:
            if "docProps/core.xml" not in z.namelist():
                return []
            names = XML_AUTHOR.findall(z.read("docProps/core.xml").decode("utf-8"))
        return ["Office author metadata"] if any(n.strip() not in OK_AUTHORS for n in names) else []
    if suffix in {".jpg", ".jpeg", ".png"}:
        with Image.open(path) as image:
            found = ["image EXIF"] if len(image.getexif()) else []
            return found + (["image text metadata"] if getattr(image, "text", None) else [])
    return []


def readable(path: Path) -> str:
    """Every piece of text a reader of this file could find."""
    suffix, data = path.suffix.lower(), path.read_bytes()
    if suffix == ".pdf":
        pdf = pypdfium2.PdfDocument(data)
        return "\n".join(page.get_textpage().get_text_bounded() for page in pdf)
    if suffix in {".docx", ".xlsx"}:
        with zipfile.ZipFile(path) as z:
            parts = [z.read(n).decode("utf-8", errors="replace") for n in z.namelist() if n.endswith(".xml")]
        return "\n".join(re.sub(r"<[^>]+>", "\n", p) for p in parts)
    for bom, encoding in UTF16:
        if data.startswith(bom):
            return data.decode(encoding, errors="replace")
    return "" if b"\0" in data[:8192] else data.decode("utf-8", errors="replace")


def check_file(path: Path, private: re.Pattern[str] | None) -> list[str]:
    found = [f"{path}:0: private word in file name"] if private and private.search(path.as_posix()) else []
    try:
        found += [f"{path}:0: {p}" for p in metadata_problems(path)]
    except Exception as error:  # an unreadable file must not pass silently
        found.append(f"{path}:0: metadata unreadable ({type(error).__name__})")
    third_party = path.parent.name == "fonts" and path.name.endswith("-OFL.txt")  # authors' notices, verbatim
    found += [
        f"{path}:{n}: {category}"
        for n, category in scan_text(readable(path), private, emails_allowed=third_party)
    ]
    return found


def main(argv: list[str]) -> int:
    names = [a for a in argv if not a.startswith("--")]
    if "--all" in argv:
        names += git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    private = private_pattern()
    found = []
    for name in dict.fromkeys(n for n in names if n):
        if Path(name).is_file():
            found += check_file(Path(name), private)
    email = git("config", "user.email").strip()
    if not os.environ.get("CI") and not email.endswith("@users.noreply.github.com"):
        found.append("git:0: commit email is not the GitHub no-reply address")
    print("\n".join(found) or "clean")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
