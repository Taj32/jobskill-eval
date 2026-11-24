"""DuckDB store tests. Needs duckdb (installed by `pip install -e .[dev]`)."""
import json
from datetime import datetime

from jobskill.models import Company, RawPosting, TruthEntry
from jobskill.store import db


def posting(i, **kw):
    return RawPosting(posting_id=f"greenhouse:x:{i}", ats="greenhouse", token="x", native_id=str(i),
                      title=f"t{i}", raw_json=json.dumps({"id": i}), **kw)


def test_init_is_idempotent_and_creates_all_spec_tables():
    conn = db.connect(":memory:")
    db.init_db(conn)
    tables = {r[0] for r in conn.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    assert {"companies", "postings_raw", "postings", "canonical_skills", "aliases", "skill_mentions",
            "gold_labels", "eval_runs", "truth", "fetch_log"} <= tables


def test_raw_postings_are_snapshotted_and_replace_same_day():
    conn = db.connect(":memory:")
    c = Company(company_id="x", name="X", tracks=["A", "C"], ats="greenhouse", token="x")
    db.upsert_companies(conn, [c])
    db.insert_raw_postings(conn, "x", "2026-11-24", [posting(1), posting(2)], datetime(2026, 11, 24))
    db.insert_raw_postings(conn, "x", "2026-11-24", [posting(1)], datetime(2026, 11, 24))  # re-run same day
    db.insert_raw_postings(conn, "x", "2026-11-25", [posting(1)], datetime(2026, 11, 25))  # next day
    count = conn.execute("SELECT COUNT(*) FROM postings_raw").fetchone()[0]
    assert count == 3  # (1,d1) replaced not duplicated; (2,d1); (1,d2)
    assert db.postings_per_track(conn, "2026-11-24") == {"A": 2, "C": 2}


def test_log_and_truth_load():
    conn = db.connect(":memory:")
    c = Company(company_id="x", name="X", tracks=["A"], ats="lever", token="x")
    db.log_fetch(conn, c, "2026-11-24", "ok", 5)
    assert conn.execute("SELECT status, n_postings FROM fetch_log").fetchone() == ("ok", 5)
    db.load_truth_table(conn, [TruthEntry(canonical="python", have=2.0, evidence="e", verified=True)])
    db.load_truth_table(conn, [TruthEntry(canonical="python", have=1.0, evidence="e", verified=True)])
    assert conn.execute("SELECT have FROM truth WHERE skill_id='python'").fetchone()[0] == 1.0
