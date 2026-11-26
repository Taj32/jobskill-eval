"""Markdown for the final gap matrix and the cluster report."""
from __future__ import annotations

from jobskill.analysis.cluster import ClusterResult, cluster_name
from jobskill.analysis.matrix import MatrixRow


def _ci(v: float | None, lo: float | None, hi: float | None, nd: int = 1) -> str:
    if v is None:
        return "n/a"
    return f"{v:.{nd}f}" + (f" ({lo:.{nd}f}-{hi:.{nd}f})" if lo is not None and hi is not None else "")


def render_matrix_md(track: str, name: str, rows: list[MatrixRow], n_postings: int, n_selected: int, top_n: int,
                     n_boot: int, source: str, coverage: float | None) -> str:
    gaps = [r for r in rows if r.gap_pct > 0][:top_n]
    L = [f"# Gap matrix: Track {track} ({name})", "",
         f"Source: {source}. {n_postings} of {n_selected} main-stratum postings had a usable extraction. "
         + (f"{coverage:.0%} of extracted skill mentions mapped to the dictionary; the rest are excluded from this matrix. "
            if coverage is not None else "")
         + f"Intervals are 95% bootstrap CIs over postings ({n_boot} resamples, seeded). **Rank stability** is the share of "
           f"resamples in which a skill stays in the top {top_n} gaps: below about 0.7, treat its rank as uncertain.", "",
         f"## Top {top_n} gaps", "",
         "| # | Skill | Category | Demand % (CI) | Required share | Have | Gap (CI) | Stability | Postings |",
         "|--:|---|---|---|--:|--:|---|--:|--:|"]
    for r in gaps:
        skill = r.skill + (" (via child)" if r.level == "parent" else "")
        stab = "n/a" if r.rank_stability is None else f"{r.rank_stability:.2f}"
        L.append(f"| {r.rank} | {skill} | {r.category} | {_ci(r.demand_pct, r.demand_lo, r.demand_hi)} | {r.required_share:.2f} | "
                 f"{r.have:g} | {_ci(r.gap_pct, r.gap_lo, r.gap_hi)} | {stab} | {r.n_postings} |")
    L += ["", "## Highest demand (regardless of what you already have)", "",
          "| Skill | Demand % (CI) | Have | Gap rank |", "|---|---|--:|--:|"]
    for r in sorted(rows, key=lambda r: (-r.demand_pct, r.skill))[:15]:
        L.append(f"| {r.skill} | {_ci(r.demand_pct, r.demand_lo, r.demand_hi)} | {r.have:g} | {r.rank} |")
    return "\n".join(L) + "\n"


def render_clusters_md(track: str, name: str, res: ClusterResult, cluster_gaps: dict[str, list[MatrixRow]],
                       n_postings: int) -> str:
    L = [f"# Sub-role clusters: Track {track} ({name})", "",
         f"{n_postings} postings clustered on title words and canonical skills (TF-IDF, spherical k-means). "
         f"k was chosen by mean silhouette over {sorted(res.silhouettes) or 'n/a'}: "
         + ", ".join(f"k={k}: {v:.3f}" for k, v in sorted(res.silhouettes.items())) + ".", ""]
    if res.weak:
        L += [f"**Weak cluster structure** (best silhouette {max(res.silhouettes.values(), default=0):.2f} < 0.15, or too few "
              "postings). Treat these groups as a convenience for reading the data, not as real sub-roles.", ""]
    for c, size in res.sizes.items():
        L += [f"## {cluster_name(res, c)} ({size} postings)", ""]
        if res.title_words.get(c):
            L.append(f"Common title words: {', '.join(res.title_words[c])}")
        lab = res.labels.get(c, [])
        if lab:
            L.append("Over-represented skills (lift vs the whole track, share inside the cluster): "
                     + ", ".join(f"{s} ({lift:.1f}x, {share:.0%})" for s, lift, share in lab))
        top = [r for r in cluster_gaps.get(c, []) if r.gap_pct > 0][:8]
        if top:
            L += ["", "| Top gaps inside the cluster | Demand % | Have |", "|---|--:|--:|"]
            L += [f"| {r.skill} | {r.demand_pct:.1f} | {r.have:g} |" for r in top]
        L.append("")
    return "\n".join(L)
