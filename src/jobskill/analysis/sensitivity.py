"""Sensitivity of the final gap ranking to the analysis choices (spec s7/s11): extractor, requirement weights,
company boost, healthcare-only. Each variant is compared with the baseline by Spearman rho, Jaccard@N of the top-N
gap sets, and the skills that enter or leave the top N. Point estimates only (the baseline carries the bootstrap)."""
from __future__ import annotations

from jobskill.analysis.matrix import MatrixInput, MatrixRow, base_rows, prepare
from jobskill.eval.sensitivity import compare
from jobskill.extract.normalize import Dictionary
from jobskill.gap import HEALTHCARE_TYPES, PostingMeta

BASELINE = "baseline"


def build_variants(metas: list[PostingMeta], e2_mentions: list[dict], e0_mentions: list[dict], dictionary: Dictionary,
                   cfg: dict) -> dict[str, tuple[MatrixInput, dict]]:
    base = prepare(metas, e2_mentions, dictionary, cfg)
    out: dict[str, tuple[MatrixInput, dict]] = {BASELINE: (base, cfg)}
    out["E0 keyword extractor instead of E2"] = (prepare(metas, e0_mentions, dictionary, cfg), cfg)
    out["E2 + E0 union"] = (prepare(metas, e2_mentions + e0_mentions, dictionary, cfg), cfg)
    out["equal requirement weights (all 1.0)"] = (base, dict(cfg, w_req=dict.fromkeys(cfg["w_req"], 1.0)))
    out["required skills only"] = (base, dict(cfg, w_req={"required": 1.0, "preferred": 0.0, "unspecified": 0.0}))
    flat = dict(cfg, w_company_target=1.0, w_company_healthcare=1.0)
    out["no company boost"] = (prepare(metas, e2_mentions, dictionary, flat), flat)
    healthcare = [m for m in metas if m.employer_type in HEALTHCARE_TYPES]
    if len(healthcare) >= 8:
        out["healthcare employers only"] = (prepare(healthcare, e2_mentions, dictionary, cfg), cfg)
    return out


def run_variants(variants: dict[str, tuple[MatrixInput, dict]], truth: dict[str, float], top_n: int = 30,
                 top_check: int = 10) -> dict:
    """{results: [row per variant], robust: [...], fragile: [...]} where robust = baseline top-`top_check` skills that stay
    inside the top N in EVERY variant."""
    base_inp, base_cfg = variants[BASELINE]
    base = base_rows(base_inp, truth, base_cfg)
    tops: dict[str, set[str]] = {}
    results = []
    for name, (inp, cfg) in variants.items():
        rows = base_rows(inp, truth, cfg)
        tops[name] = {r.skill for r in _top(rows, top_n)}
        if name == BASELINE:
            continue
        cmp = compare(base, rows, top_n)
        results.append({"variant": name, "n_postings": len(inp.posting_ids), "spearman": cmp["spearman"],
                        "jaccard": cmp["jaccard_top_n"], "entering": cmp["entering"], "exiting": cmp["exiting"]})
    head = [r.skill for r in _top(base, top_check)]
    robust = [s for s in head if all(s in t for t in tops.values())]
    return {"results": results, "robust": robust, "fragile": [s for s in head if s not in robust],
            "n_baseline_postings": len(base_inp.posting_ids), "top_n": top_n}


def _top(rows: list[MatrixRow], n: int) -> list[MatrixRow]:
    return [r for r in rows if r.gap_pct > 0][:n]


def _f(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.2f}"


def render_sensitivity_md(track: str, name: str, report: dict) -> str:
    n = report["top_n"]
    L = [f"# Sensitivity: Track {track} ({name})", "",
         f"{report['n_baseline_postings']} postings. Each row changes ONE analysis choice and compares the resulting gap ranking "
         f"with the baseline (E2 extractions, configured weights). Spearman rho is computed over all skills' gap scores; "
         f"Jaccard@{n} compares the top-{n} sets.", "",
         f"| Variant | Postings | Spearman vs baseline | Jaccard@{n} | Enter top {n} | Leave top {n} |", "|---|--:|--:|--:|---|---|"]
    for r in report["results"]:
        L.append(f"| {r['variant']} | {r['n_postings']} | {_f(r['spearman'])} | {_f(r['jaccard'])} | "
                 f"{', '.join(r['entering'][:8]) or '-'} | {', '.join(r['exiting'][:8]) or '-'} |")
    L += ["", f"**Robust top-10** (inside the top {n} under every variant): {', '.join(report['robust']) or 'none'}", "",
          f"**Fragile top-10** (drop out under at least one variant): {', '.join(report['fragile']) or 'none'}", ""]
    return "\n".join(L)
