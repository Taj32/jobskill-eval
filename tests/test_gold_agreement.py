import pytest

from jobskill.config import ROOT
from jobskill.extract.normalize import Dictionary
from jobskill.gold.agreement import agreement, canonical_sets, cohen_kappa, describe, pair_table
from jobskill.gold.labels import LabelStore, replay_events, revision_summary, snapshot_at_first_done

DICT = Dictionary.load(ROOT / "tests" / "fixtures" / "skills_seed.yaml")


# ---------------- Cohen's kappa ----------------
def test_cohen_kappa_known_values():
    assert cohen_kappa([1, 1, 0, 0], [1, 0, 0, 0]) == pytest.approx(0.5)      # po .75, pe .5
    assert cohen_kappa([1, 0, 1, 0], [1, 0, 1, 0]) == pytest.approx(1.0)
    assert cohen_kappa([1, 1, 0, 0], [0, 0, 1, 1]) == pytest.approx(-1.0)     # systematic disagreement
    assert cohen_kappa([1, 1, 0, 0], [1, 0, 1, 0]) == pytest.approx(0.0)      # exactly chance
    assert cohen_kappa(["a", "b", "c", "a"], ["a", "b", "c", "b"]) == pytest.approx(0.6363636, rel=1e-4)  # 3 classes
    assert cohen_kappa([], []) is None and cohen_kappa([1], [1, 0]) is None
    assert cohen_kappa([1, 1], [1, 1]) == 1.0                                  # degenerate but identical


def test_describe_bands():
    assert describe(0.85) == "almost perfect" and describe(0.65) == "substantial" and describe(0.5) == "moderate"
    assert describe(0.3) == "fair" and describe(0.1) == "slight" and describe(-0.2).startswith("poor")
    assert describe(None) == "undefined"


# ---------------- pair table / agreement ----------------
S1 = {"p1": {"python": "required", "sql": "required", "docker": "preferred"}, "p2": {"aws": "preferred"}}
S2 = {"p1": {"python": "required", "sql": "preferred", "kafka": "required"}, "p2": {"aws": "preferred"}, "p3": {"x": "required"}}


def test_pair_table_is_the_union_for_postings_present_in_both_passes_only():
    rows = pair_table(S1, S2)
    assert {(r["posting_id"], r["skill"]) for r in rows} == {
        ("p1", "python"), ("p1", "sql"), ("p1", "docker"), ("p1", "kafka"), ("p2", "aws")}   # p3 has no pass 1
    by = {(r["posting_id"], r["skill"]): r for r in rows}
    assert (by[("p1", "docker")]["in1"], by[("p1", "docker")]["in2"]) == (True, False)
    assert (by[("p1", "kafka")]["in1"], by[("p1", "kafka")]["in2"]) == (False, True)
    assert by[("p1", "sql")]["req1"] == "required" and by[("p1", "sql")]["req2"] == "preferred"


def test_agreement_presence_requirement_percent_and_disagreement_list():
    r = agreement(S1, S2, n_boot=200, seed=1)
    # union pairs: python(both) sql(both) docker(1 only) kafka(2 only) aws(both) -> presence agree 3 of 5
    assert (r["postings"], r["pairs"], r["shared_pairs"]) == (2, 5, 3)
    assert r["percent_agreement_presence"] == pytest.approx(0.6)
    # presence kappa: a=[1,1,1,0,1], b=[1,1,0,1,1] -> po .6, pe = .8*.8 + .2*.2 = .68 -> -0.25
    assert r["kappa_presence"] == pytest.approx((0.6 - 0.68) / 0.32)
    # requirement on 3 shared pairs: python req=req, sql req!=preferred, aws req=req
    assert r["percent_agreement_requirement"] == pytest.approx(2 / 3)
    assert {(d["posting_id"], d["skill"]) for d in r["disagreements"]} == {("p1", "docker"), ("p1", "kafka"), ("p1", "sql")}
    again = agreement(S1, S2, n_boot=200, seed=1)
    assert again["kappa_presence_ci95"] == r["kappa_presence_ci95"]       # bootstrap is seeded


def test_agreement_perfect_and_empty_cases():
    same = agreement(S1, S1, n_boot=50)
    assert same["kappa_presence"] == 1.0 and same["kappa_requirement"] == 1.0 and same["disagreements"] == []
    empty = agreement({}, {}, n_boot=10)
    assert empty["pairs"] == 0 and empty["kappa_presence"] is None and empty["kappa_presence_ci95"] is None


def test_canonical_sets_resolve_new_keys_and_keep_the_strongest_requirement():
    labels = {"python": {"requirement": "preferred"}, "new:python3": {"requirement": "required"},
              "new:frobnicator": {"requirement": "unspecified"}, "c++": {"requirement": "required"}}
    assert canonical_sets(labels, DICT) == {"python": "required", "new:frobnicator": "unspecified", "c++": "required"}


# ---------------- first-done snapshot and revision summary ----------------
def _log(tmp_path):
    s = LabelStore(tmp_path / "l.jsonl")
    s.add("p1", 1, "python", "required")
    s.add("p1", 1, "sql", "preferred")
    s.mark_done("p1", 1)                      # <- first done: {python: required, sql: preferred}
    s.reopen("p1", 1)                         # then edits after an external check
    s.add("p1", 1, "kafka", "required")       # added
    s.remove("p1", 1, "python")               # removed
    s.add("p1", 1, "sql", "required")         # level changed
    s.mark_done("p1", 1)                      # second done must NOT replace the snapshot
    s.add("p1", 2, "python", "required")
    s.mark_done("p1", 2)
    return s


def test_snapshot_at_first_done_ignores_later_edits_and_later_dones(tmp_path):
    snap = snapshot_at_first_done(_log(tmp_path).events())
    assert {k: v["requirement"] for k, v in snap[("p1", 1)].items()} == {"python": "required", "sql": "preferred"}
    assert set(snap[("p1", 2)]) == {"python"} and ("p9", 1) not in snap
    final, done = replay_events(_log(tmp_path).events())
    assert set(final[("p1", 1)]) == {"sql", "kafka"} and ("p1", 1) in done


def test_revision_summary_counts_adds_removes_level_changes_and_reopens(tmp_path):
    ev = _log(tmp_path).events()
    assert revision_summary(ev, 1) == {"postings_with_changes": 1, "skills_added": 1, "skills_removed": 1,
                                       "requirement_changed": 1, "reopen_events": 1}
    assert revision_summary(ev, 2) == {"postings_with_changes": 0, "skills_added": 0, "skills_removed": 0,
                                       "requirement_changed": 0, "reopen_events": 0}
    assert revision_summary([], 1)["postings_with_changes"] == 0


def test_snapshot_beats_final_when_comparing_with_an_independent_pass_two(tmp_path):
    ev = _log(tmp_path).events()
    snap, (final, _) = snapshot_at_first_done(ev), replay_events(ev)
    pass2 = {"p1": {"python": "required", "sql": "preferred"}}                   # independent re-label
    to_sets = lambda src: {"p1": {k: v["requirement"] for k, v in src[("p1", 1)].items()}}  # noqa: E731
    assert agreement(to_sets(snap), pass2, n_boot=0)["kappa_presence"] == 1.0    # human-only pass 1 matches
    assert agreement(to_sets(final), pass2, n_boot=0)["kappa_presence"] < 1.0    # edited pass 1 does not
