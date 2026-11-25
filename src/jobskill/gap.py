"""Gap scoring (spec s8). demand and gap are plain arithmetic: the LLM only decides which skills
were detected; it never sees the truth file.

    w_req:     required 1.0, preferred 0.5, unspecified 0.3          (config/gap.yaml)
    w_company: 1.5 for is_target employers, else 1.0
    demand(s)  = sum_p w_req(p,s) * w_company(p) / sum_p w_company(p)
    gap(s)     = demand(s) * (1 - have(s)/2)           have in {0, 0.5, 1, 2}; missing = 0

A posting counts once per skill (its strongest requirement). Skills also count toward their
ancestors (a SageMaker mention is also an AWS mention); `level` says which.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from jobskill.extract.normalize import Dictionary


@dataclass
class PostingMeta:
    posting_id: str
    is_target: bool = False
    employer_type: str = "other"


@dataclass
class GapRow:
    skill: str
    category: str
    level: str  # skill | parent
    n_postings: int
    demand_pct: float
    required_share: float
    have: float
    gap_pct: float


HEALTHCARE_TYPES = {"healthtech", "health_system", "payer", "pharma"}


def company_weight(p: PostingMeta, cfg: dict) -> float:
    w = 1.0
    if p.is_target:
        w = max(w, float(cfg["w_company_target"]))
    if p.employer_type in HEALTHCARE_TYPES:
        w = max(w, float(cfg["w_company_healthcare"]))
    return w


def compute_gaps(
    postings: list[PostingMeta], mentions: list[dict], truth: dict[str, float],
    dictionary: Dictionary, cfg: dict,
) -> list[GapRow]:
    """mentions: dicts with posting_id, canonical, requirement (evidence_ok already filtered)."""
    w_req = cfg["w_req"]
    exclude = set(cfg.get("exclude_categories") or [])
    weights = {p.posting_id: company_weight(p, cfg) for p in postings}
    total_w = sum(weights.values())
    if not total_w:
        return []
    best: dict[tuple[str, str], str] = {}  # (posting, skill) -> strongest requirement
    rank = {"required": 2, "preferred": 1, "unspecified": 0}
    level: dict[str, str] = {}
    for m in mentions:
        pid, canon = m["posting_id"], m["canonical"]
        if pid not in weights or canon not in dictionary.entries:
            continue
        chain = [(canon, "skill"), *[(a, "parent") for a in dictionary.ancestors(canon)]]
        for skill, lvl in chain:
            if dictionary.category(skill) in exclude:
                continue
            level[skill] = "skill" if lvl == "skill" or level.get(skill) == "skill" else "parent"
            cur = best.get((pid, skill))
            if cur is None or rank[m["requirement"]] > rank[cur]:
                best[(pid, skill)] = m["requirement"]
    per_skill: dict[str, list[tuple[str, str]]] = {}
    for (pid, skill), req in best.items():
        per_skill.setdefault(skill, []).append((pid, req))
    rows: list[GapRow] = []
    for skill, items in per_skill.items():
        demand = sum(w_req[req] * weights[pid] for pid, req in items) / total_w
        have = float(truth.get(skill, 0.0))
        rows.append(GapRow(
            skill=skill, category=dictionary.category(skill), level=level[skill], n_postings=len(items),
            demand_pct=100 * demand, required_share=sum(1 for _, r in items if r == "required") / len(items),
            have=have, gap_pct=100 * demand * (1 - have / 2)))
    rows.sort(key=lambda r: (-r.gap_pct, -r.n_postings, r.skill))
    return rows


def write_gap_csv(path: Path, rows: list[GapRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rank", "skill", "category", "level", "n_postings", "demand_pct", "required_share",
                    "have", "gap_pct"])
        for i, r in enumerate(rows, 1):
            w.writerow([i, r.skill, r.category, r.level, r.n_postings, f"{r.demand_pct:.2f}",
                        f"{r.required_share:.2f}", r.have, f"{r.gap_pct:.2f}"])


def render_gap_markdown(track: str, track_name: str, n_postings: int, n_selected: int, rows: list[GapRow],
                        top_n: int, source: str) -> str:
    gaps = [r for r in rows if r.gap_pct > 0][:top_n]
    demand = sorted(rows, key=lambda r: (-r.demand_pct, r.skill))[:15]
    lines = [
        f"# Preliminary gaps: Track {track} ({track_name})", "",
        f"Source: {source}. Postings with a usable extraction: {n_postings} of {n_selected} main-stratum. "
        "**Preliminary:** no confidence intervals or alias review yet (S7).", "",
        f"## Top {top_n} gaps (demand weighted by company and requirement, discounted by what you have)", "",
        "| # | Skill | Category | Postings | Demand % | Required share | Have | Gap % |",
        "|--:|---|---|--:|--:|--:|--:|--:|",
    ]
    for i, r in enumerate(gaps, 1):
        lines.append(f"| {i} | {r.skill}{' (parent)' if r.level == 'parent' else ''} | {r.category} | "
                     f"{r.n_postings} | {r.demand_pct:.1f} | {r.required_share:.0%} | {r.have:g} | {r.gap_pct:.1f} |")
    lines += ["", "## Highest demand overall (context: what you already cover shows have > 0)", "",
              "| Skill | Postings | Demand % | Have |", "|---|--:|--:|--:|"]
    for r in demand:
        lines.append(f"| {r.skill} | {r.n_postings} | {r.demand_pct:.1f} | {r.have:g} |")
    return "\n".join(lines) + "\n"
