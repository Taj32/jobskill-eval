from jobskill.analysis.cluster import ClusterResult
from jobskill.analysis.matrix import MatrixRow
from jobskill.analysis.report import render_clusters_md, render_matrix_md


def row(skill, rank, gap, **kw):
    base = dict(skill=skill, category="tool", level="skill", n_postings=10, demand_pct=gap, demand_lo=gap - 1, demand_hi=gap + 1,
                required_share=0.5, have=0.0, gap_pct=gap, gap_lo=gap - 1, gap_hi=gap + 1, rank=rank, rank_stability=0.9)
    base.update(kw)
    return MatrixRow(**base)


def test_matrix_markdown_has_intervals_stability_parent_marker_and_a_coverage_note():
    rows = [row("aws", 1, 20.0), row("sagemaker", 2, 10.0, level="parent", rank_stability=0.55),
            row("excel", 3, 0.0, have=2.0, gap_pct=0.0, demand_pct=15.0, demand_lo=14.0, demand_hi=16.0), row("c++", 4, 5.0, rank_stability=None)]
    md = render_matrix_md("A", "MLE", rows, 181, 181, 30, 1000, "e2 / m / v", 0.62)
    for needle in ("# Gap matrix: Track A (MLE)", "181 of 181 main-stratum postings", "62% of extracted skill mentions",
                   "1000 resamples", "| 1 | aws | tool | 20.0 (19.0-21.0) |", "sagemaker (via child)", "| 0.55 |", "n/a",
                   "Highest demand", "| excel | 15.0 (14.0-16.0) | 2 | 3 |"):
        assert needle in md, needle
    top = md.split("## Highest demand")[0]
    assert "excel" not in top                                     # a skill with no gap is not in the gap table


def test_cluster_markdown_reports_silhouettes_labels_and_warns_when_weak():
    res = ClusterResult(3, {"p1": "C1", "p2": "C2"}, {3: 0.31, 4: 0.28}, {"C1": 20, "C2": 12},
                        labels={"C1": [("pytorch", 3.2, 0.7)], "C2": []}, title_words={"C1": ["machine", "learning"], "C2": ["data"]})
    md = render_clusters_md("A", "MLE", res, {"C1": [row("aws", 1, 9.0)], "C2": []}, 32)
    for needle in ("k=3: 0.310", "k=4: 0.280", "C1: pytorch (20 postings)", "pytorch (3.2x, 70%)", "| aws | 9.0 | 0 |",
                   "C2: data (12 postings)"):
        assert needle in md, needle
    assert "Weak cluster structure" not in md
    weak = ClusterResult(3, {}, {3: 0.05}, {"C1": 5}, weak=True)
    assert "Weak cluster structure" in render_clusters_md("B", "DA", weak, {}, 5)
