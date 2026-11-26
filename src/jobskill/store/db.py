"""DuckDB access: connect, init, and the S1 write paths."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from jobskill.models import Company, RawPosting, TruthEntry
from jobskill.process.pipeline import ProcessedPosting, RawRow
from jobskill.store.schema import ADDED_COLUMNS, SCHEMA_STATEMENTS


def connect(path: Path | str = ":memory:") -> duckdb.DuckDBPyConnection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(str(path))
    init_db(conn)
    return conn


def _migrate_postings(conn: duckdb.DuckDBPyConnection) -> None:
    """S1 created `postings` with a different shape and never wrote to it. Recreate it for S2,
    but refuse if it somehow holds rows."""
    cols = {r[0] for r in conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'postings'"
    ).fetchall()}
    if cols and "stage_dropped" not in cols:
        if conn.execute("SELECT COUNT(*) FROM postings").fetchone()[0]:
            raise RuntimeError("postings has rows in the old S1 format; refusing to drop it")
        conn.execute("DROP VIEW IF EXISTS postings_kept")
        conn.execute("DROP TABLE postings")


def _add_missing_columns(conn: duckdb.DuckDBPyConnection) -> None:
    for table, cols in ADDED_COLUMNS.items():
        have = {r[0] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?", [table]).fetchall()}
        for col, ctype in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ctype}")


def init_db(conn: duckdb.DuckDBPyConnection) -> None:
    _migrate_postings(conn)
    for stmt in SCHEMA_STATEMENTS:
        conn.execute(stmt)
    _add_missing_columns(conn)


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
    rows = [
        [p.posting_id, snapshot_date, company_id, p.ats, fetched_at, p.raw_json, p.title,
         p.location, p.url, p.posted_at, p.updated_at, p.description_html, p.description_plain]
        for p in postings
    ]
    if rows:
        conn.executemany("INSERT OR REPLACE INTO postings_raw VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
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


def load_raw_for_process(conn: duckdb.DuckDBPyConnection, snapshot_date: str) -> list[RawRow]:
    """All raw postings of a snapshot joined to their company (fetched and manual alike)."""
    rows = conn.execute(
        """SELECT p.posting_id, p.company_id, c.name, c.employer_type, p.source, p.title,
                  p.location, p.url, p.posted_at, p.updated_at, p.description_html,
                  p.description_plain, p.raw_json
           FROM postings_raw p JOIN companies c ON c.company_id = p.company_id
           WHERE p.snapshot_date = ?""",
        [snapshot_date],
    ).fetchall()
    out: list[RawRow] = []
    for (pid, cid, cname, etype, source, title, loc, url, posted, updated, html_, plain, raw) in rows:
        forced = None
        if source == "manual":
            try:
                forced = json.loads(raw).get("front_matter", {}).get("track") or None
            except (ValueError, AttributeError):
                forced = None
        out.append(RawRow(
            posting_id=pid, company_id=cid, company_name=cname or "", employer_type=etype or "other",
            source=source, title=title or "", location=loc, url=url, posted_at=posted,
            updated_at=updated, description_html=html_, description_plain=plain, forced_track=forced,
        ))
    return out


_POSTING_COLS = (
    "posting_id", "track", "snapshot_date", "company_id", "source", "title", "title_norm",
    "location", "geo_bucket", "url", "posted_at", "updated_at", "text_clean", "min_yoe",
    "yoe_max_mention", "early_career_signal", "stratum", "healthcare_flag", "n_locations",
    "locations_all", "stage_dropped", "drop_reason", "pii_stripped",
)


def replace_postings(
    conn: duckdb.DuckDBPyConnection, snapshot_date: str, postings: list[ProcessedPosting]
) -> int:
    """Full recompute for a snapshot: delete its rows, insert the new ones."""
    conn.execute("DELETE FROM postings WHERE snapshot_date = ?", [snapshot_date])
    sql = f"INSERT INTO postings ({', '.join(_POSTING_COLS)}) VALUES ({', '.join('?' * len(_POSTING_COLS))})"
    conn.executemany(sql, [[getattr(p, c) for c in _POSTING_COLS] for p in postings])
    return len(postings)


def load_postings_for_funnel(conn: duckdb.DuckDBPyConnection, snapshot_date: str) -> list[dict]:
    cols = ("track", "source", "stage_dropped", "drop_reason", "stratum", "geo_bucket",
            "healthcare_flag", "location", "title", "company_id", "min_yoe", "early_career_signal")
    rows = conn.execute(
        f"SELECT {', '.join(cols)} FROM postings WHERE snapshot_date = ?", [snapshot_date]
    ).fetchall()
    return [dict(zip(cols, r, strict=True)) for r in rows]


# ---------------- S3: dictionary, postings selection, extraction store, gap inputs ----------------
def load_dictionary_tables(conn: duckdb.DuckDBPyConnection, dictionary) -> dict[str, int]:
    """(Re)load canonical_skills + aliases from the YAML dictionary; returns canonical -> skill_id."""
    conn.execute("DELETE FROM aliases")
    conn.execute("DELETE FROM canonical_skills")
    ids = {c: i for i, c in enumerate(dictionary.entries, 1)}
    conn.executemany(
        "INSERT INTO canonical_skills VALUES (?,?,?,?,?,?)",
        [[ids[c], c, e.category, ids.get(e.parent) if e.parent else None, None, None]
         for c, e in dictionary.entries.items()])
    conn.executemany("INSERT INTO aliases VALUES (?,?)",
                     [[alias, ids[canon]] for alias, canon in dictionary.alias_map.items()])
    return ids


def select_postings(
    conn: duckdb.DuckDBPyConnection, snapshot_date: str, strata: list[str],
    tracks: list[str] | None = None, limit: int | None = None,
):
    """Distinct kept postings (any track) in the given strata, with the tracks they belong to."""
    from jobskill.extract.run import PostingInput

    marks = ", ".join("?" * len(strata))
    rows = conn.execute(
        f"""SELECT posting_id, track, title, text_clean FROM postings_kept
            WHERE snapshot_date = ? AND stratum IN ({marks}) AND text_clean IS NOT NULL
            ORDER BY posting_id""", [snapshot_date, *strata]).fetchall()
    grouped: dict[str, PostingInput] = {}
    for pid, track, title, text in rows:
        if tracks and track not in tracks:
            continue
        p = grouped.setdefault(pid, PostingInput(pid, title or "", text or "", []))
        p.tracks.append(track)
    out = list(grouped.values())
    if limit and limit < len(out):  # evenly spaced, not the first N (those are all from one company)
        step = len(out) / limit
        out = [out[int(i * step)] for i in range(limit)]
    return out


class DuckStore:
    """ExtractionStore backed by DuckDB."""

    def __init__(self, conn: duckdb.DuckDBPyConnection, skill_ids: dict[str, int] | None = None) -> None:
        self.conn, self.skill_ids = conn, skill_ids or {}

    def done_ids(self, extractor: str, model: str, prompt_version: str) -> set[str]:
        rows = self.conn.execute(
            "SELECT posting_id FROM extractions WHERE extractor=? AND model=? AND prompt_version=? "
            "AND status='ok'", [extractor, model, prompt_version]).fetchall()
        return {r[0] for r in rows}

    def tokens_today(self, model: str) -> int:
        # created_at is stored as naive UTC, so compare against the UTC date (not DuckDB's local date).
        # Groq's own day boundary is not documented here; this is a conservative approximation.
        today = datetime.now(UTC).date()
        row = self.conn.execute(
            "SELECT COALESCE(SUM(prompt_tokens - COALESCE(cached_tokens, 0) + completion_tokens), 0) "
            "FROM extractions WHERE model=? AND CAST(created_at AS DATE) = ?", [model, today]).fetchone()
        return int(row[0])

    def observed_tokens(self, model: str, prompt_version: str) -> tuple[int, float, float] | None:
        """(n, avg tokens counted against limits per input, avg output tokens) from real runs."""
        n, a_in, a_out = self.conn.execute(
            """SELECT COUNT(*), AVG(prompt_tokens - COALESCE(cached_tokens, 0)), AVG(completion_tokens)
               FROM extractions WHERE extractor='e2' AND model=? AND prompt_version=? AND status='ok'""",
            [model, prompt_version]).fetchone()
        return (int(n), float(a_in), float(a_out)) if n and n >= 3 else None

    def save(self, run_id, extractor, model, prompt_version, row, mentions) -> None:
        now = datetime.now(UTC).replace(tzinfo=None)
        r = {"title_normalized": None, "seniority": None, "min_yoe": None, "max_yoe": None,
             "degree_req": None, "sponsorship_note": None, "prompt_tokens": 0, "completion_tokens": 0,
             "cached_tokens": 0, "latency_s": 0.0, "strict_used": None, "truncated": None, "problems": None,
             "raw_response": None, **row}
        self.conn.execute(
            "INSERT OR REPLACE INTO extractions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [r["posting_id"], extractor, model, prompt_version, run_id, r["status"], r["title_normalized"],
             r["seniority"], r["min_yoe"], r["max_yoe"], r["degree_req"], r["sponsorship_note"],
             r["prompt_tokens"], r["completion_tokens"], r["cached_tokens"], r["latency_s"], r["strict_used"],
             r["truncated"],
             r["problems"], r["raw_response"], now])
        if mentions:
            self.conn.executemany(
                """INSERT INTO skill_mentions (posting_id, extractor, run_id, surface, skill_id, requirement,
                   evidence_quote, evidence_ok, canonical, category, canonical_guess, reject_reason)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                [[r["posting_id"], extractor, run_id, m.surface, self.skill_ids.get(m.canonical or ""),
                  m.requirement, m.evidence_quote, m.evidence_ok, m.canonical, m.category,
                  m.canonical_guess, m.reject_reason] for m in mentions])

    def save_run(self, summary, config: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO eval_runs VALUES (?,?,?,?,?,?,?,?,?,?)",
            [summary.run_id, summary.extractor, summary.model, summary.prompt_version, summary.split,
             json.dumps(config), json.dumps(summary.metrics()), summary.cost_usd, summary.latency_s,
             datetime.now(UTC).replace(tzinfo=None)])


