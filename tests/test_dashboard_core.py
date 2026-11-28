import csv

import pytest

from jobskill.analysis.projects import load_projects, rank_projects, session_sensitivity
from jobskill.config import ROOT
from jobskill.dashboard import core
from jobskill.extract.normalize import Dictionary

ROWS = [
    {"skill": "aws", "category": "cloud", "level": "skill", "n_postings": 20, "demand_pct": 20.0, "demand_lo": 15.0, "demand_hi": 25.0,
     "required_share": 0.5, "cluster:C1": 40.0, "seg:healthcare": 10.0, "req:required_only": 12.0, "have": 0.0},
    {"skill": "python", "category": "language", "level": "skill", "n_postings": 80, "demand_pct": 60.0, "demand_lo": 50.0, "demand_hi": 70.0,
     "required_share": 0.8, "cluster:C1": 70.0, "geo:NYC": 55.0, "have": 2.0},
    {"skill": "sql", "category": "language", "level": "skill", "n_postings": 40, "demand_pct": 30.0, "demand_lo": 24.0, "demand_hi": 36.0,
     "required_share": 0.6, "cluster:C2": 50.0, "have": 1.0},
]


def test_gap_formula_intervals_ranks_and_the_viewers_own_skills():
    t = core.gap_table(ROWS, "all", {"python": 2.0, "sql": 0.5})
    by = {d["skill"]: d for d in t}
    assert by["python"]["gap"] == 0.0 and by["sql"]["gap"] == pytest.approx(30 * 0.75) and by["aws"]["gap"] == 20.0
    assert [d["skill"] for d in t] == ["sql", "aws", "python"] and [d["rank"] for d in t] == [1, 2, 3]     # 22.5 > 20.0 > 0
    assert by["sql"]["gap_lo"] == pytest.approx(24 * 0.75) and by["sql"]["gap_hi"] == pytest.approx(36 * 0.75)   # CI scales linearly
    assert by["python"]["demand_lo"] == 50.0 and by["python"]["have"] == 2.0
    nothing = core.gap_table(ROWS, "all", {})                            # no skills entered: gap equals demand
    assert [d["skill"] for d in nothing] == ["python", "sql", "aws"] and nothing[0]["gap"] == 60.0


def test_author_mode_uses_the_authors_ratings_and_the_public_data_never_needs_them():
    t = core.gap_table(ROWS, "all", {"python": 0.0}, author=True)
    assert {d["skill"]: d["have"] for d in t} == {"aws": 0.0, "python": 2.0, "sql": 1.0}
    public_rows = [{k: v for k, v in r.items() if k not in core.PRIVATE_COLS} for r in ROWS]
    pub = core.gap_table(public_rows, "all", {}, author=True)             # author flag with no ratings falls back to viewer input
    assert all(d["have"] == 0.0 for d in pub)


def test_lenses_use_group_demand_have_no_intervals_and_skip_skills_absent_from_the_lens():
    assert core.available_lenses(ROWS) == ["all", "cluster:C1", "cluster:C2", "seg:healthcare", "geo:NYC", "req:required_only"]
    t = core.gap_table(ROWS, "cluster:C1", {})
    assert [d["skill"] for d in t] == ["python", "aws"] and t[0]["demand"] == 70.0 and t[0]["demand_lo"] is None
    assert [d["skill"] for d in core.gap_table(ROWS, "req:required_only", {})] == ["aws"]
    assert core.lens_label("seg:healthcare") == "Healthcare employers" and core.lens_label("cluster:C2") == "Sub-role cluster C2"
    assert core.lens_label("req:required_only") == "Required skills only" and core.lens_label("geo:NYC") == "Location: NYC"
    names = {"C1": "C1: pytorch, llms"}
    assert core.lens_label("cluster:C1", names) == "Sub-role cluster C1: pytorch, llms" and core.lens_label("cluster:C2", names) == "Sub-role cluster C2"


def test_skill_options_and_have_map():
    assert core.skill_options({"A": ROWS, "B": [{"skill": "excel", "demand_pct": 99.0}]}) == ["excel", "python", "sql", "aws"]
    assert core.have_map({"Strong (shipped it)": ["python", "sql"], "Some exposure": ["sql", "aws"]}) == {"python": 2.0, "sql": 2.0, "aws": 0.5}


