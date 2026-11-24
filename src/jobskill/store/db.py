"""DuckDB access: connect, init, and the S1 write paths."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from jobskill.models import Company, RawPosting, TruthEntry
from jobskill.store.schema import SCHEMA_STATEMENTS


def connect(path: Path | str = ":memory:") -> duckdb.DuckDBPyConnection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(str(path))
    init_db(conn)
    return conn


def init_db(conn: duckdb.DuckDBPyConnection) -> None:
    for stmt in SCHEMA_STATEMENTS:
        conn.execute(stmt)


def upsert_companies(conn: duckdb.DuckDBPyConnection, companies: list[Company]) -> int:
    for c in companies:
        conn.execute(
            "INSERT OR REPLACE INTO companies VALUES (?,?,?,?,?,?,?,?,?)",
            [c.company_id, c.name, c.ats, c.token, c.region, c.employer_type, c.is_target,
             json.dumps(c.tracks), c.notes],
        )
    return len(companies)


def insert_raw_postings(
    conn: duckdb.DuckDBPyConnection,
    company_id: str,
    snapshot_date: str,
    postings: list[RawPosting],
    fetched_at: datetime | None = None,
) -> int:
    fetched_at = fetched_at or datetime.now(UTC).replace(tzinfo=None)
    for p in postings:
        conn.execute(
            "INSERT OR REPLACE INTO postings_raw VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [p.posting_id, snapshot_date, company_id, p.ats, fetched_at, p.raw_json, p.title,
             p.location, p.url, p.posted_at, p.updated_at, p.description_html, p.description_plain],
        )
    return len(postings)


def log_fetch(
    conn: duckdb.DuckDBPyConnection,
    company: Company,
    snapshot_date: str,
    status: str,
    n_postings: int = 0,
    message: str = "",
) -> None:
    conn.execute(
        "INSERT INTO fetch_log VALUES (?,?,?,?,?,?,?,?)",
        [company.company_id, company.ats, company.token, snapshot_date,
         datetime.now(UTC).replace(tzinfo=None), status, n_postings, message],
    )


def load_truth_table(conn: duckdb.DuckDBPyConnection, entries: list[TruthEntry]) -> int:
    for e in entries:
        conn.execute(
            "INSERT OR REPLACE INTO truth VALUES (?,?,?,?)",
            [e.canonical, e.have, e.evidence, e.verified],
        )
    return len(entries)


def postings_per_track(conn: duckdb.DuckDBPyConnection, snapshot_date: str) -> dict[str, int]:
    """Raw posting counts per track for a snapshot (a company in several tracks counts in each)."""
    rows = conn.execute(
        """SELECT c.tracks, COUNT(*) FROM postings_raw p JOIN companies c USING (company_id)
           WHERE p.snapshot_date = ? GROUP BY c.tracks""",
        [snapshot_date],
    ).fetchall()
    out: dict[str, int] = {}
    for tracks_json, n in rows:
        for t in json.loads(tracks_json):
            out[t] = out.get(t, 0) + n
    return out
