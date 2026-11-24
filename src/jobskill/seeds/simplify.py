"""Parse SimplifyJobs listings.json (preferred over README parsing).

Schema from the sister repo's CONTRIBUTING.md: company_name, title, url, locations[],
active, is_visible, date_posted/date_updated (unix). Field names are read defensively.
"""
from __future__ import annotations

from jobskill.fetch.ats import strip_tracking
from jobskill.models import SeedEntry


def parse_listings_json(data: object, source: str) -> list[SeedEntry]:
    if not isinstance(data, list):
        raise ValueError("listings.json should be a JSON array")
    out: list[SeedEntry] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        company = (item.get("company_name") or "").strip()
        if not company:
            continue
        url = item.get("url")
        locations = item.get("locations") or []
        out.append(
            SeedEntry(
                company=company,
                title=item.get("title") or "",
                location=", ".join(locations) if isinstance(locations, list) else str(locations),
                apply_url=strip_tracking(url) if url else None,
                company_url=item.get("company_url"),
                source=source,
                active=item.get("active"),
            )
        )
    return out
