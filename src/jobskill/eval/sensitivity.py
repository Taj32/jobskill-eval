"""Downstream sensitivity (spec s11): does the choice of extractor change the gap ranking?

Gap rankings are computed from gold labels and from each extractor on the same postings, with the same
weights and truth file; then compared by Spearman rho over gap scores, Jaccard@N of the top-N sets, and the
skills that enter or leave the top N. Bootstrap over postings gives confidence intervals.
"""
from __future__ import annotations

import random

from jobskill.extract.normalize import Dictionary
from jobskill.gap import GapRow, PostingMeta, compute_gaps


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1  # average rank for ties
        i = j + 1
    return ranks


def spearman(x: list[float], y: list[float]) -> float | None:
    n = len(x)
    if n < 2 or n != len(y):
        return None
    rx, ry = _ranks(x), _ranks(y)
    mx, my = sum(rx) / n, sum(ry) / n
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True)) / (sxx * syy) ** 0.5


def rank_gaps(sets: dict[str, dict[str, str]], metas: dict[str, PostingMeta], truth: dict[str, float],
              dictionary: Dictionary, cfg: dict) -> list[GapRow]:
    mentions = [{"posting_id": pid, "canonical": s, "requirement": r}
                for pid, skills in sets.items() for s, r in skills.items() if s in dictionary.entries]
    return compute_gaps([metas[p] for p in sets if p in metas], mentions, truth, dictionary, cfg)


def compare(gold_rows: list[GapRow], ext_rows: list[GapRow], top_n: int = 30) -> dict:
    g = {r.skill: r.gap_pct for r in gold_rows}
    e = {r.skill: r.gap_pct for r in ext_rows}
    skills = sorted(set(g) | set(e))
    rho = spearman([g.get(s, 0.0) for s in skills], [e.get(s, 0.0) for s in skills])
    top = lambda rows: [r.skill for r in rows if r.gap_pct > 0][:top_n]  # noqa: E731
    gt, et = set(top(gold_rows)), set(top(ext_rows))
    return {"spearman": rho, "jaccard_top_n": len(gt & et) / len(gt | et) if gt | et else None,
            "entering": sorted(et - gt), "exiting": sorted(gt - et), "n_gold_top": len(gt), "n_ext_top": len(et)}


def bootstrap(gold: dict, ext: dict, metas: dict[str, PostingMeta], truth: dict[str, float], dictionary: Dictionary,
              cfg: dict, top_n: int, n_boot: int, seed: int) -> dict:
    pids = sorted(gold)
    rnd = random.Random(seed)
    rhos: list[float] = []
    jacs: list[float] = []
    for _ in range(n_boot if len(pids) > 1 else 0):
        draw = [(f"{i}#{rnd.choice(pids)}") for i in range(len(pids))]  # unique ids, repeated postings allowed
        g2 = {d: gold[d.split("#", 1)[1]] for d in draw}
        e2 = {d: ext.get(d.split("#", 1)[1], {}) for d in draw}
        m2 = {d: metas[d.split("#", 1)[1]] for d in draw if d.split("#", 1)[1] in metas}
        m2 = {d: PostingMeta(d, v.is_target, v.employer_type) for d, v in m2.items()}
        res = compare(rank_gaps(g2, m2, truth, dictionary, cfg), rank_gaps(e2, m2, truth, dictionary, cfg), top_n)
        if res["spearman"] is not None:
            rhos.append(res["spearman"])
        if res["jaccard_top_n"] is not None:
            jacs.append(res["jaccard_top_n"])

    def ci(v: list[float]) -> tuple[float, float] | None:
        v = sorted(v)
        return (v[int(0.025 * len(v))], v[min(int(0.975 * len(v)), len(v) - 1)]) if v else None
    return {"spearman_ci95": ci(rhos), "jaccard_ci95": ci(jacs)}
