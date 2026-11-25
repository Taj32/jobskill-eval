"""S2 DuckDB tests. Needs duckdb (pip install -e .[dev])."""
import json
from datetime import datetime

from jobskill.models import Company, RawPosting
from jobskill.process.pipeline import ProcessedPosting
from jobskill.store import db


def pp(pid, track="A", stage=None, **kw):
    return ProcessedPosting(posting_id=pid, track=track, snapshot_date="2026-11-24", company_id="c1",
                            source="greenhouse", title="T", title_norm="t", stage_dropped=stage,
                            posted_at=datetime(2026, 11, 10), **kw)


def test_old_s1_postings_table_is_migrated_when_empty():
    conn = db.duckdb.connect(":memory:")
    conn.execute("CREATE TABLE postings (posting_id VARCHAR PRIMARY KEY, company_id VARCHAR, track VARCHAR)")
    db.init_db(conn)
    cols = {r[0] for r in conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name='postings'").fetchall()}
    assert {"stage_dropped", "stratum", "text_clean"} <= cols
    db.init_db(conn)  # idempotent


def test_old_table_with_rows_is_not_dropped():
    conn = db.duckdb.connect(":memory:")
    conn.execute("CREATE TABLE postings (posting_id VARCHAR PRIMARY KEY, company_id VARCHAR, track VARCHAR)")
    conn.execute("INSERT INTO postings VALUES ('x','c','A')")
    try:
        db.init_db(conn)
    except RuntimeError as exc:
        assert "refusing" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")


def test_replace_postings_is_idempotent_and_kept_view_filters():
    conn = db.connect(":memory:")
    rows = [pp("a"), pp("b", stage="geo"), pp("a", track="C", stratum="main")]
    assert db.replace_postings(conn, "2026-11-24", rows) == 3
    assert db.replace_postings(conn, "2026-11-24", rows[:2]) == 2  # recompute replaces, not appends
    assert conn.execute("SELECT COUNT(*) FROM postings").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM postings_kept").fetchone()[0] == 1
    f = db.load_postings_for_funnel(conn, "2026-11-24")
    assert {x["stage_dropped"] for x in f} == {None, "geo"} and "title" in f[0]


def test_load_raw_for_process_joins_company_and_reads_forced_track_from_manual():
    conn = db.connect(":memory:")
    db.upsert_companies(conn, [Company(company_id="c1", name="C One", tracks=["A"], employer_type="payer")])
    gh = RawPosting(posting_id="greenhouse:c1:1", ats="greenhouse", token="c1", native_id="1", title="DS",
                    location="Boston, MA", raw_json="{}", description_html="<p>x</p>")
    man = RawPosting(posting_id="manual:c1:abc", ats="manual", token="c1", native_id="abc", title="DA",
                     raw_json=json.dumps({"front_matter": {"track": "B"}, "body": "x"}),
                     description_plain="x")
    db.insert_raw_postings(conn, "c1", "2026-11-24", [gh, man])
    out = {r.posting_id: r for r in db.load_raw_for_process(conn, "2026-11-24")}
    assert out["greenhouse:c1:1"].employer_type == "payer" and out["greenhouse:c1:1"].forced_track is None
    assert out["manual:c1:abc"].forced_track == "B" and out["manual:c1:abc"].source == "manual"
    assert db.load_raw_for_process(conn, "2026-01-01") == []
