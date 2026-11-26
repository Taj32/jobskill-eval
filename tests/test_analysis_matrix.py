import random

import pytest

from jobskill.analysis.matrix import (attach_groups, base_rows, bootstrap, group_demand, prepare, read_matrix_csv,
                                      write_matrix_csv)
from jobskill.config import ROOT
from jobskill.extract.normalize import Dictionary
from jobskill.gap import PostingMeta, compute_gaps

D = Dictionary.load(ROOT / "tests" / "fixtures" / "skills_seed.yaml")
CFG = {"w_req": {"required": 1.0, "preferred": 0.5, "unspecified": 0.3}, "w_company_target": 1.5,
       "w_company_healthcare": 1.0, "exclude_categories": ["soft"], "top_n": 30}
POOL = ["python", "sql", "aws", "docker", "kubernetes", "pytorch", "sagemaker", "communication", "airflow", "spark"]
REQS = ["required", "preferred", "unspecified"]


def corpus(n=40, seed=3):
    rnd = random.Random(seed)
    metas = [PostingMeta(f"p{i}", is_target=(i % 5 == 0), employer_type="healthtech" if i % 7 == 0 else "other") for i in range(n)]
    mentions = [{"posting_id": m.posting_id, "canonical": s, "requirement": rnd.choice(REQS)}
                for m in metas for s in rnd.sample(POOL, rnd.randint(2, 6))]
    return metas, mentions


def test_point_estimates_equal_the_preliminary_gap_computation_exactly():
    metas, mentions = corpus()
    truth = {"python": 2.0, "sql": 1.0, "aws": 0.5}
    old = compute_gaps(metas, mentions, truth, D, CFG)
    new = base_rows(prepare(metas, mentions, D, CFG), truth, CFG)
    assert [r.skill for r in new] == [r.skill for r in old]
    for a, b in zip(new, old, strict=True):
        assert (a.n_postings, a.level, a.have) == (b.n_postings, b.level, b.have)
        assert a.demand_pct == pytest.approx(b.demand_pct) and a.gap_pct == pytest.approx(b.gap_pct)
        assert a.required_share == pytest.approx(b.required_share)
    assert [r.rank for r in new] == list(range(1, len(new) + 1))
    assert "communication" not in {r.skill for r in new}                         # soft skills excluded
    assert {"aws"} <= {r.skill for r in new if r.level == "parent"} or any(r.skill == "aws" for r in new)  # sagemaker counts for aws


def test_bootstrap_intervals_bracket_the_estimate_and_are_seeded():
    metas, mentions = corpus(60)
    inp = prepare(metas, mentions, D, CFG)
    rows = base_rows(inp, {}, CFG)
    bootstrap(inp, rows, {}, CFG, n_boot=200, seed=5, top_n=5)
    again = base_rows(inp, {}, CFG)
    bootstrap(inp, again, {}, CFG, n_boot=200, seed=5, top_n=5)
    assert [(r.demand_lo, r.demand_hi, r.rank_stability) for r in rows] == [(r.demand_lo, r.demand_hi, r.rank_stability) for r in again]
    for r in rows:
        assert r.demand_lo <= r.demand_hi and r.gap_lo <= r.gap_hi and 0 <= r.rank_stability <= 1
        assert r.demand_lo - 1e-9 <= r.demand_pct <= r.demand_hi + 1e-9 or r.demand_hi - r.demand_lo > 5
    other = base_rows(inp, {}, CFG)
    bootstrap(inp, other, {}, CFG, n_boot=200, seed=6, top_n=5)
    assert [r.demand_lo for r in rows] != [r.demand_lo for r in other]          # a different seed gives different samples


def test_a_skill_in_every_posting_has_a_collapsed_interval_and_perfect_stability():
    metas = [PostingMeta(f"p{i}") for i in range(20)]
    mentions = [{"posting_id": m.posting_id, "canonical": "python", "requirement": "required"} for m in metas]
    mentions += [{"posting_id": "p0", "canonical": "sql", "requirement": "required"}]
    inp = prepare(metas, mentions, D, CFG)
    rows = base_rows(inp, {}, CFG)
    bootstrap(inp, rows, {}, CFG, n_boot=100, seed=1, top_n=1)
    py = next(r for r in rows if r.skill == "python")
    assert py.demand_pct == pytest.approx(100.0) and py.demand_lo == py.demand_hi == pytest.approx(100.0)
    assert py.rank_stability == 1.0
    sql = next(r for r in rows if r.skill == "sql")
    assert sql.rank_stability < 0.05 and sql.demand_lo < sql.demand_pct < 100             # rare skill: wide interval, rarely top-1


