import csv

import pytest

from jobskill.dashboard import bundle as bd


def test_wilson_matches_hand_values_and_edge_cases():
    lo, hi = bd.wilson(1, 30)
    assert abs(lo - 0.0059) < 1e-3 and abs(hi - 0.1667) < 1e-3
    lo, hi = bd.wilson(27, 30)
    assert abs(lo - 0.744) < 2e-3 and abs(hi - 0.965) < 2e-3
    assert bd.wilson(0, 0) == (0.0, 1.0) and bd.wilson(0, 20)[0] == 0.0 and bd.wilson(20, 20)[1] == 1.0


def test_public_matrix_copy_drops_the_authors_ratings_and_private_keeps_them(tmp_path):
    src = tmp_path / "m.csv"
    with open(src, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["skill", "demand_pct", "have", "gap_pct", "gap_lo", "gap_hi", "rank", "rank_stability", "cluster:C1"])
        w.writerow(["aws", "20.0", "0.5", "15.0", "10", "20", "1", "0.9", "30.0"])
    assert bd.copy_matrix(src, tmp_path / "pub" / "m.csv", private=False) == 1
    pub = (tmp_path / "pub" / "m.csv").read_text(encoding="utf-8").splitlines()
    assert pub[0] == "skill,demand_pct,cluster:C1" and pub[1] == "aws,20.0,30.0"
    bd.copy_matrix(src, tmp_path / "priv.csv", private=True)
    assert (tmp_path / "priv.csv").read_text(encoding="utf-8").splitlines()[0].startswith("skill,demand_pct,have,gap_pct")


def test_audit_bundle_counts_intervals_and_what_they_imply_for_precision():
    rows = [{"verdict": "gold_miss"}] * 24 + [{"verdict": "normalization_error"}] * 3 + [{"verdict": "not_a_skill"}] * 2 + [{"verdict": "truly_absent"}]
    rows += [{"verdict": ""}]                                                  # an unjudged row is ignored
    a = bd.audit_bundle(rows, tp=367, fp=59)
    assert a["judged"] == 30 and a["sampled"] == 31 and a["counts"]["gold_miss"] == 24 and a["shares"]["truly_absent"] == pytest.approx(1 / 30)
    assert a["precision_measured"] == pytest.approx(367 / 426) and abs(a["precision_if_supported_correct"] - 0.986) < 0.001
    assert a["fabrication_share_of_all_predictions"] == pytest.approx(59 * (1 / 30) / 426)
    lo, hi = a["fabrication_ci_of_all_predictions"]
    assert lo < a["fabrication_share_of_all_predictions"] < hi and abs(hi - 0.0230) < 0.001
    assert bd.audit_bundle([{"verdict": ""}], 1, 1) is None


def metrics_json():
    def m(p, r, f, n=100):
        return {"micro_precision": p, "micro_recall": r, "micro_f1": f, "macro_f1": 0.5, "requirement_accuracy": 0.7, "n_gold": n, "n_pred": 90,
                "tp": 60, "fp": 30, "fn": 40, "unsupported_rate": 1 - p, "n_postings": 40, "ci95": {"micro_precision": [p - .05, p + .05], "micro_f1": [f - .05, f + .05]}}
    return {"results": {"e0": {"metrics": m(0.7, 0.9, 0.8), "closed": m(0.7, 0.9, 0.8, 40), "evidence": None, "errors": {"most_missed": [["x", 3]] * 12},
                                "cost_latency": {"latency_s_per_1000": 26.0, "hosted_equivalent_usd_per_1000": 0.0}, "version": "kw"},
                       "e2": {"metrics": m(0.86, 0.35, 0.5), "closed": m(0.93, 0.65, 0.77, 40), "evidence": {"failed": 3, "total": 50, "rate": 0.06},
                              "errors": {"most_missed": [], "most_over_extracted": [["y", 2]]}, "version": "m / v"}},
            "sensitivity": {"e2": {"spearman": 0.74, "jaccard_top_n": 0.54, "spearman_ci95": [0.6, 0.85], "jaccard_ci95": None}}}