def pick_extraction_version(conn: duckdb.DuckDBPyConnection, extractor: str) -> tuple[str, str] | None:
    """(model, prompt_version) with the most successful extractions for this extractor."""
    row = conn.execute(
        """SELECT model, prompt_version, COUNT(*) n FROM extractions WHERE extractor=? AND status='ok'
           GROUP BY 1, 2 ORDER BY n DESC, MAX(created_at) DESC LIMIT 1""", [extractor]).fetchone()
    return (row[0], row[1]) if row else None


def load_gap_inputs(conn: duckdb.DuckDBPyConnection, snapshot_date: str, track: str, extractor: str,
                    model: str, prompt_version: str) -> tuple[list[tuple], int]:
    """(main-stratum postings in the track that have a usable extraction, n main-stratum postings)."""
    n_selected = conn.execute(
        "SELECT COUNT(*) FROM postings_kept WHERE snapshot_date=? AND track=? AND stratum='main'",
        [snapshot_date, track]).fetchone()[0]
    postings = conn.execute(
        """SELECT p.posting_id, c.is_target, c.employer_type FROM postings_kept p
           JOIN companies c ON c.company_id = p.company_id
           JOIN extractions e ON e.posting_id = p.posting_id AND e.extractor=? AND e.model=?
                AND e.prompt_version=? AND e.status='ok'
           WHERE p.snapshot_date=? AND p.track=? AND p.stratum='main'""",
        [extractor, model, prompt_version, snapshot_date, track]).fetchall()
    return postings, n_selected


