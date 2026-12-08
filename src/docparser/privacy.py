"""The private word list: words (company, people, places) that must never enter the public repo.

The list lives outside the repo, at env DOCPARSER_PRIVATE_WORDS or ~/.docparser/private_words.txt, one word or phrase
per line, # for comments. A missing list is a warning (expected in CI). Words match whole and case-insensitive. Callers
learn whether text matches, never which word: nothing here prints or returns a word from the list.
"""

import os
import re
import sys
from functools import cache
from pathlib import Path


def words_file() -> Path:
    return Path(os.environ.get("DOCPARSER_PRIVATE_WORDS") or Path.home() / ".docparser" / "private_words.txt")


@cache
def _pattern(path: Path) -> re.Pattern[str] | None:
    if not path.is_file():
        print("warning: no private word list found", file=sys.stderr)
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    words = [w.strip() for w in lines if w.strip() and not w.startswith("#")]
    if not words:
        return None
    return re.compile(
        r"(?<![A-Za-z0-9])(?:" + "|".join(map(re.escape, words)) + r")(?![A-Za-z0-9])", re.IGNORECASE
    )


def private_pattern() -> re.Pattern[str] | None:
    """The list as one pattern; None when there is no list or it is empty."""
    return _pattern(words_file())


def has_private(text: str) -> bool:
    """Whether text holds a word from the list. False when there is no list."""
    pattern = private_pattern()
    return bool(pattern and pattern.search(text))
