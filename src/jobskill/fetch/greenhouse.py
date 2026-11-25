"""Greenhouse Job Board API (public). Whole board per call; no date filter or paging."""
from __future__ import annotations

import json

from jobskill.fetch.base import join_locations, json_validator
from jobskill.models import RawPosting
from jobskill.util import unescape_stable

BASE = "https://boards-api.greenhouse.io/v1/boards"


def jobs_url(token: str) -> str:
    return f"{BASE}/{token}/jobs"


def board_url(token: str) -> str:
    return f"{BASE}/{token}"


def parse_jobs(token: str, payload: dict) -> list[RawPosting]:
    out: list[RawPosting] = []
    for job in payload.get("jobs", []):
        native_id = str(job.get("id", "")).strip()
        if not native_id:
            continue
        location = job.get("location")
        # `location.name` is sometimes just "Hybrid"/"Remote"; the offices carry the real city
        office_locs = [o.get("location") or o.get("name") for o in job.get("offices") or []]
        out.append(
            RawPosting(
                posting_id=f"greenhouse:{token}:{native_id}",
                ats="greenhouse",
                token=token,
                native_id=native_id,
                title=job.get("title") or "",
                location=join_locations(
                    location.get("name") if isinstance(location, dict) else None, *office_locs),
                url=job.get("absolute_url"),
                posted_at=job.get("first_published"),
                updated_at=job.get("updated_at"),
                # `content` is entity-escaped HTML: unescape before any parsing.
                description_html=unescape_stable(job["content"]) if job.get("content") else None,
                extras={
                    "departments": [d.get("name") for d in job.get("departments") or []],
                    "offices": [o.get("name") for o in job.get("offices") or []],
                    "requisition_id": job.get("requisition_id"),
                },
                raw_json=json.dumps(job, sort_keys=True),
            )
        )
    return out


def fetch_board(client, token: str, region: str | None = None) -> list[RawPosting] | None:
    """Return postings, or None if the board token does not exist (404)."""
    if region == "eu":
        raise NotImplementedError("Greenhouse EU boards are not supported; mark the company manual")
    res = client.get(
        jobs_url(token), params={"content": "true"}, validate=json_validator(dict, "jobs")
    )
    if res.status == 404:
        return None
    return parse_jobs(token, res.json())
