"""Load companies.yaml and merge resolved ATS tokens (data/reference/ats_tokens.yaml)."""
from __future__ import annotations

from pathlib import Path

import yaml

from jobskill.config import ConfigError, load_yaml
from jobskill.models import ATS_NAMES, Company, Resolution
from jobskill.util import slugify

VALID_TRACKS = {"A", "B", "C"}
DISCOVERED_PREFIX = "discovered from seed lists"
VALID_ATS = set(ATS_NAMES) | {"manual", "unresolved"}


def load_resolutions(path: Path) -> list[Resolution]:
    if not path.exists():
        return []
    data = load_yaml(path) or []
    return [Resolution(**r) for r in data]


def save_resolutions(path: Path, resolutions: list[Resolution]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [r.model_dump() for r in sorted(resolutions, key=lambda r: (r.company_id, r.ats))]
    path.write_text(yaml.safe_dump(rows, sort_keys=False, allow_unicode=True), encoding="utf-8")


def load_companies(
    companies_path: Path,
    tokens_path: Path | None = None,
    include_review: bool = False,
    disabled_ats: dict[str, str] | None = None,
) -> list[Company]:
    """Precedence: explicit ats in companies.yaml > accepted resolution > manual default for
    manual_types > unresolved. Review-status resolutions only count with include_review."""
    raw = load_yaml(companies_path)
    if not isinstance(raw, dict) or not isinstance(raw.get("companies"), list):
        raise ConfigError(f"{companies_path}: expected a mapping with a 'companies' list")
    manual_types = set(raw.get("manual_types") or [])
    resolutions = load_resolutions(tokens_path) if tokens_path else []
    usable: dict[str, Resolution] = {}

    def rank(r: Resolution) -> tuple[bool, bool]:  # accepted beats review; a real board beats manual
        return (r.status == "accepted", r.ats in ATS_NAMES)

    for r in resolutions:
        if r.ats in ATS_NAMES and not r.token:
            continue
        if r.ats not in ATS_NAMES and r.ats != "manual":
            continue
        if r.status != "accepted" and not include_review:
            continue
        cur = usable.get(r.company_id)
        if cur is None or rank(r) > rank(cur):
            usable[r.company_id] = r
    seen: set[str] = set()
    out: list[Company] = []
    for entry in raw["companies"]:
        entry = dict(entry)
        entry["company_id"] = entry.get("company_id") or slugify(entry["name"])
        if entry["company_id"] in seen:
            raise ConfigError(f"duplicate company_id {entry['company_id']!r}")
        seen.add(entry["company_id"])
        bad = set(entry.get("tracks", [])) - VALID_TRACKS
        if bad or not entry.get("tracks"):
            raise ConfigError(f"{entry['name']}: tracks must be a non-empty subset of A/B/C")
        if entry.get("ats") and entry["ats"] not in VALID_ATS:
            raise ConfigError(f"{entry['name']}: unknown ats {entry['ats']!r}")
        company = Company(**entry)
        if entry.get("ats"):
            pass  # explicit override wins
        elif company.company_id in usable:
            r = usable[company.company_id]
            company.ats, company.token, company.region = r.ats, r.token, r.region
        elif company.employer_type in manual_types:
            company.ats = "manual"
        else:
            company.ats = "unresolved"
        reason = (disabled_ats or {}).get(company.ats)
        if reason:  # e.g. Ashby: board known, API off-limits -> manual ingest
            note = f"{company.ats} board {company.token!r}: {reason}"
            company.notes = f"{company.notes} {note}".strip()
            company.ats, company.token, company.region = "manual", None, None
        out.append(company)
    return out


def track_summary(companies: list[Company]) -> dict[str, dict[str, int]]:
    """Per track: total, with_token, manual, unresolved (S1 acceptance counts)."""
    summary: dict[str, dict[str, int]] = {}
    for t in sorted(VALID_TRACKS):
        group = [c for c in companies if t in c.tracks]
        summary[t] = {
            "total": len(group),
            "with_token": sum(1 for c in group if c.ats in ATS_NAMES and c.token),
            "manual": sum(1 for c in group if c.ats == "manual"),
            "unresolved": sum(1 for c in group if c.ats == "unresolved"),
        }
    return summary


def is_discovered(company: Company) -> bool:
    return company.notes.startswith(DISCOVERED_PREFIX)


def save_discovered(path: Path, companies: list[Company]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [c.model_dump() for c in companies]
    path.write_text(yaml.safe_dump(rows, sort_keys=False, allow_unicode=True), encoding="utf-8")


def load_discovered(path: Path, curated: list[Company]) -> list[Company]:
    """Discovered boards, minus anything that collides with a curated company id or board."""
    if not path.exists():
        return []
    taken_ids = {c.company_id for c in curated}
    taken_boards = {(c.ats, (c.token or "").lower()) for c in curated if c.token}
    out: list[Company] = []
    for row in load_yaml(path) or []:
        c = Company(**row)
        if c.company_id in taken_ids or (c.ats, (c.token or "").lower()) in taken_boards:
            continue
        out.append(c)
    return out