def load_gap_mentions(conn: duckdb.DuckDBPyConnection, extractor: str, model: str,
                      prompt_version: str) -> list[dict]:
    """Evidence-passing mentions of one extractor version, as stored (canonical names are NOT trusted:
    they are re-derived from the surface with the current dictionary by extract.resolve)."""
    rows = conn.execute(
        """SELECT m.posting_id, m.surface, m.canonical_guess, m.canonical, m.requirement, m.category,
                  m.evidence_quote
           FROM skill_mentions m JOIN extractions e ON e.posting_id=m.posting_id AND e.run_id=m.run_id
                AND e.extractor=m.extractor
           WHERE e.extractor=? AND e.model=? AND e.prompt_version=? AND e.status='ok' AND m.evidence_ok""",
        [extractor, model, prompt_version]).fetchall()
    keys = ("posting_id", "surface", "canonical_guess", "canonical", "requirement", "category", "evidence_quote")
    return [dict(zip(keys, r, strict=True)) for r in rows]


def load_truth_have(conn: duckdb.DuckDBPyConnection) -> dict[str, float]:
    return {r[0]: float(r[1]) for r in conn.execute("SELECT skill_id, have FROM truth").fetchall()}


# ---------------- S3: evidence audit / recheck ----------------
def load_mentions(conn: duckdb.DuckDBPyConnection, extractor: str, model: str, prompt_version: str,
                  rejected_only: bool = False, posting_id: str | None = None) -> list[dict]:
    sql = """SELECT m.rowid, m.posting_id, m.surface, m.evidence_quote, m.evidence_ok, m.reject_reason
             FROM skill_mentions m JOIN extractions e ON e.posting_id=m.posting_id AND e.run_id=m.run_id
                  AND e.extractor=m.extractor
             WHERE e.extractor=? AND e.model=? AND e.prompt_version=? AND e.status='ok'"""
    params: list = [extractor, model, prompt_version]
    if rejected_only:
        sql += " AND NOT m.evidence_ok"
    if posting_id:
        sql += " AND m.posting_id=?"
        params.append(posting_id)
    rows = conn.execute(sql + " ORDER BY m.posting_id, m.rowid", params).fetchall()
    return [{"rowid": r[0], "posting_id": r[1], "surface": r[2], "evidence_quote": r[3],
             "evidence_ok": bool(r[4]), "reject_reason": r[5]} for r in rows]


