"""S7 DuckDB tests. Needs duckdb (pip install -e .[dev])."""
from jobskill.extract.e0 import Mention
from jobskill.models import Company
from jobskill.store import db


def mention(surface):
    return Mention(surface=surface, canonical=None, category="tool", requirement="required", evidence_quote=f"uses {surface}",
                   evidence_ok=True, canonical_guess=surface.lower(), reject_reason=None)


def seeded():
    conn = db.connect(":memory:")
    db.upsert_companies(conn, [Company(company_id="c1", name="Acme Health", tracks=["A"], is_target=True, employer_type="healthtech"),
                               Company(company_id="c2", name="Beta", tracks=["A"])])
    ins = ("INSERT INTO postings (posting_id, track, snapshot_date, company_id, title, geo_bucket, text_clean, stratum, "
           "healthcare_flag, url, stage_dropped) VALUES (?, ?, DATE '2026-11-24', ?, ?, ?, ?, ?, ?, ?, ?)")
    conn.execute(ins, ["p1", "A", "c1", "ML Engineer", "NYC", "text one", "main", True, "u1", None])
    conn.execute(ins, ["p2", "A", "c2", "Data Scientist", "SF", "text two", "main", False, "u2", None])
    conn.execute(ins, ["p3", "A", "c2", "Stretch Role", "SF", "text three", "stretch", False, "u3", None])      # not main
    conn.execute(ins, ["p4", "A", "c2", "Dropped", "SF", "text four", "main", False, "u4", "title"])            # dropped
    conn.execute(ins, ["p5", "A", "c1", "No Extraction", "NYC", "text five", "main", True, "u5", None])         # not extracted
    store = db.DuckStore(conn)
    for pid in ("p1", "p2", "p3", "p4"):
        store.save("r1", "e2", "m", "v1", {"posting_id": pid, "status": "ok"}, [mention("Python")])
    store.save("r0", "e2", "m", "old", {"posting_id": "p5", "status": "ok"}, [])
    return conn


def test_load_track_postings_returns_main_kept_extracted_postings_with_company_details():
    conn = seeded()
    rows = db.load_track_postings(conn, "2026-11-24", "A", "e2", "m", "v1")
    assert [r["posting_id"] for r in rows] == ["p1", "p2"]
    assert rows[0] == {"posting_id": "p1", "title": "ML Engineer", "geo_bucket": "NYC", "healthcare_flag": True,
                       "is_target": True, "employer_type": "healthtech", "company_id": "c1", "url": "u1"}
    assert db.load_track_postings(conn, "2026-11-24", "A", "e2", "m", "old")[0]["posting_id"] == "p5"
    assert db.load_track_postings(conn, "2026-11-24", "B", "e2", "m", "v1") == []


def test_load_track_posting_texts_only_returns_kept_postings_of_the_track():
    conn = seeded()
    assert db.load_track_posting_texts(conn, "2026-11-24", "A", ["p1", "p2", "p4", "zzz"]) == {"p1": "text one", "p2": "text two"}
    assert db.load_track_posting_texts(conn, "2026-11-24", "B", ["p1"]) == {}


def test_parquet_exports_round_trip(tmp_path):
    conn = seeded()
    n = db.export_postings_parquet(conn, "2026-11-24", tmp_path / "ex" / "postings.parquet")
    assert n == 4                                                               # p1, p2, p3, p5 are kept; p4 was dropped
    got = conn.execute(f"SELECT posting_id, company, employer_type, is_target FROM read_parquet('{(tmp_path / 'ex' / 'postings.parquet').as_posix()}') "
                       f"ORDER BY posting_id").fetchall()
    assert got[0] == ("p1", "Acme Health", "healthtech", True) and [g[0] for g in got] == ["p1", "p2", "p3", "p5"]
    cols = [d[0] for d in conn.execute(f"SELECT * FROM read_parquet('{(tmp_path / 'ex' / 'postings.parquet').as_posix()}')").description]
    assert "text_clean" not in cols and "url" in cols                           # no posting text in the export
    rows = [("p1", "A", "python", "language", "skill", "required", "Python", "uses Python", "e2"),
            ("p2", "A", "sql", "language", "skill", "preferred", "SQL's", "know SQL's", "e2")]
    assert db.export_skills_long_parquet(conn, rows, tmp_path / "ex" / "skills_long.parquet") == 2
    back = conn.execute(f"SELECT canonical, surface FROM read_parquet('{(tmp_path / 'ex' / 'skills_long.parquet').as_posix()}') ORDER BY canonical").fetchall()
    assert back == [("python", "Python"), ("sql", "SQL's")]
    assert db.export_skills_long_parquet(conn, [], tmp_path / "ex" / "empty.parquet") == 0


def test_bad_snapshot_dates_are_refused_before_any_sql_runs(tmp_path):
    import pytest
    conn = seeded()
    with pytest.raises(ValueError):
        db.export_postings_parquet(conn, "2026-11-24'; DROP TABLE postings; --", tmp_path / "x.parquet")


def test_funnel_and_corpus_counts_for_the_report():
    conn = seeded()
    conn.execute("INSERT INTO postings_raw (posting_id, snapshot_date, company_id) VALUES ('p1', DATE '2026-11-24', 'c1'), "
                 "('p2', DATE '2026-11-24', 'c2'), ('p9', DATE '2026-11-24', 'c2'), ('old', DATE '2026-01-01', 'c3')")
    counts = db.funnel_counts(conn, "2026-11-24")
    by = {(t, stage, stratum): n for t, stage, stratum, n in counts}
    assert by[("A", "kept", "main")] == 3 and by[("A", "kept", "stretch")] == 1 and by[("A", "title", "main")] == 1
    assert sum(by.values()) == 5 and db.funnel_counts(conn, "1999-01-01") == []
    assert db.corpus_counts(conn, "2026-11-24") == {"raw_postings": 3, "companies": 2}
    assert db.corpus_counts(conn, "1999-01-01") == {"raw_postings": 0, "companies": 0}