def test_eval_bundle_extracts_open_and_closed_views_evidence_sensitivity_and_audit():
    out = bd.eval_bundle(metrics_json(), [{"verdict": "gold_miss"}] * 9 + [{"verdict": "truly_absent"}], kappa={"k": 1})
    e0, e2 = out["extractors"]["e0"], out["extractors"]["e2"]
    assert e0["label"] == "E0 keyword search" and e0["evidence_fail"] is None and len(e0["most_missed"]) == 10
    assert e2["open"]["f1"] == 0.5 and e2["closed"]["f1"] == 0.77 and all(abs(a - b) < 1e-9 for a, b in zip(e2["open"]["ci"]["precision"], [0.81, 0.91], strict=True))
    assert e2["evidence_fail"] == 0.06 and e2["unsupported"] == pytest.approx(0.14)
    assert out["n_postings"] == 40 and out["n_gold_pairs"] == 100 and out["gold_in_dictionary"] == 0.4
    assert out["sensitivity"]["e2"] == {"spearman": 0.74, "jaccard": 0.54, "spearman_ci": [0.6, 0.85], "jaccard_ci": None}
    assert out["audit"]["extractor"] == "e2" and out["audit"]["false_positives_total"] == 30 and out["kappa"] == {"k": 1}
    assert bd.eval_bundle(metrics_json())["audit"] is None and bd.eval_bundle({})["extractors"] == {}


def test_explorer_marks_tp_fp_fn_attaches_quotes_and_audit_verdicts_and_orders_rows():
    postings = {"p1": {"title": "ML Eng", "company": "acme", "track": "A", "url": "u"}, "p2": {"title": "Empty", "track": "B"}}
    gold = {"p1": {"python": "required", "sql": "preferred", "aws": "required"}}
    pred = {"p1": {"python": "required", "docker": "preferred", "sql": "required"}}
    meta = {"p1": {"python": {"surface": "Python", "quote": "We use Python"}, "docker": {"surface": "Docker", "quote": "q" * 300}}}
    out = bd.explorer_bundle(postings, gold, pred, meta, {("p1", "docker"): "gold_miss"})
    p1 = out["postings"][0]
    assert [(r["skill"], r["status"]) for r in p1["rows"]] == [("python", "TP"), ("sql", "TP"), ("docker", "FP"), ("aws", "FN")]
    by = {r["skill"]: r for r in p1["rows"]}
    assert by["python"]["quote"] == "We use Python" and by["docker"]["audit"] == "gold_miss" and len(by["docker"]["quote"]) == 200
    assert by["sql"]["gold"] == "preferred" and by["sql"]["pred"] == "required" and by["aws"]["pred"] is None and by["aws"]["quote"] == ""
    assert out["postings"][1]["rows"] == [] and p1["title"] == "ML Eng"


def test_funnel_bundle_remaining_counts_after_each_stage_and_kept_strata():
    stages = ["date", "geo", "dedupe"]
    rows = [("A", "date", "", 100), ("A", "geo", "", 40), ("A", "dedupe", "", 10), ("A", "kept", "main", 30), ("A", "kept", "stretch", 15),
            ("A", "kept", "internship", 5)]
    f = bd.funnel_bundle(rows, stages, {"raw_postings": 100})
    t = f["tracks"]["A"]
    assert t["total"] == 200 and t["remaining"] == {"date": 100, "geo": 60, "dedupe": 50} and t["kept_total"] == 50
    assert t["kept"] == {"main": 30, "stretch": 15, "internship": 5} and f["corpus"] == {"raw_postings": 100}
    assert bd.projects_bundle([{"key": "k", "name": "n", "covers": ("a",), "sessions": 2, "artifact": "none"}]) == {
        "projects": [{"key": "k", "name": "n", "covers": ["a"], "sessions": 2.0, "artifact": "none", "notes": ""}]}
