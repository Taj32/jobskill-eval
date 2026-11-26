"""A synthetic dashboard bundle whose numbers mirror the real project results (shared by several tests)."""
from jobskill.dashboard import bundle as bd
from jobskill.dashboard import core


def rows_for(items, private):
    rows = []
    for skill, demand, lo, hi, have in items:
        r = {"skill": skill, "category": "tool", "level": "skill", "n_postings": int(demand * 3), "demand_pct": demand, "demand_lo": lo,
             "demand_hi": hi, "required_share": 0.5, "seg:healthcare": demand * 0.8, "req:required_only": demand * 0.5}
        if private:
            r.update(have=have, gap_pct=demand * (1 - have / 2), gap_lo=lo * (1 - have / 2), gap_hi=hi * (1 - have / 2), rank=0, rank_stability=1.0)
        rows.append(r)
    return rows


A = [("aws", 12.6, 8.3, 16.9, 0), ("c++", 16.7, 12.0, 21.0, 0.5), ("tensorflow", 12.3, 8.0, 17.0, 0.5), ("jax", 8.8, 5.2, 13.0, 0),
     ("typescript", 8.8, 5.0, 13.3, 0), ("python", 70.0, 63.0, 77.0, 2), ("sql", 30.0, 24.0, 36.0, 1), ("docker", 9.0, 6.0, 12.0, 1)]
B = [("excel", 23.3, 11.7, 36.7, 0), ("power bi", 23.1, 11.4, 36.9, 0), ("looker", 20.8, 9.7, 34.7, 0), ("r", 20.8, 8.3, 33.3, 0),
     ("sql", 60.0, 45.0, 75.0, 1), ("tableau", 15.0, 6.0, 26.0, 1), ("dbt", 8.0, 2.0, 16.0, 0)]
C = [("c++", 29.1, 25.0, 33.0, 0.5), ("aws", 21.5, 17.7, 25.6, 0), ("typescript", 18.3, 14.5, 22.0, 0), ("go", 17.8, 13.8, 21.7, 0),
     ("linux", 15.7, 12.3, 19.3, 0), ("docker", 12.0, 9.0, 15.0, 1), ("rest apis", 11.0, 8.0, 14.0, 0), ("ci/cd", 7.5, 5.0, 10.0, 1), ("python", 40.0, 35.0, 45.0, 2)]


def _m(p, r, f, n_gold, n_pred=300):
    return {"micro_precision": p, "micro_recall": r, "micro_f1": f, "macro_f1": 0.8, "requirement_accuracy": 0.7, "n_gold": n_gold, "n_pred": n_pred,
            "tp": 100, "fp": 50, "fn": 60, "unsupported_rate": 1 - p, "n_postings": 40,
            "ci95": {"micro_precision": [p - .04, p + .04], "micro_recall": [r - .04, r + .04], "micro_f1": [f - .04, f + .04]}}


def metrics_json():
    return {"results": {
        "e0": {"metrics": _m(.711, .350, .469, 1035), "closed": _m(.711, .933, .807, 388), "evidence": None, "version": "kw", "errors": {"most_missed": [["x", 3]]},
               "cost_latency": {"latency_s_per_1000": 26, "hosted_equivalent_usd_per_1000": 0.0}},
        "e2": {"metrics": _m(.862, .355, .502, 1035), "closed": _m(.931, .657, .770, 388), "evidence": {"failed": 20, "total": 360, "rate": 0.055}, "version": "m / e2_v2",
               "errors": {"most_missed": [], "most_over_extracted": []}, "cost_latency": {"latency_s_per_1000": 9000, "hosted_equivalent_usd_per_1000": 0.2}},
        "e3": {"metrics": _m(.878, .349, .499, 1035), "closed": _m(.943, .639, .762, 388), "evidence": {"failed": 40, "total": 470, "rate": 0.085}, "version": "m / e3",
               "errors": {}, "cost_latency": {}}}, "sensitivity": {"e2": {"spearman": .741, "jaccard_top_n": .538}}}


