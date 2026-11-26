import csv
import random

import pytest
import yaml

from jobskill.analysis.hires import compare, profile_summary, read_hires, render_hires_md
from jobskill.analysis.matrix import MatrixRow, read_meta, write_meta
from jobskill.analysis.projects import (ProjectsError, decision_text, load_projects, modules_decision, rank_projects,
                                        render_projects_md, session_sensitivity)
from jobskill.analysis.sensitivity import BASELINE, build_variants, render_sensitivity_md, run_variants
from jobskill.config import ROOT
from jobskill.extract.normalize import Dictionary
from jobskill.gap import PostingMeta

D = Dictionary.load(ROOT / "tests" / "fixtures" / "skills_seed.yaml")
CFG = {"w_req": {"required": 1.0, "preferred": 0.5, "unspecified": 0.3}, "w_company_target": 1.5,
       "w_company_healthcare": 1.0, "exclude_categories": ["soft"], "top_n": 30}


def rows_for(gaps: dict[str, float]) -> list[MatrixRow]:
    rows = [MatrixRow(skill=s, gap_pct=g, demand_pct=g, level="skill") for s, g in gaps.items()]
    rows.sort(key=lambda r: -r.gap_pct)
    for i, r in enumerate(rows, 1):
        r.rank = i
    return rows


# ---------------- sensitivity ----------------
def corpus(n=60, seed=1):
    rnd = random.Random(seed)
    pool = ["python", "sql", "aws", "docker", "kubernetes", "pytorch", "airflow", "spark", "tableau", "excel"]
    metas = [PostingMeta(f"p{i}", is_target=i % 4 == 0, employer_type="healthtech" if i % 3 == 0 else "other") for i in range(n)]
    e2 = [{"posting_id": m.posting_id, "canonical": s, "requirement": rnd.choice(["required", "preferred", "unspecified"])}
          for m in metas for s in rnd.sample(pool, 4)]
    e0 = [x for x in e2 if rnd.random() < 0.6]
    return metas, e2, e0


def test_variants_cover_every_analysis_choice_and_the_baseline_is_compared_with_itself_nowhere():
    metas, e2, e0 = corpus()
    v = build_variants(metas, e2, e0, D, CFG)
    assert list(v) == [BASELINE, "E0 keyword extractor instead of E2", "E2 + E0 union", "equal requirement weights (all 1.0)",
                       "required skills only", "no company boost", "healthcare employers only"]
    rep = run_variants(v, {}, top_n=5, top_check=3)
    assert [r["variant"] for r in rep["results"]] == list(v)[1:] and BASELINE not in [r["variant"] for r in rep["results"]]
    by = {r["variant"]: r for r in rep["results"]}
    assert by["E2 + E0 union"]["n_postings"] == 60 and by["healthcare employers only"]["n_postings"] == 20
    assert all(-1 <= r["spearman"] <= 1 for r in rep["results"])
    assert not set(rep["robust"]) & set(rep["fragile"])                  # each top-3 skill is one or the other
    assert len(rep["robust"]) + len(rep["fragile"]) == 3


def test_identical_inputs_give_perfect_agreement_and_a_changed_weight_changes_the_ranking():
    metas, e2, _ = corpus()
    same = build_variants(metas, e2, e2, D, CFG)                      # E0 == E2 and union == E2
    rep = run_variants(same, {}, top_n=5)
    by = {r["variant"]: r for r in rep["results"]}
    assert by["E0 keyword extractor instead of E2"]["spearman"] == pytest.approx(1.0)
    assert by["E2 + E0 union"]["jaccard"] == 1.0 and by["E2 + E0 union"]["entering"] == []
    assert by["required skills only"]["spearman"] < 1.0                # a real change in weights moves the ranking


