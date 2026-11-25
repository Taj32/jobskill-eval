"""Strip personal data from posting text: emails, phone numbers, profile URLs, recruiter names.

Names are only caught on labelled lines ("Recruiter: Jane Doe"); free-floating names are not
detected without NER, which is a documented limitation (see README / data statement).
"""
from __future__ import annotations

import re

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# Phones need separators or parentheses, so salaries ($120,000), dates and IDs are left alone.
PHONE = re.compile(
    r"(?<![\w$.])(?:\+?1[\s.-])?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?![\w])"
)
PROFILE_URL = re.compile(r"https?://(?:[\w-]+\.)?(?:linkedin\.com/(?:in|pub)/|twitter\.com/|x\.com/)[^\s)>\]]+", re.I)
RECRUITER_LINE = re.compile(
    r"^(?P<label>[ \t]*(?:your\s+)?(?:recruiter|recruiting\s+contact|talent\s+acquisition"
    r"(?:\s+(?:partner|specialist|contact))?|talent\s+partner|sourcer|hiring\s+manager|contact)"
    r"\s*[:\-\u2013][ \t]*)(?P<rest>.+)$",
    re.I | re.M,
)
_NAME_LIKE = re.compile(r"[A-Z][a-z]+(?:[ \t]+[A-Z][a-z'\-]+)+")


def strip_pii(text: str) -> tuple[str, dict[str, int]]:
    """Return (cleaned text, counts per kind)."""
    counts = {"name": 0, "email": 0, "profile_url": 0, "phone": 0}

    def _recruiter(m: re.Match) -> str:
        rest = m.group("rest")
        if _NAME_LIKE.search(rest) or "@" in rest:
            counts["name"] += 1
            return m.group("label") + "[name]"
        return m.group(0)

    text = RECRUITER_LINE.sub(_recruiter, text)
    for kind, pattern, token in (
        ("email", EMAIL, "[email]"),
        ("profile_url", PROFILE_URL, "[profile url]"),
        ("phone", PHONE, "[phone]"),
    ):
        text, n = pattern.subn(token, text)
        counts[kind] += n
    return text, {k: v for k, v in counts.items() if v}
