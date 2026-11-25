"""Minimum years-of-experience extraction from posting text."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
          "eight": 8, "nine": 9, "ten": 10}
_NUM = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"
_RANGE = re.compile(rf"\b{_NUM}\s*(?:[-\u2013\u2014]|to)\s*{_NUM}\s*\+?\s*(?:years?|yrs?)\b", re.I)
_SINGLE = re.compile(rf"\b{_NUM}\s*\+?\s*(?:or\s+more\s+)?(?:years?|yrs?)\b", re.I)
_EXPERIENCE = re.compile(r"experienc", re.I)
MAX_PLAUSIBLE = 20


@dataclass
class YoeResult:
    min_yoe: int | None = None
    max_mention: int | None = None
    matches: list[int] = field(default_factory=list)


def _n(token: str) -> int:
    return int(token) if token.isdigit() else _WORDS[token.lower()]


def extract_yoe(text: str, window: int = 100) -> YoeResult:
    """Find 'N+ years', 'N-M years', 'minimum of N years', 'three years' ... near 'experience'.

    min_yoe is the LOWEST requirement mentioned (the entry bar); max_mention is the highest, kept
    for diagnostics (e.g. '2+ years Python, 5+ years leadership' -> min 2, max 5).
    """
    found: list[int] = []
    spans: list[tuple[int, int]] = []
    for m in _RANGE.finditer(text):
        spans.append(m.span())
        lo = _n(m.group(1))
        if _near_experience(text, m.start(), m.end(), window) and lo <= MAX_PLAUSIBLE:
            found.append(lo)
    for m in _SINGLE.finditer(text):
        if any(s <= m.start() < e for s, e in spans):
            continue
        n = _n(m.group(1))
        if n <= MAX_PLAUSIBLE and _near_experience(text, m.start(), m.end(), window):
            found.append(n)
    if not found:
        return YoeResult()
    return YoeResult(min(found), max(found), found)


def _near_experience(text: str, start: int, end: int, window: int) -> bool:
    return bool(_EXPERIENCE.search(text[max(0, start - window): end + window]))
