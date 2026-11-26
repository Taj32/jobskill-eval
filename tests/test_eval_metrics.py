import pytest

from jobskill.config import ROOT
from jobskill.eval.data import (closed_view, drop_soft, e0_sets, evidence_failure, gold_sets, gold_surfaces,
                                mentions_to_sets, skill_category)
from jobskill.eval.metrics import error_tables, evaluate, false_positives, per_posting, prf, requirement_confusion
from jobskill.eval.sensitivity import bootstrap, compare, rank_gaps, spearman
from jobskill.extract.normalize import Dictionary, Entry
from jobskill.gap import PostingMeta
from jobskill.gold.labels import LabelStore

REAL = Dictionary.load(ROOT / "tests" / "fixtures" / "skills_seed.yaml")
CAT = lambda s: {"python": "language", "sql": "language", "aws": "cloud", "kafka": "data_infra"}.get(s, "unmapped")  # noqa: E731


# ---------------- prf / per-posting counts ----------------
def test_prf_edge_cases():
    assert prf(3, 1, 1) == (0.75, 0.75, 0.75)
    assert prf(0, 2, 3) == (0.0, 0.0, 0.0)           # predictions and gold exist, none match
    assert prf(0, 0, 3) == (None, 0.0, 0.0)          # gold exists, nothing predicted: F1 is 0, not undefined
    assert prf(0, 0, 0) == (None, None, None)


def test_per_posting_counts_with_requirement_correctness():
    gold = {"python": "required", "sql": "preferred", "aws": "required"}
    pred = {"python": "required", "sql": "required", "kafka": "required"}
    got = per_posting(gold, pred, CAT)
    assert got == {"language": [2, 0, 0, 1], "cloud": [0, 0, 1, 0], "data_infra": [0, 1, 0, 0]}  # tp,fp,fn,req_ok


# ---------------- evaluate (hand computed) ----------------
GOLD = {"p1": {"python": "required", "sql": "required", "aws": "preferred"}, "p2": {"python": "required", "kafka": "unspecified"}}
PRED = {"p1": {"python": "required", "sql": "preferred", "docker": "required"}, "p2": {"python": "required"}}


def test_evaluate_micro_macro_requirement_and_unsupported_rate():
    r = evaluate(GOLD, PRED, CAT, n_boot=0)
    # tp: p1 python, p1 sql, p2 python = 3; fp: docker(unmapped) = 1; fn: aws, kafka = 2
    assert (r["tp"], r["fp"], r["fn"]) == (3, 1, 2) and (r["n_gold"], r["n_pred"]) == (5, 4)
    assert r["micro_precision"] == pytest.approx(0.75) and r["micro_recall"] == pytest.approx(0.6)
    assert r["micro_f1"] == pytest.approx(2 * 0.75 * 0.6 / 1.35)
    assert r["requirement_accuracy"] == pytest.approx(2 / 3)     # python,python right; sql wrong level
    assert r["unsupported_rate"] == pytest.approx(0.25)
    lang = r["by_category"]["language"]
    assert (lang["tp"], lang["fp"], lang["fn"]) == (3, 0, 0) and lang["f1"] == 1.0
    assert r["by_category"]["cloud"]["f1"] == 0.0 and r["by_category"]["unmapped"]["fp"] == 1
    # macro over categories with gold support, excluding 'unmapped': language 1.0, cloud 0.0, data_infra 0.0
    assert r["macro_f1"] == pytest.approx(1 / 3) and r["n_postings"] == 2


def test_missing_prediction_counts_as_predicting_nothing_and_perfect_scores():
    assert evaluate(GOLD, {}, CAT, n_boot=0)["micro_recall"] == 0.0
    perfect = evaluate(GOLD, GOLD, CAT, n_boot=0)
    assert perfect["micro_f1"] == 1.0 and perfect["requirement_accuracy"] == 1.0 and perfect["unsupported_rate"] == 0.0


def test_bootstrap_is_seeded_brackets_the_point_estimate_and_skips_single_postings():
    r1, r2 = evaluate(GOLD, PRED, CAT, n_boot=300, seed=3), evaluate(GOLD, PRED, CAT, n_boot=300, seed=3)
    assert r1["ci95"] == r2["ci95"]
    lo, hi = r1["ci95"]["micro_f1"]
    assert lo <= r1["micro_f1"] <= hi or hi - lo > 0.2
    assert 0 <= lo <= hi <= 1
    assert evaluate({"p1": GOLD["p1"]}, PRED, CAT, n_boot=50)["ci95"] == {}       # one posting: no resampling


def test_error_tables_and_false_positive_list():
    t = error_tables(GOLD, PRED, top=5)
    assert t["most_missed"] == [("aws", 1), ("kafka", 1)] and t["most_over_extracted"] == [("docker", 1)]
    assert false_positives(GOLD, PRED) == [("p1", "docker")]