def test_healthcare_variant_is_skipped_when_too_few_postings_and_markdown_renders():
    metas = [PostingMeta(f"p{i}") for i in range(12)]
    mentions = [{"posting_id": m.posting_id, "canonical": "python", "requirement": "required"} for m in metas]
    v = build_variants(metas, mentions, mentions, D, CFG)
    assert "healthcare employers only" not in v
    md = render_sensitivity_md("A", "MLE", run_variants(v, {}, top_n=5))
    for needle in ("# Sensitivity: Track A", "| E0 keyword extractor", "Robust top-10", "Fragile top-10", "Spearman"):
        assert needle in md, needle


# ---------------- projects ----------------
def write_projects(tmp_path, projects):
    p = tmp_path / "projects.yaml"
    p.write_text(yaml.safe_dump({"projects": projects}), encoding="utf-8")
    return p


GOOD = {"key": "a", "name": "A", "covers": ["python", "aws"], "sessions": 2, "artifact": "deployable"}


def test_project_value_formula_credibility_and_ordering(tmp_path):
    projects = load_projects(write_projects(tmp_path, [
        GOOD, {"key": "b", "name": "B", "covers": ["python", "aws"], "sessions": 2, "artifact": "none"},
        {"key": "c", "name": "C", "covers": ["sql"], "sessions": 1, "artifact": "eval"}]), D)
    rows = rows_for({"python": 10.0, "aws": 6.0, "sql": 5.0, "docker": 4.0})
    ranked = rank_projects(projects, rows)
    by = {r["key"]: r for r in ranked}
    assert by["a"]["value"] == pytest.approx((10 + 6) * 1.5 / 2)         # 12.0
    assert by["b"]["value"] == pytest.approx((10 + 6) * 1.0 / 2)         # 8.0: same skills, no deployable artifact
    assert by["c"]["value"] == pytest.approx(5 * 1.5 / 1)                # 7.5
    assert [r["key"] for r in ranked] == ["a", "b", "c"]
    assert [s for s, _, _ in by["a"]["closes"]] == ["python", "aws"] and by["a"]["closes"][0][2] == 1
    zero = rank_projects(projects, rows_for({"docker": 3.0}))
    assert all(r["value"] == 0 and r["closes"] == [] and r["no_demand"] for r in zero)
    assert len(rank_projects(projects, rows, top=2)) == 2


def test_project_file_errors_are_all_reported_at_once(tmp_path):
    bad = write_projects(tmp_path, [
        {"key": "x", "name": "X", "covers": ["python", "not a skill"], "sessions": 2, "artifact": "deployable"},
        {"key": "x", "name": "dup", "covers": ["sql"], "sessions": 0, "artifact": "magic"},
        {"key": "y", "name": "Y", "covers": [], "sessions": 1, "artifact": "none"}])
    with pytest.raises(ProjectsError) as e:
        load_projects(bad, D)
    msg = str(e.value)
    for needle in ("not a skill", "duplicate project key", "sessions must be > 0", "artifact must be one of", "covers nothing"):
        assert needle in msg, needle


def test_the_shipped_projects_file_is_valid_against_the_shipped_dictionary():
    live = Dictionary.load(ROOT / "config" / "skills.yaml")
    projects = load_projects(ROOT / "config" / "projects.yaml", live)
    assert len(projects) >= 10 and len({p.key for p in projects}) == len(projects)
    assert {"clinical_rag_aws", "claims_dbt_airflow", "fhir_postgres_addon"} <= {p.key for p in projects}   # the spec's seeds


def test_modules_are_justified_only_by_a_top_15_gap_in_some_track():
    in_top = rows_for({f"s{i}": 100 - i for i in range(20)} | {"dbt": 1.0})
    for r in in_top:
        if r.skill == "dbt":
            r.rank = 40
    aws_top = rows_for({"aws": 50.0, "python": 10.0})
    dec = modules_decision({"A": aws_top, "C": in_top})
    assert dec["M2"]["justified"] and dec["M2"]["ranks"] == {"A": 1, "C": None}
    assert not dec["M1"]["justified"] and dec["M1"]["ranks"] == {"A": None, "C": 40}
    md = render_projects_md({"A": rank_projects([], aws_top)}, dec, {"A": "MLE"}, 15)
    assert "DO IT" in md and "skip" in md and "Optional modules" in md


