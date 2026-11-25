"""S3 DuckDB tests. Needs duckdb (pip install -e .[dev])."""
from jobskill.extract.e0 import Mention
from jobskill.extract.normalize import Dictionary, Entry
from jobskill.extract.run import RunSummary
from jobskill.models import Company, TruthEntry
from jobskill.process.pipeline import ProcessedPosting
from jobskill.store import db

D = Dictionary([Entry("python", "language"), Entry("aws", "cloud"), Entry("sagemaker", "cloud", ["amazon sagemaker"], "aws")])
SNAP = "2026-11-24"


def pp(pid, track="A", stratum="main", stage=None, text="some posting text"):
    return ProcessedPosting(posting_id=pid, track=track, snapshot_date=SNAP, company_id="c1", source="greenhouse",
                            title=f"title {pid}", title_norm=f"title {pid}", stratum=stratum, stage_dropped=stage,
                            text_clean=None if stage else text)


def seeded():
    conn = db.connect(":memory:")
    db.upsert_companies(conn, [Company(company_id="c1", name="C1", tracks=["A"], is_target=True, employer_type="healthtech")])
    db.replace_postings(conn, SNAP, [
        pp("p1", "A"), pp("p1", "C"), pp("p2", "A", stratum="stretch"), pp("p3", "A", stage="geo"), pp("p4", "A")])
    return conn


def mention(surface, canonical, req="required", ok=True, reason=None):
    return Mention(surface=surface, canonical=canonical, category="language", requirement=req,
                   evidence_quote=f"uses {surface}", evidence_ok=ok, canonical_guess=surface.lower(), reject_reason=reason)


def test_skill_mentions_table_from_s1_gets_the_new_columns_idempotently():
    conn = db.duckdb.connect(":memory:")
    conn.execute("CREATE TABLE skill_mentions (posting_id VARCHAR, extractor VARCHAR, run_id VARCHAR, surface VARCHAR, "
                 "skill_id INTEGER, requirement VARCHAR, evidence_quote VARCHAR, evidence_ok BOOLEAN)")
    db.init_db(conn)
    db.init_db(conn)
    cols = {r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns "
                                       "WHERE table_name='skill_mentions'").fetchall()}
    assert {"canonical", "category", "canonical_guess", "reject_reason"} <= cols


def test_load_dictionary_tables_assigns_ids_parents_and_aliases():
    conn = db.connect(":memory:")
    ids = db.load_dictionary_tables(conn, D)
    assert set(ids) == {"python", "aws", "sagemaker"}
    assert conn.execute("SELECT parent_skill_id FROM canonical_skills WHERE canonical='sagemaker'").fetchone()[0] == ids["aws"]
    assert conn.execute("SELECT skill_id FROM aliases WHERE alias='amazon sagemaker'").fetchone()[0] == ids["sagemaker"]
    db.load_dictionary_tables(conn, D)  # reload replaces, never duplicates
    assert conn.execute("SELECT COUNT(*) FROM canonical_skills").fetchone()[0] == 3


def test_select_postings_groups_tracks_filters_strata_and_dropped_rows():
    conn = seeded()
    main = {p.posting_id: p for p in db.select_postings(conn, SNAP, ["main"])}
    assert set(main) == {"p1", "p4"} and sorted(main["p1"].tracks) == ["A", "C"]  # p3 dropped, p2 is stretch
    both = {p.posting_id for p in db.select_postings(conn, SNAP, ["main", "stretch"])}
    assert both == {"p1", "p2", "p4"}
    assert [p.posting_id for p in db.select_postings(conn, SNAP, ["main"], tracks=["C"])] == ["p1"]
    assert len(db.select_postings(conn, SNAP, ["main"], limit=1)) == 1


def test_duckstore_save_resume_tokens_and_run_log():
    conn = seeded()
    store = db.DuckStore(conn, {"python": 1})
    ok = {"posting_id": "p1", "status": "ok", "prompt_tokens": 1000, "completion_tokens": 400,
          "cached_tokens": 600, "strict_used": True}
    store.save("r1", "e2", "m", "v1", ok, [mention("Python", "python"), mention("Foo", None)])
    store.save("r1", "e2", "m", "v1", {"posting_id": "p4", "status": "invalid", "problems": "[]"}, [])
    assert store.done_ids("e2", "m", "v1") == {"p1"}  # the failed posting will be retried
    assert store.done_ids("e2", "m", "v2") == set() and store.done_ids("e0", "m", "v1") == set()
    assert store.tokens_today("m") == 800 and store.tokens_today("other") == 0  # (1000 - 600 cached) + 400
    rows = conn.execute("SELECT surface, skill_id, canonical, evidence_ok FROM skill_mentions ORDER BY surface").fetchall()
    assert rows == [("Foo", None, None, True), ("Python", 1, "python", True)]
    store.save("r2", "e2", "m", "v1", ok, [mention("Python", "python")])  # re-extraction replaces the row
    assert conn.execute("SELECT run_id FROM extractions WHERE posting_id='p1'").fetchone()[0] == "r2"
    s = RunSummary("r1", "e2", "m", "v1", n_selected=2, n_ok=1, n_failed=1)
    store.save_run(s, {"x": 1})
    assert conn.execute("SELECT extractor, split FROM eval_runs").fetchone() == ("e2", "corpus:main")