def load_posting_texts(conn: duckdb.DuckDBPyConnection, snapshot_date: str, ids: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for i in range(0, len(ids), 400):  # chunk the IN list
        chunk = ids[i:i + 400]
        marks = ", ".join("?" * len(chunk))
        for pid, text in conn.execute(
                f"SELECT DISTINCT posting_id, text_clean FROM postings_kept WHERE snapshot_date=? "
                f"AND posting_id IN ({marks})", [snapshot_date, *chunk]).fetchall():
            out[pid] = text or ""
    return out


def update_evidence(conn: duckdb.DuckDBPyConnection, changes: list[tuple[bool, str | None, int]]) -> None:
    if changes:
        conn.executemany("UPDATE skill_mentions SET evidence_ok = ?, reject_reason = ? WHERE rowid = ?",
                         [[ok, reason, rid] for ok, reason, rid in changes])


# ---------------- S4: gold set ----------------
def gold_candidates(conn: duckdb.DuckDBPyConnection, snapshot_date: str) -> list[dict]:
    """One row per (posting, track) of MAIN-stratum kept postings, with text. No extractor output involved."""
    rows = conn.execute(
        """SELECT p.posting_id, p.track, p.company_id, c.employer_type, p.title, p.url, p.text_clean
           FROM postings_kept p JOIN companies c ON c.company_id = p.company_id
           WHERE p.snapshot_date = ? AND p.stratum = 'main' AND p.text_clean IS NOT NULL
           ORDER BY p.posting_id, p.track""", [snapshot_date]).fetchall()
    keys = ("posting_id", "track", "company_id", "employer_type", "title", "url", "text")
    return [dict(zip(keys, r, strict=True)) for r in rows]


def load_gold(conn: duckdb.DuckDBPyConnection, sample: list[dict], labels: list[dict]) -> None:
    """Full reload of gold_sample and gold_labels (the JSONL log is the source of truth)."""
    conn.execute("DELETE FROM gold_sample")
    conn.executemany(
        "INSERT INTO gold_sample VALUES (?,?,?,?,?,?,?,?,?)",
        [[r["posting_id"], r["track"], r["split"], r["relabel"], r["employer_type"], r["company_id"], r["title"],
          r["url"], r["n_chars"]] for r in sample])
    conn.execute("DELETE FROM gold_labels")
    conn.executemany(
        """INSERT INTO gold_labels (posting_id, skill_id, requirement, annotator_pass, labeled_at, canonical,
           surface, split, is_new) VALUES (?,?,?,?,?,?,?,?,?)""",
        [[r["posting_id"], r["skill_id"], r["requirement"], r["annotator_pass"],
          datetime.fromisoformat(r["labeled_at"]).replace(tzinfo=None), r["canonical"], r["surface"], r["split"],
          r["is_new"]] for r in labels])


# ---------------- S6: evaluation ----------------
def load_eval_mentions(conn: duckdb.DuckDBPyConnection, extractor: str, model: str, prompt_version: str,
                       posting_ids: list[str]) -> list[dict]:
    """ALL mentions (evidence passing or not) of one extractor version for the given postings."""
    out: list[dict] = []
    keys = ("posting_id", "surface", "canonical_guess", "requirement", "evidence_ok", "evidence_quote")
    for i in range(0, len(posting_ids), 400):
        chunk = posting_ids[i:i + 400]
        marks = ", ".join("?" * len(chunk))
        rows = conn.execute(
            f"""SELECT m.posting_id, m.surface, m.canonical_guess, m.requirement, m.evidence_ok, m.evidence_quote
                FROM skill_mentions m JOIN extractions e ON e.posting_id=m.posting_id AND e.run_id=m.run_id
                     AND e.extractor=m.extractor
                WHERE e.extractor=? AND e.model=? AND e.prompt_version=? AND e.status='ok'
                  AND m.posting_id IN ({marks})""", [extractor, model, prompt_version, *chunk]).fetchall()
        out += [dict(zip(keys, r, strict=True)) for r in rows]
    return out


def versions_covering(conn: duckdb.DuckDBPyConnection, extractor: str, posting_ids: list[str]) -> list[tuple]:
    """(model, prompt_version, n postings covered), best coverage first, ties broken by recency."""
    marks = ", ".join("?" * len(posting_ids))
    return [tuple(r) for r in conn.execute(
        f"""SELECT model, prompt_version, COUNT(*) FROM extractions
            WHERE extractor=? AND status='ok' AND posting_id IN ({marks})
            GROUP BY 1, 2 ORDER BY 3 DESC, MAX(created_at) DESC""", [extractor, *posting_ids]).fetchall()]


def covered_ids(conn: duckdb.DuckDBPyConnection, extractor: str, model: str, prompt_version: str,
                posting_ids: list[str]) -> set[str]:
    marks = ", ".join("?" * len(posting_ids))
    rows = conn.execute(
        f"SELECT posting_id FROM extractions WHERE extractor=? AND model=? AND prompt_version=? AND status='ok' "
        f"AND posting_id IN ({marks})", [extractor, model, prompt_version, *posting_ids]).fetchall()
    return {r[0] for r in rows}


def extraction_usage(conn: duckdb.DuckDBPyConnection, extractor: str, model: str, prompt_version: str,
                     posting_ids: list[str]) -> dict:
    marks = ", ".join("?" * len(posting_ids))
    n, p, c, o, lat = conn.execute(
        f"""SELECT COUNT(*), COALESCE(SUM(prompt_tokens), 0), COALESCE(SUM(cached_tokens), 0),
                   COALESCE(SUM(completion_tokens), 0), COALESCE(SUM(latency_s), 0.0)
            FROM extractions WHERE extractor=? AND model=? AND prompt_version=? AND status='ok'
              AND posting_id IN ({marks})""", [extractor, model, prompt_version, *posting_ids]).fetchone()
    return {"n": int(n), "prompt_tokens": int(p), "cached_tokens": int(c), "completion_tokens": int(o),
            "latency_s": float(lat)}


def company_meta(conn: duckdb.DuckDBPyConnection, company_ids: list[str]) -> dict[str, tuple[bool, str]]:
    marks = ", ".join("?" * len(company_ids))
    rows = conn.execute(f"SELECT company_id, is_target, employer_type FROM companies WHERE company_id IN ({marks})",
                        company_ids).fetchall()
    return {r[0]: (bool(r[1]), r[2] or "other") for r in rows}


def insert_eval_run(conn: duckdb.DuckDBPyConnection, run_id: str, extractor: str, model: str, prompt_version: str,
                    split: str, config: dict, metrics: dict, cost_usd: float, latency_s: float) -> None:
    conn.execute("INSERT OR REPLACE INTO eval_runs VALUES (?,?,?,?,?,?,?,?,?,?)",
                 [run_id, extractor, model, prompt_version, split, json.dumps(config, default=str),
                  json.dumps(metrics, default=str), cost_usd, latency_s, datetime.now(UTC).replace(tzinfo=None)])


def test_run_records(conn: duckdb.DuckDBPyConnection) -> list[tuple]:
    """Every configuration that has been run or scored on the TEST split (visible record of test usage)."""
    return [tuple(r) for r in conn.execute(
        """SELECT extractor, model, prompt_version, COUNT(*), MIN(created_at) FROM eval_runs
           WHERE split = 'test' GROUP BY 1, 2, 3 ORDER BY 5""").fetchall()]


def extraction_details(conn: duckdb.DuckDBPyConnection, posting_id: str) -> list[dict]:
    """Every stored extraction of one posting (all extractors/versions), newest first, with the raw reply."""
    keys = ("extractor", "model", "prompt_version", "status", "problems", "strict_used", "truncated",
            "prompt_tokens", "completion_tokens", "raw_response", "created_at")
    rows = conn.execute(
        """SELECT extractor, model, prompt_version, status, problems, strict_used, truncated, prompt_tokens,
                  completion_tokens, raw_response, created_at FROM extractions WHERE posting_id = ?
           ORDER BY extractor, created_at DESC""", [posting_id]).fetchall()
    out = []
    for r in rows:
        d = dict(zip(keys, r, strict=True))
        d["n_mentions"] = conn.execute(
            "SELECT COUNT(*) FROM skill_mentions m JOIN extractions e ON e.posting_id=m.posting_id AND e.run_id=m.run_id "
            "AND e.extractor=m.extractor WHERE e.posting_id=? AND e.extractor=? AND e.model=? AND e.prompt_version=?",
            [posting_id, d["extractor"], d["model"], d["prompt_version"]]).fetchone()[0]
        out.append(d)
    return out


# ---------------- S7: final gap matrix and exports ----------------
def load_track_postings(conn: duckdb.DuckDBPyConnection, snapshot_date: str, track: str, extractor: str, model: str,
                        prompt_version: str) -> list[dict]:
    """Main-stratum postings of a track that have a usable extraction, with what clustering and grouping need."""
    keys = ("posting_id", "title", "geo_bucket", "healthcare_flag", "is_target", "employer_type", "company_id", "url")
    rows = conn.execute(
        """SELECT p.posting_id, p.title, p.geo_bucket, p.healthcare_flag, c.is_target, c.employer_type, p.company_id, p.url
           FROM postings_kept p JOIN companies c ON c.company_id = p.company_id
           JOIN extractions e ON e.posting_id = p.posting_id AND e.extractor=? AND e.model=? AND e.prompt_version=?
                AND e.status='ok'
           WHERE p.snapshot_date=? AND p.track=? AND p.stratum='main' ORDER BY p.posting_id""",
        [extractor, model, prompt_version, snapshot_date, track]).fetchall()
    return [dict(zip(keys, r, strict=True)) for r in rows]


def load_track_posting_texts(conn: duckdb.DuckDBPyConnection, snapshot_date: str, track: str,
                             posting_ids: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for i in range(0, len(posting_ids), 400):
        chunk = posting_ids[i:i + 400]
        marks = ", ".join("?" * len(chunk))
        for pid, text in conn.execute(
                f"SELECT posting_id, text_clean FROM postings_kept WHERE snapshot_date=? AND track=? "
                f"AND posting_id IN ({marks})", [snapshot_date, track, *chunk]).fetchall():
            out[pid] = text or ""
    return out


def _sql_path(path) -> str:
    return Path(path).as_posix().replace("'", "''")


def export_postings_parquet(conn: duckdb.DuckDBPyConnection, snapshot_date: str, path) -> int:
    """Posting metadata (no description text) for the dashboard; returns the row count."""
    import re

    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", snapshot_date):
        raise ValueError(f"snapshot_date must be YYYY-MM-DD, got {snapshot_date!r}")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    sql = (f"SELECT p.posting_id, p.track, p.stratum, p.company_id, c.name AS company, c.employer_type, c.is_target, "
           f"p.title, p.location, p.geo_bucket, p.url, p.posted_at, p.min_yoe, p.healthcare_flag, p.snapshot_date "
           f"FROM postings_kept p JOIN companies c ON c.company_id = p.company_id "
           f"WHERE p.snapshot_date = DATE '{snapshot_date}' ORDER BY p.track, p.posting_id")
    conn.execute(f"COPY ({sql}) TO '{_sql_path(path)}' (FORMAT PARQUET)")
    return conn.execute(f"SELECT COUNT(*) FROM ({sql})").fetchone()[0]


def export_skills_long_parquet(conn: duckdb.DuckDBPyConnection, rows: list[tuple], path) -> int:
    """rows: (posting_id, track, canonical, category, level, requirement, surface, evidence_quote, extractor)."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn.execute("CREATE OR REPLACE TEMP TABLE skills_long_tmp (posting_id VARCHAR, track VARCHAR, canonical VARCHAR, "
                 "category VARCHAR, level VARCHAR, requirement VARCHAR, surface VARCHAR, evidence_quote VARCHAR, "
                 "extractor VARCHAR)")
    if rows:
        conn.executemany("INSERT INTO skills_long_tmp VALUES (?,?,?,?,?,?,?,?,?)", rows)
    conn.execute(f"COPY skills_long_tmp TO '{_sql_path(path)}' (FORMAT PARQUET)")
    conn.execute("DROP TABLE skills_long_tmp")
    return len(rows)


# ---------------- S8: counts for the report ----------------
def funnel_counts(conn: duckdb.DuckDBPyConnection, snapshot_date: str) -> list[tuple]:
    """(track, stage that dropped the row or 'kept', stratum, count) for every candidate row of the snapshot."""
    rows = conn.execute(
        """SELECT track, COALESCE(stage_dropped, 'kept'), COALESCE(stratum, ''), COUNT(*) FROM postings
           WHERE snapshot_date = ? GROUP BY 1, 2, 3 ORDER BY 1, 2, 3""", [snapshot_date]).fetchall()
    return [tuple(r) for r in rows]


def corpus_counts(conn: duckdb.DuckDBPyConnection, snapshot_date: str) -> dict:
    raw, companies = conn.execute(
        "SELECT COUNT(DISTINCT posting_id), COUNT(DISTINCT company_id) FROM postings_raw WHERE snapshot_date = ?",
        [snapshot_date]).fetchone()
    return {"raw_postings": int(raw), "companies": int(companies)}