# ---------------- real hires ----------------
def write_hires(tmp_path, rows):
    p = tmp_path / "hires.csv"
    cols = ["profile_id", "track", "employer", "employer_type", "current_title", "start_month", "grad_year", "degree_level",
            "n_internships", "n_coops", "has_publication", "certifications", "skills_listed", "project_types", "notes"]
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})
    return p


def test_hire_prevalence_flags_wish_list_and_hidden_signals_and_skips_the_template_example(tmp_path):
    hires = [{"profile_id": "A01", "track": "A", "employer": "Example Health AI", "skills_listed": "python;sql"}]
    for i in range(10):
        hires.append({"profile_id": f"A{i + 2:02d}", "track": "A", "employer": "Real Co", "degree_level": "masters",
                      "n_internships": "2", "n_coops": "1", "has_publication": "yes" if i < 2 else "no",
                      "certifications": "aws saa" if i < 4 else "", "project_types": "rag app",
                      "skills_listed": "Python; PyTorch, k8s;frobnicate" if i < 8 else "python;sql"})
    hires += [{"profile_id": "B01", "track": "b", "employer": "H", "skills_listed": "excel;sql"}]
    got = read_hires(write_hires(tmp_path, hires))
    assert len(got) == 11 and "Example Health AI" not in {h["employer"] for h in got}
    summ = profile_summary(got, D)
    a = summ["A"]
    assert a["n"] == 10 and a["prevalence"]["python"] == 1.0 and a["prevalence"]["kubernetes"] == 0.8     # k8s -> kubernetes
    assert a["unknown"]["frobnicate"] == 8 and a["publication_share"] == 0.2
    assert a["mean_internships"] == 2.0 and a["mean_coops"] == 1.0 and a["certifications"]["aws saa"] == 4
    assert a["degrees"]["masters"] == 10 and summ["B"]["n"] == 1                                         # track letters normalized
    demand = rows_for({"python": 20.0, "airflow": 9.0, "pytorch": 2.0, "sql": 12.0})
    table = {r["skill"]: r for r in compare(a, demand)}
    assert table["airflow"]["flag"] == "wish-list" and table["airflow"]["hire_pct"] == 0.0               # asked for, nobody lists it
    assert table["kubernetes"]["flag"] == "hidden signal" and table["kubernetes"]["demand_pct"] == 0.0   # listed, never asked
    assert table["python"]["flag"] == "" and table["pytorch"]["flag"] == "hidden signal"
    md = render_hires_md("A", a, list(table.values()))
    for needle in ("Wish-list", "Hidden signals", "airflow", "no p-values", "frobnicate", "aws saa (4)"):
        assert needle in md, needle
    assert "Only 1 profiles" in render_hires_md("B", summ["B"], [])