def test_gap_inputs_use_only_ok_extractions_of_the_chosen_version():
    conn = seeded()
    store = db.DuckStore(conn)
    store.save("r1", "e2", "m", "v1", {"posting_id": "p1", "status": "ok"}, [mention("Python", "python")])
    store.save("r0", "e2", "m", "v0", {"posting_id": "p4", "status": "ok"}, [mention("Python", "python")])  # other version
    assert db.pick_extraction_version(conn, "e2") in (("m", "v1"), ("m", "v0"))
    postings, n_selected = db.load_gap_inputs(conn, SNAP, "A", "e2", "m", "v1")
    assert [p[0] for p in postings] == ["p1"] and n_selected == 2  # p1 and p4 are main in track A
    assert postings[0][1] is True and postings[0][2] == "healthtech"
    assert db.pick_extraction_version(conn, "e0") is None


def test_gap_mentions_return_only_evidence_passing_rows_of_the_version_with_surface_and_guess():
    conn = seeded()
    store = db.DuckStore(conn)
    store.save("r1", "e2", "m", "v1", {"posting_id": "p1", "status": "ok"},
               [mention("Python", "python"), mention("AWS", "aws", ok=False, reason="quote_not_in_text"),
                mention("FooDB", None)])
    store.save("r0", "e2", "m", "v0", {"posting_id": "p4", "status": "ok"}, [mention("Rust", "rust")])
    rows = db.load_gap_mentions(conn, "e2", "m", "v1")
    assert sorted(r["surface"] for r in rows) == ["FooDB", "Python"]          # AWS failed evidence; Rust is v0
    foo = next(r for r in rows if r["surface"] == "FooDB")
    assert foo["canonical"] is None and foo["canonical_guess"] == "foodb" and foo["requirement"] == "required"
    assert foo["evidence_quote"] == "uses FooDB" and foo["posting_id"] == "p1"


def test_load_truth_have_roundtrip():
    conn = db.connect(":memory:")
    db.load_truth_table(conn, [TruthEntry(canonical="python", have=2.0, evidence="e", verified=True),
                               TruthEntry(canonical="aws", have=0.0, evidence="none", verified=True)])
    assert db.load_truth_have(conn) == {"python": 2.0, "aws": 0.0}


def test_observed_tokens_needs_three_ok_rows_and_excludes_cached_prompt_tokens():
    conn = seeded()
    store = db.DuckStore(conn)
    assert store.observed_tokens("m", "v1") is None
    for i, pid in enumerate(["p1", "p2", "p3", "p4"]):
        status = "ok" if pid != "p4" else "invalid"  # failed rows are not averaged
        store.save("r", "e2", "m", "v1", {"posting_id": pid, "status": status, "prompt_tokens": 2000 + 100 * i,
                                          "completion_tokens": 1000, "cached_tokens": 500}, [])
    n, avg_in, avg_out = store.observed_tokens("m", "v1")
    assert n == 3 and avg_in == 1600.0 and avg_out == 1000.0  # mean(2000, 2100, 2200) - 500
    assert store.observed_tokens("m", "other") is None


def test_select_postings_limit_samples_evenly_instead_of_taking_the_first_n():
    conn = db.connect(":memory:")
    db.upsert_companies(conn, [Company(company_id="c1", name="C1", tracks=["A"])])
    db.replace_postings(conn, SNAP, [pp(f"p{i}") for i in range(6)])
    assert [p.posting_id for p in db.select_postings(conn, SNAP, ["main"], limit=3)] == ["p0", "p2", "p4"]
    assert len(db.select_postings(conn, SNAP, ["main"], limit=99)) == 6


def test_mentions_audit_recheck_roundtrip_without_the_model():
    conn = seeded()
    store = db.DuckStore(conn)
    store.save("r1", "e2", "m", "v1", {"posting_id": "p1", "status": "ok"},
               [mention("Python", "python"), mention("Foo", None, ok=False, reason="quote_not_in_text")])
    all_m = db.load_mentions(conn, "e2", "m", "v1")
    assert len(all_m) == 2 and [m["evidence_ok"] for m in all_m] == [True, False]
    rej = db.load_mentions(conn, "e2", "m", "v1", rejected_only=True)
    assert [m["surface"] for m in rej] == ["Foo"] and db.load_mentions(conn, "e2", "m", "v1", posting_id="p4") == []
    texts = db.load_posting_texts(conn, SNAP, ["p1", "nope"])
    assert texts == {"p1": "some posting text"}
    db.update_evidence(conn, [(True, None, rej[0]["rowid"])])
    assert db.load_mentions(conn, "e2", "m", "v1", rejected_only=True) == []
    assert [m["evidence_ok"] for m in db.load_mentions(conn, "e2", "m", "v1")] == [True, True]
