"""Ashby public Job Posting API. Fields are omitted (not null) when missing."""
from __future__ import annotations

import hashlib
import json
import re

from jobskill.fetch.base import json_validator
from jobskill.models import RawPosting

BASE = "https://api.ashbyhq.com/posting-api/job-board"
_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def board_url(name: str) -> str:
    return f"{BASE}/{name}"


def native_id_from_url(job_url: str | None) -> str | None:
    """Ashby documents no job id; the UUID in jobUrl is the stable key."""
    if not job_url:
        return None
    m = _UUID_RE.search(job_url)
    return m.group(0).lower() if m else hashlib.sha1(job_url.encode()).hexdigest()[:16]


def parse_jobs(name: str, payload: dict, include_unlisted: bool = False) -> tuple[list[RawPosting], int]:
    """Return (postings, n_unlisted_skipped). isListed=false means direct-link-only."""
    out: list[RawPosting] = []
    skipped = 0
    for job in payload.get("jobs", []):
        if job.get("isListed") is False and not include_unlisted:
            skipped += 1
            continue
        job_url = job.get("jobUrl")
        native_id = native_id_from_url(job_url)
        if not native_id:
            continue
        out.append(
            RawPosting(
                posting_id=f"ashby:{name}:{native_id}",
                ats="ashby",
                token=name,
                native_id=native_id,
                title=job.get("title") or "",
                location=job.get("location"),
                url=job_url,
                posted_at=job.get("publishedAt"),
                description_html=job.get("descriptionHtml"),
                description_plain=job.get("descriptionPlain"),
                extras={
                    "department": job.get("department"),
                    "team": job.get("team"),
                    "employmentType": job.get("employmentType"),
                    # isRemote is true for Remote AND Hybrid; workplaceType is the real signal.
                    "workplaceType": job.get("workplaceType"),
                    "isListed": job.get("isListed"),
                    "compensation": job.get("compensation"),
                },
                raw_json=json.dumps(job, sort_keys=True),
            )
        )
    return out, skipped


def fetch_board(
    client, name: str, region: str | None = None, include_unlisted: bool = False
) -> list[RawPosting] | None:
    res = client.get(
        board_url(name),
        params={"includeCompensation": "true"},
        validate=json_validator(dict, "jobs"),
    )
    if res.status == 404:
        return None
    postings, _ = parse_jobs(name, res.json(), include_unlisted=include_unlisted)
    return postings