PROJECTS = [
    {"key": "aws_deploy", "name": "Deploy an existing project on AWS with CI/CD", "covers": ["aws", "docker", "ci/cd"], "sessions": 2, "artifact": "deployable"},
    {"key": "go_service", "name": "Small Go service on Linux", "covers": ["go", "linux", "docker", "rest apis"], "sessions": 3, "artifact": "deployable"},
    {"key": "tf_jax", "name": "TensorFlow and JAX model project", "covers": ["tensorflow", "jax"], "sessions": 3, "artifact": "eval"},
    {"key": "bi_dash", "name": "Power BI and Excel dashboard", "covers": ["power bi", "excel", "looker"], "sessions": 2, "artifact": "deployable"},
    {"key": "fhir_pg", "name": "FHIR to Postgres add-on", "covers": ["sql"], "sessions": 2, "artifact": "none"}]


def make_bundle(private=True):
    tracks = {"A": {"name": "MLE / DS / AI Engineer", "n_postings": 181, "coverage": 0.61, "clusters": {"weak": True, "k": 5}},
              "B": {"name": "Data Analyst", "n_postings": 36, "coverage": 0.61, "clusters": {"weak": True, "k": 6}},
              "C": {"name": "SWE / Data Engineer", "n_postings": 349, "coverage": 0.61, "clusters": {"weak": True, "k": 5}}}
    audit_rows = [{"verdict": "gold_miss"}] * 24 + [{"verdict": "normalization_error"}] * 3 + [{"verdict": "not_a_skill"}] * 2 + [{"verdict": "truly_absent"}]
    m = metrics_json()
    ev = bd.eval_bundle({**m, "results": {k: {**v} for k, v in m["results"].items()}}, audit_rows)
    ev["audit"] = bd.audit_bundle(audit_rows, 367, 59)
    funnel = bd.funnel_bundle(
        [("A", "date", "", 5000), ("A", "kept", "main", 181), ("A", "kept", "stretch", 69), ("A", "kept", "internship", 57),
         ("B", "kept", "main", 36), ("B", "kept", "stretch", 11), ("B", "kept", "internship", 6),
         ("C", "kept", "main", 349), ("C", "kept", "stretch", 228), ("C", "kept", "internship", 111)], ["date"], {"raw_postings": 27475, "companies": 190})
    b = core.Bundle(path=None, meta={"private": private, "generated": "2026-11-26", "source": "e2 / ollama:gpt-oss:20b / e2_v2", "tracks": tracks,
                                     "mapped_share": 0.61, "dictionary_skills": 295, "corpus": {"raw_postings": 27475, "companies": 190}},
                    matrices={"A": rows_for(A, private), "B": rows_for(B, private), "C": rows_for(C, private)}, eval=ev,
                    projects=bd.projects_bundle(PROJECTS), funnel=funnel)
    return b


def write_matrix_csv(path, rows):
    import csv
    cols = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def explorer_data():
    rows = [{"skill": "python", "gold": "required", "pred": "required", "status": "TP", "surface": "Python", "quote": "We use Python.", "audit": None},
            {"skill": "docker", "gold": None, "pred": "preferred", "status": "FP", "surface": "Docker", "quote": "Docker is a plus.", "audit": "gold_miss"},
            {"skill": "new:data labeling", "gold": "preferred", "pred": None, "status": "FN", "surface": None, "quote": "", "audit": None}]
    return {"extractor": "e2", "split": "test", "postings": [
        {"posting_id": "p1", "title": "ML Engineer", "company": "acme", "track": "A", "url": "https://example.com/1", "rows": rows},
        {"posting_id": "p2", "title": "Analyst", "company": "beta", "track": "B", "url": "", "rows": []}]}


def build_dir(tmp_path, private):
    """Write a complete bundle directory (as `build-report` would) and return its path."""
    from jobskill.dashboard import bundle as bd
    b = make_bundle(private=True)                     # rows with ratings; the writer strips them when private=False
    srcs = {}
    for t, rows in b.matrices.items():
        write_matrix_csv(tmp_path / f"src_{t}.csv", rows)
        srcs[t] = tmp_path / f"src_{t}.csv"
    meta = {**b.meta, "snapshot_date": "2026-11-25"}
    out = tmp_path / ("priv" if private else "pub")
    bd.write_bundle_dir(out, meta, b.eval, explorer_data(), bd.projects_bundle(PROJECTS), b.funnel, srcs, private,
                        {"summary.md": "stored summary", "model_card.md": "# Model card text", "data_statement.md": "# Data statement text"})
    return out
