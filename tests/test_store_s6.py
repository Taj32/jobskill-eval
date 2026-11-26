"""S6 DuckDB tests. Needs duckdb (pip install -e .[dev])."""
import json

from jobskill.extract.e0 import Mention
from jobskill.extract.run import RunSummary
from jobskill.models import Company
from jobskill.store import db


def mention(surface, ok=True, req="required"):
    return Mention(surface=surface, canonical=None, category="tool", requirement=req, evidence_quote=f"uses {surface}",
                   evidence_ok=ok, canonical_guess=surface.lower(), reject_reason=None if ok else "quote_not_in_text")


def seeded():
    conn = db.connect(":memory:")
    store = db.DuckStore(conn)
    store.save("r1", "e2", "m", "v1", {"posting_id": "p1", "status": "ok", "prompt_tokens": 1000, "completion_tokens": 400,
                                        "cached_tokens": 600, "latency_s": 10.0}, [mention("Python"), mention("Foo", ok=False)])
    store.save("r1", "e2", "m", "v1", {"posting_id": "p4", "status": "ok", "prompt_tokens": 500, "completion_tokens": 100,
                                        "cached_tokens": 0, "latency_s": 5.0}, [mention("SQL")])
    store.save("r0", "e2", "m", "v0", {"posting_id": "p1", "status": "ok"}, [mention("Rust")])
    store.save("r2", "e3", "m", "v3", {"posting_id": "p1", "status": "invalid"}, [])
    return conn, store


def test_versions_covering_orders_by_coverage_and_ignores_failed_rows():
    conn, _ = seeded()
    assert db.versions_covering(conn, "e2", ["p1", "p4"]) == [("m", "v1", 2), ("m", "v0", 1)]
    assert db.versions_covering(conn, "e2", ["p4"]) == [("m", "v1", 1)]
    assert db.versions_covering(conn, "e3", ["p1"]) == [] and db.versions_covering(conn, "e2", ["zzz"]) == []


def test_load_eval_mentions_returns_failed_evidence_too_but_only_for_the_version_and_postings():
    conn, _ = seeded()
    rows = db.load_eval_mentions(conn, "e2", "m", "v1", ["p1", "p4"])
    assert sorted((r["posting_id"], r["surface"], r["evidence_ok"]) for r in rows) == [
        ("p1", "Foo", False), ("p1", "Python", True), ("p4", "SQL", True)]
    assert [r["surface"] for r in db.load_eval_mentions(conn, "e2", "m", "v1", ["p4"])] == ["SQL"]
    assert db.load_eval_mentions(conn, "e2", "m", "v9", ["p1"]) == []


def test_extraction_usage_sums_tokens_and_latency_for_the_selected_postings_only():
    conn, _ = seeded()
    assert db.extraction_usage(conn, "e2", "m", "v1", ["p1", "p4"]) == {
        "n": 2, "prompt_tokens": 1500, "cached_tokens": 600, "completion_tokens": 500, "latency_s": 15.0}
    assert db.extraction_usage(conn, "e2", "m", "v1", ["p4"])["n"] == 1
    assert db.extraction_usage(conn, "e2", "m", "none", ["p1"])["n"] == 0


def test_company_meta_and_eval_run_records():
    conn, store = seeded()
    db.upsert_companies(conn, [Company(company_id="c1", name="C1", tracks=["A"], is_target=True, employer_type="healthtech"),
                               Company(company_id="c2", name="C2", tracks=["A"])])
    assert db.company_meta(conn, ["c1", "c2", "nope"]) == {"c1": (True, "healthtech"), "c2": (False, "other")}
    db.insert_eval_run(conn, "eval-1-test-e2", "e2", "m", "v1", "test", {"n": 40}, {"micro_f1": 0.7}, 0.0, 12.0)
    db.insert_eval_run(conn, "eval-2-test-e2", "e2", "m", "v1", "test", {"n": 40}, {"micro_f1": 0.71}, 0.0, 12.0)
    db.insert_eval_run(conn, "eval-3-dev-e2", "e2", "m", "v1", "dev", {"n": 20}, {"micro_f1": 0.6}, 0.0, 12.0)
    recs = db.test_run_records(conn)
    assert [(r[0], r[1], r[2], r[3]) for r in recs] == [("e2", "m", "v1", 2)]          # dev rows are not test usage
    assert json.loads(conn.execute("SELECT metrics_json FROM eval_runs WHERE run_id='eval-1-test-e2'").fetchone()[0]) == {"micro_f1": 0.7}


def test_save_run_records_the_split_of_the_run():
    conn, store = seeded()
    s = RunSummary("e3-run", "e3", "m", "v3", split="test", n_selected=40)
    store.save_run(s, {"k": 3})
    assert conn.execute("SELECT split FROM eval_runs WHERE run_id='e3-run'").fetchone()[0] == "test"
    assert [r[0] for r in db.test_run_records(conn)] == ["e3"]


def test_covered_ids_lists_postings_with_ok_extractions_of_the_version():
    conn, _ = seeded()
    assert db.covered_ids(conn, "e2", "m", "v1", ["p1", "p4", "p9"]) == {"p1", "p4"}
    assert db.covered_ids(conn, "e2", "m", "v0", ["p1", "p4"]) == {"p1"}
    assert db.covered_ids(conn, "e3", "m", "v3", ["p1"]) == set()               # the invalid row is not coverage


def test_extraction_details_lists_every_version_with_mention_counts_and_the_raw_reply():
    conn, store = seeded()
    store.save("r5", "e3", "m", "v5", {"posting_id": "p1", "status": "ok", "raw_response": '{"skills": []}',
                                        "prompt_tokens": 900, "completion_tokens": 20}, [])
    rows = db.extraction_details(conn, "p1")
    by = {(r["extractor"], r["prompt_version"]): r for r in rows}
    assert set(by) == {("e2", "v1"), ("e2", "v0"), ("e3", "v3"), ("e3", "v5")}
    assert by[("e2", "v1")]["n_mentions"] == 2 and by[("e3", "v5")]["n_mentions"] == 0
    assert by[("e3", "v5")]["raw_response"] == '{"skills": []}' and by[("e3", "v3")]["status"] == "invalid"
    assert db.extraction_details(conn, "nope") == []