# ---------------- data: shared label space ----------------
D = Dictionary([Entry("python", "language", ["py"]), Entry("communication", "soft"), Entry("aws", "cloud")])


def test_mentions_to_sets_shared_space_strongest_requirement_soft_dropped_and_failed_evidence_ignored():
    ms = [
        {"posting_id": "p1", "surface": "Py", "canonical_guess": "python", "requirement": "preferred", "evidence_ok": True, "evidence_quote": "q1"},
        {"posting_id": "p1", "surface": "python", "canonical_guess": "", "requirement": "required", "evidence_ok": True, "evidence_quote": "q2"},
        {"posting_id": "p1", "surface": "FooDB", "canonical_guess": "foodb", "requirement": "required", "evidence_ok": True, "evidence_quote": "q3"},
        {"posting_id": "p1", "surface": "Communication", "canonical_guess": "", "requirement": "required", "evidence_ok": True, "evidence_quote": ""},
        {"posting_id": "p1", "surface": "AWS", "canonical_guess": "aws", "requirement": "required", "evidence_ok": False, "evidence_quote": ""},
        {"posting_id": "other", "surface": "python", "canonical_guess": "", "requirement": "required", "evidence_ok": True, "evidence_quote": ""},
    ]
    sets, meta = mentions_to_sets(ms, D, ["p1", "p2"])
    assert sets == {"p1": {"python": "required", "new:foodb": "required"}, "p2": {}}
    assert meta["p1"]["python"]["surface"] == "Py" and meta["p1"]["new:foodb"]["quote"] == "q3"
    assert evidence_failure(ms, ["p1"]) == (1, 5) and evidence_failure(ms, ["zzz"]) == (0, 0)


def test_gold_sets_use_pass_one_of_the_split_only_resolve_new_keys_and_drop_soft(tmp_path):
    s = LabelStore(tmp_path / "l.jsonl")
    s.add("t1", 1, "python", "required", surface="Python")
    s.add("t1", 1, "new:py", "preferred")                  # the dictionary knows "py" now
    s.add("t1", 1, "communication", "required")            # soft: dropped
    s.add("t1", 1, "new:zorb", "unspecified", surface="Zorb")
    s.mark_done("t1", 1)
    s.add("t1", 2, "aws", "required")                      # pass 2 never enters the gold set
    s.mark_done("t1", 2)
    s.add("d1", 1, "aws", "required")
    s.mark_done("d1", 1)
    s.add("t2", 1, "aws", "required")                      # not done: excluded
    labels, done = s.replay()
    sample = [{"posting_id": "t1", "split": "test"}, {"posting_id": "d1", "split": "dev"}, {"posting_id": "t2", "split": "test"}]
    # "python" (required) and the new key "py" (preferred) resolve to one skill: the strongest requirement wins
    assert gold_sets(labels, done, sample, D, "test") == {"t1": {"python": "required", "new:zorb": "unspecified"}}
    assert gold_sets(labels, done, sample, D, "dev") == {"d1": {"aws": "required"}}
    assert gold_surfaces(labels, "t1", D) == {"python": "Python", "new:zorb": "Zorb", "communication": "communication"}
    assert skill_category("new:zorb", D) == "unmapped" and skill_category("aws", D) == "cloud"
    assert drop_soft({"p": {"communication": "required", "aws": "required"}}, D) == {"p": {"aws": "required"}}


def test_e0_sets_find_skills_and_drop_soft():
    sets, meta = e0_sets({"p1": "Requirements\n- Python and AWS\nStrong communication"}, REAL)
    assert sets["p1"] == {"python": "required", "aws": "required"} and "communication" not in sets["p1"]
    assert meta["p1"]["python"]["quote"].startswith("- Python")


# ---------------- sensitivity ----------------
def test_spearman_known_values_and_ties():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert spearman([1, 2, 3, 4], [1, 3, 2, 4]) == pytest.approx(0.8)
    assert spearman([1, 1, 2, 3], [1, 1, 2, 3]) == pytest.approx(1.0)     # ties get average ranks
    assert spearman([1, 1, 1], [1, 2, 3]) is None and spearman([1], [1]) is None


CFG = {"w_req": {"required": 1.0, "preferred": 0.5, "unspecified": 0.3}, "w_company_target": 1.5,
       "w_company_healthcare": 1.0, "exclude_categories": ["soft"], "top_n": 30}
SD = Dictionary([Entry("python", "language"), Entry("aws", "cloud"), Entry("kafka", "data_infra"), Entry("docker", "tool")])
METAS = {p: PostingMeta(p) for p in ("p1", "p2", "p3")}
G = {"p1": {"aws": "required", "kafka": "required"}, "p2": {"aws": "required", "docker": "preferred"}, "p3": {"aws": "preferred"}}