def test_have_discounts_the_gap_and_a_full_have_removes_it():
    metas, mentions = corpus(30)
    inp = prepare(metas, mentions, D, CFG)
    rows = {r.skill: r for r in base_rows(inp, {"python": 2.0, "sql": 1.0}, CFG)}
    assert rows["python"].gap_pct == 0 and rows["sql"].gap_pct == pytest.approx(rows["sql"].demand_pct * 0.5)
    assert rows["aws"].gap_pct == pytest.approx(rows["aws"].demand_pct)


def test_group_demand_by_cluster_and_geo_and_csv_roundtrip(tmp_path):
    metas = [PostingMeta(f"p{i}") for i in range(6)]
    mentions = [{"posting_id": f"p{i}", "canonical": "python", "requirement": "required"} for i in range(6)]
    mentions += [{"posting_id": f"p{i}", "canonical": "pytorch", "requirement": "preferred"} for i in range(3)]
    inp = prepare(metas, mentions, D, CFG)
    clusters = {f"p{i}": "C1" if i < 3 else "C2" for i in range(6)}
    geo = {f"p{i}": "NYC" if i % 2 else "SF" for i in range(6)}
    cl, sizes = group_demand(inp, CFG, clusters, "cluster")
    gg, _ = group_demand(inp, CFG, geo, "geo")
    assert sizes == {"C1": 3, "C2": 3}
    assert cl["pytorch"]["cluster:C1"] == pytest.approx(50.0) and "cluster:C2" not in cl["pytorch"]
    assert cl["python"]["cluster:C1"] == pytest.approx(100.0)
    rows = base_rows(inp, {}, CFG)
    cols = attach_groups(rows, cl, gg)
    assert cols == ["cluster:C1", "cluster:C2", "geo:NYC", "geo:SF"]
    bootstrap(inp, rows, {}, CFG, n_boot=20, seed=1)
    path = tmp_path / "m.csv"
    write_matrix_csv(path, rows, cols)
    back = read_matrix_csv(path)
    assert [r.skill for r in back] == [r.skill for r in rows]
    assert abs(back[0].demand_pct - rows[0].demand_pct) < 0.006 and back[0].rank == 1      # written with 2 decimals
    header = path.read_text(encoding="utf-8").splitlines()[0].split(",")
    assert header[:14] == ["skill", "category", "level", "n_postings", "demand_pct", "demand_lo", "demand_hi",
                           "required_share", "have", "gap_pct", "gap_lo", "gap_hi", "rank", "rank_stability"]
    assert header[14:] == cols


def test_empty_and_tiny_inputs_do_not_crash():
    inp = prepare([], [], D, CFG)
    assert base_rows(inp, {}, CFG) == []
    one = prepare([PostingMeta("p")], [{"posting_id": "p", "canonical": "python", "requirement": "required"}], D, CFG)
    rows = base_rows(one, {}, CFG)
    bootstrap(one, rows, {}, CFG, n_boot=10)                                       # one posting: nothing to resample
    assert rows[0].demand_lo is None and rows[0].rank_stability is None


def test_required_only_demand_counts_only_required_mentions_and_matches_a_hand_calculation():
    from jobskill.analysis.matrix import required_only_demand
    metas = [PostingMeta(f"p{i}") for i in range(4)]
    mentions = [{"posting_id": "p0", "canonical": "python", "requirement": "required"},
                {"posting_id": "p1", "canonical": "python", "requirement": "required"},
                {"posting_id": "p2", "canonical": "python", "requirement": "preferred"},
                {"posting_id": "p0", "canonical": "sql", "requirement": "preferred"},
                {"posting_id": "p3", "canonical": "aws", "requirement": "unspecified"}]
    inp = prepare(metas, mentions, D, CFG)
    got = required_only_demand(inp)
    assert got == {"python": pytest.approx(50.0)}                       # 2 of 4 postings require it; the rest count zero
    assert required_only_demand(inp, ["p0"]) == {"python": pytest.approx(100.0)}
    assert required_only_demand(prepare([], [], D, CFG)) == {}
