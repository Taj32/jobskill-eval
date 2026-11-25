"""Lever Postings API (public). skip/limit paging; may intermittently return HTML."""
from __future__ import annotations

import json
from datetime import UTC, datetime

from jobskill.fetch.base import join_locations, json_validator
from jobskill.models import RawPosting

PAGE_SIZE = 100
MAX_PAGES = 50


def api_base(region: str | None) -> str:
    return "https://api.eu.lever.co" if region == "eu" else "https://api.lever.co"


def postings_url(site: str, region: str | None = None) -> str:
    return f"{api_base(region)}/v0/postings/{site}"


def _iso_from_ms(ms: object) -> str | None:
    if not isinstance(ms, (int, float)):
        return None
    return datetime.fromtimestamp(ms / 1000, tz=UTC).isoformat()


def _description_html(p: dict) -> str:
    parts: list[str] = []
    if p.get("description"):
        parts.append(p["description"])
    else:
        parts.append((p.get("opening") or "") + (p.get("descriptionBody") or ""))
    for lst in p.get("lists") or []:
        parts.append(f"<h3>{lst.get('text', '')}</h3><ul>{lst.get('content', '')}</ul>")
    if p.get("additional"):
        parts.append(p["additional"])
    return "\n".join(x for x in parts if x)


def parse_postings(site: str, items: list[dict]) -> list[RawPosting]:
    out: list[RawPosting] = []
    for p in items:
        native_id = str(p.get("id", "")).strip()
        if not native_id:
            continue
        cats = p.get("categories") or {}
        location = join_locations(cats.get("location"), *(cats.get("allLocations") or []))
        out.append(
            RawPosting(
                posting_id=f"lever:{site}:{native_id}",
                ats="lever",
                token=site,
                native_id=native_id,
                title=p.get("text") or "",
                location=location,
                url=p.get("hostedUrl"),
                posted_at=_iso_from_ms(p.get("createdAt")),
                description_html=_description_html(p) or None,
                description_plain=p.get("descriptionPlain"),
                extras={
                    "team": cats.get("team"),
                    "department": cats.get("department"),
                    "commitment": cats.get("commitment"),
                    "workplaceType": p.get("workplaceType"),
                    "salaryRange": p.get("salaryRange"),
                },
                raw_json=json.dumps(p, sort_keys=True),
            )
        )
    return out


def fetch_site(
    client, site: str, region: str | None = None, limit: int = PAGE_SIZE
) -> list[RawPosting] | None:
    """Page through all postings. None if the site does not exist (404 on first page)."""
    items: list[dict] = []
    seen: set[str] = set()
    for page in range(MAX_PAGES):
        res = client.get(
            postings_url(site, region),
            params={"mode": "json", "skip": page * limit, "limit": limit},
            validate=json_validator(list),
        )
        if res.status == 404:
            return None if page == 0 else _parse(site, items)
        batch = res.json()
        new = [p for p in batch if str(p.get("id")) not in seen]
        seen.update(str(p.get("id")) for p in new)
        items.extend(new)
        if len(batch) < limit or not new:  # short page, or API ignored skip (no progress)
            break
    return _parse(site, items)


def _parse(site: str, items: list[dict]) -> list[RawPosting]:
    return parse_postings(site, items)
