import csv

import pytest

from jobskill.extract.normalize import Dictionary, Entry
from jobskill.gap import PostingMeta, compute_gaps, render_gap_markdown, write_gap_csv

D = Dictionary([
    Entry("python", "language"), Entry("aws", "cloud"), Entry("sagemaker", "cloud", parent="aws"),
    Entry("communication", "soft"),
])
CFG = {"w_req": {"required": 1.0, "preferred": 0.5, "unspecified": 0.3}, "w_company_target": 1.5,
       "w_company_healthcare": 1.0, "exclude_categories": ["soft"], "top_n": 30}
POSTINGS = [PostingMeta("p1", is_target=True), PostingMeta("p2"), PostingMeta("p3"), PostingMeta("p4")]


def m(pid, canon, req):
    return {"posting_id": pid, "canonical": canon, "requirement": req}


MENTIONS = [
    m("p1", "python", "required"), m("p1", "sagemaker", "preferred"),
    m("p2", "python", "preferred"), m("p2", "communication", "required"),
    m("p3", "python", "unspecified"), m("p3", "aws", "required"),
    m("p3", "python", "required"),            # second mention in p3: strongest requirement wins, counted once
    m("pX", "python", "required"),            # posting outside the track: ignored
    m("p2", "not-in-dictionary", "required"),  # unknown canonical: ignored
]


def by(rows):
    return {r.skill: r for r in rows}


def test_demand_weights_have_and_gap_math():
    rows = by(compute_gaps(POSTINGS, MENTIONS, {"python": 2.0, "aws": 1.0}, D, CFG))
    total_w = 1.5 + 1 + 1 + 1
    py = rows["python"]
    # p1 required*1.5 + p2 preferred*1 + p3 required*1 (not 0.3: strongest mention wins)
    assert py.demand_pct == pytest.approx(100 * (1.5 + 0.5 + 1.0) / total_w)
    assert py.n_postings == 3 and py.required_share == pytest.approx(2 / 3)
    assert py.gap_pct == pytest.approx(0.0)  # have = 2 -> fully covered
    aws = rows["aws"]  # p3 direct (required) + p1 via sagemaker parent (preferred * 1.5)
    assert aws.demand_pct == pytest.approx(100 * (1.0 + 0.5 * 1.5) / total_w)
    assert aws.level == "skill" and aws.have == 1.0
    assert aws.gap_pct == pytest.approx(aws.demand_pct * 0.5)  # have 1 -> half discounted
    sm = rows["sagemaker"]
    assert sm.demand_pct == pytest.approx(100 * 0.5 * 1.5 / total_w) and sm.have == 0.0
    assert sm.gap_pct == pytest.approx(sm.demand_pct)  # missing from truth = 0


def test_soft_skills_excluded_parent_only_skill_is_labelled_and_ranking_order():
    rows = compute_gaps(POSTINGS, MENTIONS[:2], {}, D, CFG)  # only p1: python required, sagemaker preferred
    names = [r.skill for r in rows]
    assert "communication" not in names
    assert by(rows)["aws"].level == "parent"  # never mentioned directly, only via SageMaker
    assert names[0] == "python" and rows[0].gap_pct >= rows[1].gap_pct >= rows[2].gap_pct
    soft_on = compute_gaps(POSTINGS, MENTIONS, {}, D, dict(CFG, exclude_categories=[]))
    assert "communication" in [r.skill for r in soft_on]


def test_company_weights_target_and_healthcare_are_configurable():
    ps = [PostingMeta("a", employer_type="healthtech"), PostingMeta("b")]
    ms = [m("a", "python", "required")]
    off = by(compute_gaps(ps, ms, {}, D, CFG))["python"].demand_pct
    on = by(compute_gaps(ps, ms, {}, D, dict(CFG, w_company_healthcare=1.5)))["python"].demand_pct
    assert off == pytest.approx(50.0) and on == pytest.approx(100 * 1.5 / 2.5)


def test_empty_inputs_and_determinism(tmp_path):
    assert compute_gaps([], MENTIONS, {}, D, CFG) == []
    assert compute_gaps(POSTINGS, [], {}, D, CFG) == []
    a, b = compute_gaps(POSTINGS, MENTIONS, {}, D, CFG), compute_gaps(POSTINGS, MENTIONS, {}, D, CFG)
    assert [x.__dict__ for x in a] == [x.__dict__ for x in b]
    path = tmp_path / "g.csv"
    write_gap_csv(path, a)
    rows = list(csv.reader(open(path, encoding="utf-8")))
    assert rows[0][:3] == ["rank", "skill", "category"] and rows[1][0] == "1" and len(rows) == len(a) + 1
    md = render_gap_markdown("A", "MLE", 4, 5, a, 30, "e2 / m / v")
    assert "4 of 5 main-stratum" in md and "Preliminary" in md and "| 1 |" in md
