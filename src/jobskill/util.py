"""Small helpers with no third-party dependencies."""
from __future__ import annotations

import re

_COMPANY_SUFFIXES = {"inc", "llc", "corp", "corporation", "co", "ltd", "plc", "company"}


def slugify(name: str) -> str:
    """'Mass General Brigham' -> 'mass-general-brigham'."""
    s = re.sub(r"[^a-z0-9]+", "-", name.lower().replace("&", " and ")).strip("-")
    return s or "unnamed"


def normalize_name(name: str) -> str:
    """Loose company-name key for matching seed rows to our company list."""
    s = re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace("&", " and "))
    words = [w for w in s.split() if w]
    while words and words[-1] in _COMPANY_SUFFIXES:
        words.pop()
    return " ".join(words)


def unescape_stable(text: str, max_passes: int = 2) -> str:
    """html.unescape until the string stops changing (Greenhouse content is entity-escaped)."""
    import html

    for _ in range(max_passes):
        new = html.unescape(text)
        if new == text:
            break
        text = new
    return text
