"""Manual-ingest loader: one posting per file in data/manual/*.md with YAML front matter.

    ---
    company: Mass General Brigham
    title: Data Analyst I
    location: Boston, MA
    url: https://example.org/job/123
    date_seen: 2026-11-20
    employer_type: health_system      # big_tech healthtech health_system payer pharma ai_startup bank other
    track: B                          # optional: pin the track instead of letting titles decide
    format: text                      # optional: text (default) or html
    ---
    ...paste the posting text here...

Files whose name starts with "_" (the template) are ignored.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path

import yaml

from jobskill.models import RawPosting
from jobskill.util import slugify

REQUIRED = ("company", "title", "location", "url", "date_seen", "employer_type")
EMPLOYER_TYPES = {"big_tech", "healthtech", "health_system", "payer", "pharma", "ai_startup", "bank", "other"}
MIN_BODY_CHARS = 200


class ManualFileError(ValueError):
    def __init__(self, problems: dict[str, list[str]]) -> None:
        self.problems = problems
        lines = [f"{name}: " + "; ".join(p) for name, p in problems.items()]
        super().__init__("manual files have problems:\n  - " + "\n  - ".join(lines))


def parse_manual_text(text: str) -> tuple[dict, str, list[str]]:
    """Return (front_matter, body, problems)."""
    problems: list[str] = []
    text = text.lstrip("\ufeff")
    if not text.startswith("---"):
        return {}, text, ["missing front matter (file must start with ---)"]
    parts = text.split("\n---", 1)
    if len(parts) < 2:
        return {}, "", ["front matter is not closed with ---"]
    try:
        fm = yaml.safe_load(parts[0][3:]) or {}
    except yaml.YAMLError as exc:
        return {}, "", [f"front matter is not valid YAML: {exc}"]
    if not isinstance(fm, dict):
        return {}, "", ["front matter must be key: value pairs"]
    body = parts[1].lstrip("-").strip("\n").strip()
    for key in REQUIRED:
        if fm.get(key) in (None, ""):
            problems.append(f"missing '{key}'")
    if fm.get("employer_type") and fm["employer_type"] not in EMPLOYER_TYPES:
        problems.append(f"employer_type {fm['employer_type']!r} not in {sorted(EMPLOYER_TYPES)}")
    if fm.get("track") not in (None, "A", "B", "C"):
        problems.append("track must be A, B or C")
    if fm.get("format", "text") not in ("text", "html"):
        problems.append("format must be text or html")
    if len(body) < MIN_BODY_CHARS:
        problems.append(f"posting text is only {len(body)} chars (paste the full description)")
    if fm.get("date_seen") not in (None, ""):
        d = fm["date_seen"]
        if not isinstance(d, (date, datetime)):
            try:
                date.fromisoformat(str(d))
            except ValueError:
                problems.append(f"date_seen {d!r} is not YYYY-MM-DD")
    return fm, body, problems


def to_raw_posting(fm: dict, body: str) -> RawPosting:
    company_slug = slugify(str(fm["company"]))
    native_id = hashlib.sha1(str(fm["url"]).encode("utf-8")).hexdigest()[:12]
    seen = fm["date_seen"]
    seen_iso = seen.isoformat() if isinstance(seen, (date, datetime)) else str(seen)
    is_html = fm.get("format") == "html"
    return RawPosting(
        posting_id=f"manual:{company_slug}:{native_id}",
        ats="manual", token=company_slug, native_id=native_id,
        title=str(fm["title"]).strip(), location=str(fm["location"]).strip(),
        url=str(fm["url"]).strip(), posted_at=seen_iso,
        description_html=body if is_html else None,
        description_plain=None if is_html else body,
        extras={"employer_type": fm["employer_type"], "track": fm.get("track")},
        raw_json=json.dumps({"front_matter": {k: str(v) for k, v in fm.items()}, "body": body},
                            sort_keys=True),
    )


def load_manual_dir(directory: Path) -> list[tuple[RawPosting, dict]]:
    """Parse every manual file; raise ManualFileError listing ALL problems at once."""
    results: list[tuple[RawPosting, dict]] = []
    problems: dict[str, list[str]] = {}
    seen_urls: dict[str, str] = {}
    for f in sorted(Path(directory).glob("*.md")):
        if f.name.startswith("_"):
            continue
        fm, body, probs = parse_manual_text(f.read_text(encoding="utf-8"))
        if not probs and str(fm["url"]) in seen_urls:
            probs.append(f"duplicate url (also in {seen_urls[str(fm['url'])]})")
        if probs:
            problems[f.name] = probs
            continue
        seen_urls[str(fm["url"])] = f.name
        results.append((to_raw_posting(fm, body), fm))
    if problems:
        raise ManualFileError(problems)
    return results
