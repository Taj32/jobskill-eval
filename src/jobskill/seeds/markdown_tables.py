"""Parse job-list README tables (speedyapply format; best-effort for Simplify READMEs).

Handles markdown pipe tables whose cells contain inline HTML (<a href>, <strong>, <img>) or
markdown links, '↳' continuation rows, and 🔒 closed rows. Columns are found from the header
row, never by position. Verified format: speedyapply (2026-11-23). Simplify README raw markup
is UNVERIFIED: prefer seeds/simplify.py (listings.json).
"""
from __future__ import annotations

import re
import warnings

from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning

from jobskill.fetch.ats import strip_tracking
from jobskill.models import SeedEntry

_MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_SEPARATOR = re.compile(r"^:?-{2,}:?$")
_COMPANY_KEYS = ("company",)
_TITLE_KEYS = ("position", "role", "title")
_LOCATION_KEYS = ("location",)
_APPLY_KEYS = ("posting", "application", "apply", "link")


def _split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _cell(cell: str) -> tuple[str, list[str]]:
    """Return (visible text, [urls]) for one table cell."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", MarkupResemblesLocatorWarning)
        soup = BeautifulSoup(cell, "html.parser")
    urls = [a["href"] for a in soup.find_all("a", href=True)]
    text = soup.get_text(" ", strip=True)
    urls += [u for _, u in _MD_LINK.findall(text)]
    text = _MD_LINK.sub(lambda m: m.group(1), text)
    text = re.sub(r"[*_`]+", "", text).strip()
    return text, urls


def _clean_company(name: str) -> str:
    name = name.strip()
    while name and not name[0].isalnum():
        name = name[1:]
    while name and not (name[-1].isalnum() or name[-1] in ".)&+"):
        name = name[:-1]
    return name.strip()


def _find(header: list[str], keys: tuple[str, ...]) -> int | None:
    for i, h in enumerate(header):
        if any(k in h for k in keys):
            return i
    return None


def parse_markdown_tables(text: str, source: str) -> list[SeedEntry]:
    entries: list[SeedEntry] = []
    cols: dict[str, int | None] | None = None
    prev_company, prev_company_url = "", None
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = _split_row(line)
        low = [re.sub(r"[^a-z ]", "", _cell(c)[0].lower()).strip() for c in cells]
        if _find(low, _COMPANY_KEYS) is not None and _find(low, _TITLE_KEYS) is not None:
            cols = {
                "company": _find(low, _COMPANY_KEYS),
                "title": _find(low, _TITLE_KEYS),
                "location": _find(low, _LOCATION_KEYS),
                "apply": _find(low, _APPLY_KEYS),
            }
            prev_company, prev_company_url = "", None
            continue
        if cols is None or all(_SEPARATOR.match(c) for c in cells if c):
            continue

        def get(key: str) -> str:
            i = cols[key]  # type: ignore[index]
            return cells[i] if i is not None and i < len(cells) else ""

        company_text, company_urls = _cell(get("company"))
        if company_text in {"↳", ""} and prev_company:
            company, company_url = prev_company, prev_company_url
        else:
            company = _clean_company(company_text)
            company_url = company_urls[0] if company_urls else None
        if not company:
            continue
        prev_company, prev_company_url = company, company_url
        apply_raw = get("apply")
        _, apply_urls = _cell(apply_raw)
        entries.append(
            SeedEntry(
                company=company,
                title=_cell(get("title"))[0],
                location=_cell(get("location"))[0],
                apply_url=strip_tracking(apply_urls[0]) if apply_urls else None,
                company_url=company_url,
                source=source,
                active=False if "🔒" in apply_raw else True,
            )
        )
    return entries