def test_compare_identical_and_different_rankings_and_entering_exiting():
    gold = rank_gaps(G, METAS, {}, SD, CFG)
    same = compare(gold, rank_gaps(G, METAS, {}, SD, CFG), top_n=3)
    assert same["spearman"] == pytest.approx(1.0) and same["jaccard_top_n"] == 1.0 and same["entering"] == same["exiting"] == []
    other = {"p1": {"python": "required"}, "p2": {"python": "required", "aws": "required"}, "p3": {}}
    diff = compare(gold, rank_gaps(other, METAS, {}, SD, CFG), top_n=3)
    assert diff["spearman"] < 1.0 and "python" in diff["entering"] and {"kafka", "docker"} <= set(diff["exiting"])
    assert diff["jaccard_top_n"] == pytest.approx(len({"aws"}) / len({"aws", "kafka", "docker", "python"}))


def test_sensitivity_bootstrap_is_seeded_and_unknown_skills_are_ignored():
    ext = {"p1": {"aws": "required", "new:zzz": "required"}, "p2": {"aws": "required"}, "p3": {}}
    a = bootstrap(G, ext, METAS, {}, SD, CFG, 3, 60, 5)
    assert a == bootstrap(G, ext, METAS, {}, SD, CFG, 3, 60, 5)
    assert a["spearman_ci95"] is None or a["spearman_ci95"][0] <= a["spearman_ci95"][1]
    assert rank_gaps({"p1": {"new:zzz": "required"}}, METAS, {}, SD, CFG) == []


def test_closed_view_removes_only_new_keys_and_leaves_empty_postings_in_place():
    sets = {"p1": {"python": "required", "new:zorb": "preferred"}, "p2": {"new:only": "required"}}
    assert closed_view(sets) == {"p1": {"python": "required"}, "p2": {}}
    # the closed comparison is free of string-mismatch noise: perfect on dictionary skills even if `new:` keys differ
    gold = {"p1": {"python": "required", "new:data warehousing": "required"}}
    pred = {"p1": {"python": "required", "new:data warehouse": "required"}}
    assert evaluate(gold, pred, CAT, n_boot=0)["micro_f1"] == pytest.approx(0.5)          # open view: mismatch costs
    assert evaluate(closed_view(gold), closed_view(pred), CAT, n_boot=0)["micro_f1"] == 1.0


def test_requirement_confusion_counts_only_true_positives():
    gold = {"p1": {"python": "required", "sql": "required", "aws": "preferred", "kafka": "required"},
            "p2": {"python": "required"}}
    pred = {"p1": {"python": "required", "sql": "preferred", "aws": "preferred", "docker": "required"},
            "p2": {"python": "unspecified"}}
    assert requirement_confusion(gold, pred) == {"required": {"required": 1, "preferred": 1, "unspecified": 1},
                                                 "preferred": {"preferred": 1}}
    assert requirement_confusion(gold, {}) == {}


def test_unknown_skill_keys_are_normalized_symmetrically_so_trivial_variants_match():
    from jobskill.eval.data import normalize_new_keys, scoring_key
    assert scoring_key("new:Data Pipelines") == "new:data pipeline" == scoring_key("new:data-pipeline")
    assert scoring_key("new:redis") == "new:redis" and scoring_key("new:sas") == "new:sas"       # no mangling
    assert scoring_key("new:business") == "new:business" and scoring_key("new:analysis") == "new:analysis"
    assert scoring_key("python") == "python"                                                       # canonical untouched
    assert normalize_new_keys({"p": {"new:etl jobs": "preferred", "new:etl job": "required", "aws": "required"}}) == {
        "p": {"new:etl job": "required", "aws": "required"}}
    gold = {"p1": {"new:data pipelines": "required"}}
    pred, _ = mentions_to_sets([{"posting_id": "p1", "surface": "data-pipeline", "canonical_guess": "", "requirement": "required",
                                 "evidence_ok": True, "evidence_quote": "q"}], D, ["p1"])
    assert pred == {"p1": {"new:data pipeline": "required"}}
    assert evaluate(normalize_new_keys(gold), pred, CAT, n_boot=0)["micro_f1"] == 1.0


def test_evidence_details_follow_the_key_when_symmetric_normalization_renames_it():
    ms = [{"posting_id": "p1", "surface": "prompting skills", "canonical_guess": "", "requirement": "required",
           "evidence_ok": True, "evidence_quote": "Strong prompting skills"},
          {"posting_id": "p1", "surface": "Repositories and Factories", "canonical_guess": "", "requirement": "preferred",
           "evidence_ok": True, "evidence_quote": "knowledge of Repositories and Factories"}]
    sets, meta = mentions_to_sets(ms, D, ["p1"])
    assert sorted(sets["p1"]) == ["new:prompting skill", "new:repositories and factorie"]      # the stemmed keys
    for key in sets["p1"]:
        assert key in meta["p1"], key                                                         # ...and their evidence is found
    assert meta["p1"]["new:prompting skill"]["quote"] == "Strong prompting skills"
