"""S4 DuckDB tests. Needs duckdb (pip install -e .[dev])."""
from jobskill.models import Company
from jobskill.process.pipeline import ProcessedPosting
from jobskill.store import db

SNAP = "2026-11-24"


def pp(pid, track, stratum="main", stage=None, text="posting text"):
    return ProcessedPosting(posting_id=pid, track=track, snapshot_date=SNAP, company_id="c1", source="greenhouse",
                            title=f"title {pid}", title_norm=f"title {pid}", stratum=stratum, stage_dropped=stage,
                            text_clean=None if stage else text, url=f"https://x/{pid}")


def test_gold_candidates_are_main_stratum_kept_rows_with_company_type_and_text():
    conn = db.connect(":memory:")
    db.upsert_companies(conn, [Company(company_id="c1", name="C1", tracks=["A"], employer_type="healthtech")])
    db.replace_postings(conn, SNAP, [pp("p1", "A"), pp("p1", "C"), pp("p2", "A", stratum="stretch"),
                                     pp("p3", "A", stage="geo"), pp("p4", "B")])
    got = db.gold_candidates(conn, SNAP)
    assert [(g["posting_id"], g["track"]) for g in got] == [("p1", "A"), ("p1", "C"), ("p4", "B")]
    assert got[0]["employer_type"] == "healthtech" and got[0]["text"] == "posting text"
    assert got[0]["url"] == "https://x/p1" and db.gold_candidates(conn, "2000-01-01") == []


def test_gold_tables_roundtrip_and_reload_replaces():
    conn = db.connect(":memory:")
    sample = [{"posting_id": "p1", "track": "A", "split": "dev", "relabel": False, "employer_type": "other",
               "company_id": "c1", "title": "t", "url": "u", "n_chars": 900}]
    labels = [{"posting_id": "p1", "skill_id": 3, "requirement": "required", "annotator_pass": 1,
               "labeled_at": "2026-11-25T01:02:03+00:00", "canonical": "python", "surface": "Python",
               "split": "dev", "is_new": False},
              {"posting_id": "p1", "skill_id": None, "requirement": "preferred", "annotator_pass": 1,
               "labeled_at": "2026-11-25T01:05:00+00:00", "canonical": "new:frob", "surface": "frob",
               "split": "dev", "is_new": True}]
    db.load_gold(conn, sample, labels)
    db.load_gold(conn, sample, labels[:1])  # a reload replaces, never appends
    assert conn.execute("SELECT COUNT(*) FROM gold_sample").fetchone()[0] == 1
    assert conn.execute("SELECT canonical, skill_id, requirement, annotator_pass, split, is_new FROM gold_labels"
                        ).fetchall() == [("python", 3, "required", 1, "dev", False)]


def test_gold_labels_from_s1_gets_the_new_columns():
    conn = db.duckdb.connect(":memory:")
    conn.execute("CREATE TABLE gold_labels (posting_id VARCHAR, skill_id INTEGER, requirement VARCHAR, "
                 "annotator_pass INTEGER, labeled_at TIMESTAMP)")
    db.init_db(conn)
    cols = {r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns "
                                       "WHERE table_name='gold_labels'").fetchall()}
    assert {"canonical", "surface", "split", "is_new"} <= cols
