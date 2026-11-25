"""Progress and queue ordering for the labeler and `gold-status` (pure functions)."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime


def pass_postings(sample: list[dict], pass_no: int) -> list[dict]:
    return [r for r in sample if pass_no == 1 or r["relabel"]]


def queue_order(sample: list[dict], pass_no: int) -> list[dict]:
    """Pass 1: the re-label set first (its 5-day agreement clock starts as early as possible), then dev, then the
    rest of test. Pass 2: only the re-label set."""
    rows = pass_postings(sample, pass_no)
    rank = lambda r: (0 if r["relabel"] else 1 if r["split"] == "dev" else 2, r["track"], r["posting_id"])  # noqa: E731
    return sorted(rows, key=rank)


def progress(sample: list[dict], done: dict, pass_no: int) -> dict:
    """{(split, track): (done, total)} plus overall."""
    table: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    for r in pass_postings(sample, pass_no):
        cell = table[(r["split"], r["track"])]
        cell[1] += 1
        cell[0] += (r["posting_id"], pass_no) in done
    total = [sum(c[0] for c in table.values()), sum(c[1] for c in table.values())]
    return {"cells": {k: tuple(v) for k, v in sorted(table.items())}, "overall": tuple(total)}


def days_since(ts: str | None, now: datetime | None = None) -> float | None:
    if not ts:
        return None
    now = now or datetime.now(UTC)
    return (now - datetime.fromisoformat(ts)).total_seconds() / 86400
