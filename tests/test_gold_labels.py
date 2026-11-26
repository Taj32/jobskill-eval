from datetime import UTC, datetime, timedelta

import pytest

from jobskill.config import ROOT
from jobskill.extract.normalize import Dictionary
from jobskill.gold.export import gold_rows, new_skill_rows
from jobskill.gold.labels import LabelStore
from jobskill.gold.quick import add_quick, resolve_entry, split_entries
from jobskill.gold.status import days_since, progress, queue_order

DICT = Dictionary.load(ROOT / "tests" / "fixtures" / "skills_seed.yaml")


# ---------------- LabelStore ----------------
def test_store_replay_add_overwrite_remove_done_reopen_and_pass_isolation(tmp_path):
    s = LabelStore(tmp_path / "labels.jsonl")
    s.add("p1", 1, "python", "required")
    s.add("p1", 1, "sql", "preferred")
    s.add("p1", 1, "sql", "required")            # re-adding overwrites the requirement
    s.add("p1", 2, "docker", "unspecified")      # a different pass
    s.remove("p1", 1, "python")
    s.mark_done("p1", 1)
    labels, done = s.replay()
    assert {k: v["requirement"] for k, v in labels[("p1", 1)].items()} == {"sql": "required"}
    assert set(labels[("p1", 2)]) == {"docker"} and ("p1", 1) in done and ("p1", 2) not in done
    assert s.state("p1", 2) == labels[("p1", 2)] and "sql" not in s.state("p1", 2)  # pass 1 hidden in pass 2
    s.reopen("p1", 1)
    assert ("p1", 1) not in s.replay()[1]
    assert s.state("nope", 1) == {}


def test_store_survives_torn_lines_blank_lines_and_validates_requirement(tmp_path):
    path = tmp_path / "labels.jsonl"
    s = LabelStore(path)
    s.add("p1", 1, "python", "required")
    with open(path, "a", encoding="utf-8") as f:
        f.write('{"action": "add", "posting_id": "p1", "pass"\n\n')   # crash mid-write
    s.add("p1", 1, "sql", "required")
    assert set(s.state("p1", 1)) == {"python", "sql"} and s.corrupt_lines == 1
    with pytest.raises(ValueError):
        s.add("p1", 1, "x", "must")
    assert LabelStore(tmp_path / "missing.jsonl").replay() == ({}, {})


def test_store_keeps_unicode_and_records_annotator_and_source(tmp_path):
    s = LabelStore(tmp_path / "l.jsonl", annotator="me")
    s.add("p1", 1, "new:señor café", "preferred", surface="Señor Café", source="quick")
    e = s.events()[0]
    assert e["annotator"] == "me" and e["source"] == "quick" and e["surface"] == "Señor Café"
    assert s.state("p1", 1)["new:señor café"]["source"] == "quick"


# ---------------- quick entry ----------------
def test_split_entries_handles_lines_commas_semicolons_and_parentheses():
    assert split_entries("python, sql\nC++; docker") == ["python", "sql", "C++", "docker"]
    assert split_entries("AWS (S3, Lambda)") == ["AWS", "S3", "Lambda"]
    assert split_entries("Python (NumPy, pandas), Java") == ["Python", "NumPy", "pandas", "Java"]
    assert split_entries("  ,, \n ;  ") == [] and split_entries("") == [] and split_entries(None) == []
    assert split_entries("CI/CD, A/B testing") == ["CI/CD", "A/B testing"]


def test_resolve_entry_and_add_quick_known_compound_and_new_skills(tmp_path):
    assert resolve_entry("k8s", DICT) == (["kubernetes"], False)
    assert resolve_entry("C/C++", DICT) == (["c", "c++"], False)
    assert resolve_entry("Frobnicator-9000", DICT) == (["new:frobnicator 9000"], True)
    assert resolve_entry("  ", DICT) == ([], False)
    s = LabelStore(tmp_path / "l.jsonl")
    res = add_quick(s, "p1", 1, "Python, C/C++\nFrobnicator", "required", DICT)
    assert res["added"] == ["python", "c", "c++", "new:frobnicator"] and res["new"] == ["frobnicator"]
    add_quick(s, "p1", 1, "python", "preferred", DICT)             # same skill again: latest wins
    st = s.state("p1", 1)
    assert st["python"]["requirement"] == "preferred" and st["c++"]["requirement"] == "required"
    assert st["python"]["source"] == "quick"