def test_matrix_csv_round_trip_with_numbers_blanks_and_a_bundle(tmp_path):
    with open(tmp_path / "gap_matrix_A.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["skill", "category", "level", "n_postings", "demand_pct", "demand_lo", "cluster:C1"])
        w.writerow(["aws", "cloud", "skill", "20", "20.0", "15.0", ""])
    (tmp_path / "meta.json").write_text('{"private": false, "tracks": {"A": {"name": "MLE"}}}', encoding="utf-8")
    (tmp_path / "summary.md").write_text("# hi", encoding="utf-8")
    b = core.load_bundle(tmp_path)
    assert b.tracks == ["A"] and b.track_name("A") == "MLE" and b.track_name("Z") == "Track Z"
    assert b.matrices["A"][0] == {"skill": "aws", "category": "cloud", "level": "skill", "n_postings": 20.0, "demand_pct": 20.0,
                                  "demand_lo": 15.0, "cluster:C1": None}
    assert not b.private and b.summary == "# hi" and b.eval == {} and core.load_bundle(tmp_path / "missing").matrices == {}


# ---------------------------------------------------------------- projects: the dashboard must equal the analysis
def test_dashboard_project_math_equals_the_analysis_modules_exactly(tmp_path):
    from jobskill.analysis.matrix import MatrixRow
    D = Dictionary.load(ROOT / "config" / "skills.yaml")
    projects = load_projects(ROOT / "config" / "projects.yaml", D)
    gaps = {"aws": 21.5, "docker": 9.0, "python": 0.0, "ci/cd": 7.5, "typescript": 18.3, "react": 6.0, "go": 17.8, "linux": 15.7,
            "rest apis": 11.0, "c++": 21.8, "tensorflow": 9.2, "jax": 8.8, "deep learning": 5.0, "excel": 23.3, "power bi": 23.1}
    rows = sorted((MatrixRow(skill=s, gap_pct=g) for s, g in gaps.items()), key=lambda r: -r.gap_pct)
    for i, r in enumerate(rows, 1):
        r.rank = i
    analysis = rank_projects(projects, rows, top=50)
    dash = core.project_values([{"key": p.key, "name": p.name, "covers": p.covers, "sessions": p.sessions, "artifact": p.artifact}
                                for p in projects], gaps)
    assert [r["key"] for r in analysis] == [r["key"] for r in dash]
    for a, d in zip(analysis, dash, strict=True):
        assert a["value"] == pytest.approx(d["value"]) and [s for s, _, _ in a["closes"]] == [s for s, _ in d["closes"]]
    plist = [{"key": p.key, "name": p.name, "covers": p.covers, "sessions": p.sessions, "artifact": p.artifact} for p in projects]
    assert core.session_robustness(plist, gaps, 300, 5) == session_sensitivity(projects, rows, 300, 5)       # same RNG stream


def test_explorer_summary_and_highlighting():
    posting = {"rows": [{"status": "TP"}, {"status": "TP"}, {"status": "FP"}, {"status": "FN"}, {"status": "FN"}, {"status": "FN"}]}
    s = core.explorer_summary(posting)
    assert (s["TP"], s["FP"], s["FN"]) == (2, 1, 3) and s["precision"] == pytest.approx(2 / 3) and s["recall"] == pytest.approx(2 / 5)
    assert core.explorer_summary({"rows": []})["precision"] is None
    hl = core.highlight_skills("We use Python, SQL and C++; not pythonic or Pythons.", ["python", "sql", "c++", ""])
    assert hl == "We use **Python**, **SQL** and **C++**; not pythonic or Pythons."


def test_find_data_an_explicit_setting_is_authoritative_and_the_search_order_is_private_first(tmp_path):
    def bundle(path):
        path.mkdir(parents=True)
        (path / "meta.json").write_text("{}", encoding="utf-8")
        return path
    repo = tmp_path / "repo"
    here = repo / "src" / "jobskill" / "dashboard"
    here.mkdir(parents=True)
    assert core.find_data(here, None) is None
    public = bundle(repo / "dashboard_data")
    assert core.find_data(here, None) == public                                  # a committed public bundle in the repo root
    private = bundle(repo / "dashboard_data_private")
    assert core.find_data(here, None) == private                                 # the private bundle wins when both exist
    beside = bundle(here / "dashboard_data")
    assert core.find_data(here, None) == beside                                  # a bundle next to the app (a Space) is first
    other = bundle(tmp_path / "somewhere")
    assert core.find_data(here, str(other)) == other                             # an explicit setting is used as given
    empty = tmp_path / "empty"
    empty.mkdir()
    assert core.find_data(here, str(empty)) is None                              # ...and NEVER falls back to another bundle
    assert core.find_data(here, str(tmp_path / "does-not-exist")) is None