def test_hires_file_without_the_template_columns_is_rejected(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("name,skills\nx,python\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_hires(p)


# ---------------- session sensitivity and borderline modules ----------------
def three_projects(tmp_path):
    return load_projects(write_projects(tmp_path, [
        {"key": "big", "name": "Big", "covers": ["python", "aws"], "sessions": 2, "artifact": "deployable"},
        {"key": "mid", "name": "Mid", "covers": ["sql"], "sessions": 2, "artifact": "none"},
        {"key": "twin_a", "name": "TA", "covers": ["docker"], "sessions": 3, "artifact": "none"},
        {"key": "twin_b", "name": "TB", "covers": ["docker"], "sessions": 3, "artifact": "none"}]), D)


def test_a_dominant_project_stays_first_under_session_guesses_and_near_ties_split(tmp_path):
    projects = three_projects(tmp_path)
    rows = rows_for({"python": 30.0, "aws": 30.0, "sql": 2.0, "docker": 2.0})
    st = session_sensitivity(projects, rows, n=500, seed=1)
    assert st["big"]["top1"] == 1.0 and st["big"]["top3"] == 1.0              # 90 vs 1.3: no plausible session guess flips it
    assert 0.0 < st["twin_a"]["top3"] <= 1.0 and st["mid"]["top1"] == 0.0
    # two identical projects (value 10 each) far above the rest: they split the #1 spot about evenly
    tie = session_sensitivity(projects, rows_for({"python": 1.0, "aws": 1.0, "sql": 2.0, "docker": 30.0}), n=2000, seed=2)
    assert 0.35 < tie["twin_a"]["top1"] < 0.65 and 0.35 < tie["twin_b"]["top1"] < 0.65
    assert tie["big"]["top1"] == 0.0 and tie["twin_a"]["top3"] == 1.0
    assert abs(sum(v["top1"] for v in tie.values()) - 1.0) < 1e-9
    assert session_sensitivity(projects, rows, n=500, seed=1) == st                     # seeded
    assert session_sensitivity([], rows) == {}


def test_a_module_supported_only_by_a_cutoff_rank_in_a_small_track_is_flagged_borderline():
    def with_rank(skill, rank):
        rows = rows_for({f"s{i}": 100 - i for i in range(40)})
        rows.append(MatrixRow(skill=skill, gap_pct=1.0, rank=rank, level="skill"))
        return rows
    rows = {"A": with_rank("dbt", 27), "B": with_rank("dbt", 15), "C": with_rank("dbt", 32)}
    sizes = {"A": 181, "B": 36, "C": 349}
    d = modules_decision(rows, 15, sizes)["M1"]
    assert d["justified"] and d["borderline"] and "#15 in Track B (36 postings)" in d["note"]
    assert decision_text(d).startswith("BORDERLINE") and "lean skip" in decision_text(d)
    # the same rank in a LARGE track is not borderline; a clearly top rank is not borderline either
    assert not modules_decision(rows, 15, {"A": 181, "B": 300, "C": 349})["M1"]["borderline"]
    strong = {"A": with_rank("aws", 1), "B": with_rank("aws", 6)}
    aws = modules_decision(strong, 15, {"A": 181, "B": 36})["M2"]
    assert aws["justified"] and not aws["borderline"] and decision_text(aws) == "DO IT"
    nothing = modules_decision({"A": with_rank("dbt", 27)}, 15, {"A": 181})["M1"]
    assert not nothing["justified"] and decision_text(nothing) == "skip"


def test_projects_markdown_shows_session_robustness_and_the_borderline_decision(tmp_path):
    projects = three_projects(tmp_path)
    rows = rows_for({"python": 30.0, "aws": 30.0, "sql": 2.0, "docker": 2.0})
    ranked = {"A": rank_projects(projects, rows)}
    stab = {"A": session_sensitivity(projects, rows, n=200, seed=3)}
    dec = modules_decision({"A": rows}, 15, {"A": 36})
    md = render_projects_md(ranked, dec, {"A": "MLE"}, 15, stab)
    for needle in ("#1 / top-3 if sessions are off by up to 50%", "| 100% / 100% |", "BORDERLINE means"):
        assert needle in md, needle
    assert "n/a" in render_projects_md(ranked, dec, {"A": "MLE"}, 15)                 # works without the sensitivity data


def test_gap_meta_round_trips_and_a_missing_file_is_empty(tmp_path):
    write_meta(tmp_path / "x" / "gap_meta.json", {"A": {"n_postings": 181, "coverage": 0.61}})
    assert read_meta(tmp_path / "x" / "gap_meta.json") == {"A": {"n_postings": 181, "coverage": 0.61}}
    assert read_meta(tmp_path / "nope.json") == {}