# ---------------- queue / progress ----------------
SAMPLE = [
    {"posting_id": "t1", "track": "A", "split": "test", "relabel": False},
    {"posting_id": "t2", "track": "A", "split": "test", "relabel": True},
    {"posting_id": "d1", "track": "B", "split": "dev", "relabel": False},
    {"posting_id": "t3", "track": "B", "split": "test", "relabel": True},
]


def test_queue_puts_the_relabel_set_first_then_dev_then_test_and_pass2_is_relabel_only():
    assert [r["posting_id"] for r in queue_order(SAMPLE, 1)] == ["t2", "t3", "d1", "t1"]
    assert [r["posting_id"] for r in queue_order(SAMPLE, 2)] == ["t2", "t3"]


def test_progress_counts_by_pass():
    done = {("t2", 1): "x", ("d1", 1): "x", ("t3", 2): "x"}
    p1, p2 = progress(SAMPLE, done, 1), progress(SAMPLE, done, 2)
    assert p1["overall"] == (2, 4) and p1["cells"][("dev", "B")] == (1, 1) and p1["cells"][("test", "A")] == (1, 2)
    assert p2["overall"] == (1, 2)
    now = datetime(2026, 11, 30, tzinfo=UTC)
    assert days_since((now - timedelta(days=5, hours=12)).isoformat(), now) == pytest.approx(5.5)
    assert days_since(None) is None


# ---------------- export ----------------
def sample_by_id():
    return {r["posting_id"]: {**r, "split": r["split"]} for r in SAMPLE}


def test_gold_rows_only_completed_pairs_strongest_requirement_and_stray_postings(tmp_path):
    s = LabelStore(tmp_path / "l.jsonl")
    s.add("t1", 1, "python", "required")
    s.add("t1", 1, "new:k8s", "preferred")                # new key, but the dictionary resolves it now
    s.add("t1", 1, "kubernetes", "required")              # same skill: strongest requirement wins
    s.add("t1", 1, "new:frobnicator", "unspecified")
    s.mark_done("t1", 1)
    s.add("t2", 1, "sql", "required")                     # not done: excluded
    s.add("stray", 1, "python", "required")
    s.mark_done("stray", 1)                               # not in the sample: excluded
    labels, done = s.replay()
    rows = gold_rows(labels, done, sample_by_id(), DICT, {"python": 1, "kubernetes": 2})
    got = {(r["canonical"], r["requirement"], r["is_new"], r["skill_id"]) for r in rows}
    assert got == {("python", "required", False, 1), ("kubernetes", "required", False, 2),
                   ("new:frobnicator", "unspecified", True, None)}
    assert {r["split"] for r in rows} == {"test"} and {r["annotator_pass"] for r in rows} == {1}
    everything = gold_rows(labels, done, sample_by_id(), DICT, {}, only_done=False)
    assert "sql" in {r["canonical"] for r in everything}


def test_new_skill_rows_aggregate_by_postings_and_carry_suggestions(tmp_path):
    s = LabelStore(tmp_path / "l.jsonl")
    for pid in ("t1", "t2"):
        s.add(pid, 1, "new:python programming", "required", surface="Python programming")
        s.add(pid, 1, "new:zorbfish", "required")
    s.add("t1", 1, "new:gizmo", "preferred")
    labels, _ = s.replay()
    rows = gold_rows(labels, {k: "x" for k in labels}, sample_by_id(), DICT, {})
    new = new_skill_rows(rows, DICT)
    by = {r["surface"]: r for r in new}
    # "python programming" is resolved by the dictionary's compound rules? it is not: it stays new, but suggested
    assert by["python programming"]["suggested"] == "python" and by["python programming"]["postings"] == 2
    assert by["zorbfish"]["suggested"] == "" and by["gizmo"]["postings"] == 1
    assert [r["postings"] for r in new] == sorted((r["postings"] for r in new), reverse=True)
    assert set(new[0]) == {"surface", "postings", "mentions", "llm_canonical_guess", "category", "example_quote",
                           "suggested", "add_to_dictionary_as"}
