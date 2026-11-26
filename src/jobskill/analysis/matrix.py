"""Final gap matrix (spec s8): point estimates, bootstrap CIs over postings, rank stability, required share, and
demand by group (cluster, geography). Same arithmetic as gap.compute_gaps; the point estimates are tested to match it.
"""
from __future__ import annotations

import csv
import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from jobskill.extract.normalize import Dictionary
from jobskill.gap import PostingMeta, company_weight

RANK = {"required": 2, "preferred": 1, "unspecified": 0}


@dataclass
class MatrixInput:
    posting_ids: list[str]
    weights: dict[str, float]                 # company weight per posting
    skills: dict[str, dict[str, str]]         # posting -> {skill: strongest requirement}, ancestors included
    levels: dict[str, str]                    # skill -> "skill" (named directly) | "parent" (only via a child)
    categories: dict[str, str] = field(default_factory=dict)


@dataclass
class MatrixRow:
    skill: str
    category: str = ""
    level: str = "skill"
    n_postings: int = 0
    demand_pct: float = 0.0
    demand_lo: float | None = None
    demand_hi: float | None = None
    required_share: float = 0.0
    have: float = 0.0
    gap_pct: float = 0.0
    gap_lo: float | None = None
    gap_hi: float | None = None
    rank: int = 0
    rank_stability: float | None = None       # share of bootstrap resamples in which the skill is in the top N gaps
    by_group: dict[str, float] = field(default_factory=dict)   # "cluster:C1" / "geo:NYC" -> demand %


def prepare(metas: list[PostingMeta], mentions: list[dict], dictionary: Dictionary, cfg: dict) -> MatrixInput:
    """Per-posting strongest requirement of every skill, counted at both levels (a SageMaker mention also counts for AWS)."""
    exclude = set(cfg.get("exclude_categories") or [])
    weights = {m.posting_id: company_weight(m, cfg) for m in metas}
    best: dict[str, dict[str, str]] = {pid: {} for pid in weights}
    levels: dict[str, str] = {}
    cats: dict[str, str] = {}
    for m in mentions:
        pid, canon = m["posting_id"], m["canonical"]
        if pid not in weights or canon not in dictionary.entries:
            continue
        for skill, lvl in [(canon, "skill"), *[(a, "parent") for a in dictionary.ancestors(canon)]]:
            if dictionary.category(skill) in exclude:
                continue
            levels[skill] = "skill" if lvl == "skill" or levels.get(skill) == "skill" else "parent"
            cats[skill] = dictionary.category(skill)
            cur = best[pid].get(skill)
            if cur is None or RANK[m["requirement"]] > RANK[cur]:
                best[pid][skill] = m["requirement"]
    return MatrixInput(list(weights), weights, best, levels, cats)


def _aggregate(inp: MatrixInput, w_req: dict[str, float], pids: list[str]) -> tuple[dict[str, float], float]:
    num: dict[str, float] = {}
    total = 0.0
    for pid in pids:
        w = inp.weights[pid]
        total += w
        for skill, req in inp.skills[pid].items():
            num[skill] = num.get(skill, 0.0) + w_req[req] * w
    return num, total


def base_rows(inp: MatrixInput, truth: dict[str, float], cfg: dict, pids: list[str] | None = None) -> list[MatrixRow]:
    """Point estimates, sorted like gap.compute_gaps (gap, then breadth, then name)."""
    pids = list(inp.posting_ids if pids is None else pids)
    num, total = _aggregate(inp, cfg["w_req"], pids)
    if not total:
        return []
    count: dict[str, int] = {}
    for pid in pids:
        for skill in inp.skills[pid]:
            count[skill] = count.get(skill, 0) + 1
    rows = []
    for skill, numerator in num.items():
        have = float(truth.get(skill, 0.0))
        demand = 100 * numerator / total
        n_req = sum(1 for pid in pids if inp.skills[pid].get(skill) == "required")
        rows.append(MatrixRow(skill=skill, category=inp.categories.get(skill, ""), level=inp.levels.get(skill, "skill"),
                              n_postings=count[skill], demand_pct=demand, required_share=n_req / count[skill],
                              have=have, gap_pct=demand * (1 - have / 2)))
    rows.sort(key=lambda r: (-r.gap_pct, -r.n_postings, r.skill))
    for i, r in enumerate(rows, 1):
        r.rank = i
    return rows


def _interval(values: list[float]) -> tuple[float, float]:
    v = sorted(values)
    return v[int(0.025 * len(v))], v[min(int(0.975 * len(v)), len(v) - 1)]


def bootstrap(inp: MatrixInput, rows: list[MatrixRow], truth: dict[str, float], cfg: dict, n_boot: int = 1000,
              seed: int = 7, top_n: int = 30) -> None:
    """Fills demand/gap intervals and rank stability on `rows` in place (resampling postings with replacement)."""
    pids = list(inp.posting_ids)
    n = len(pids)
    if n < 2 or not rows or n_boot < 1:
        return
    w_req = cfg["w_req"]
    plist = [(inp.weights[p], [(s, w_req[r]) for s, r in inp.skills[p].items()]) for p in pids]
    skills = [r.skill for r in rows]
    half = {s: 1 - float(truth.get(s, 0.0)) / 2 for s in skills}
    demand_s: dict[str, list[float]] = {s: [] for s in skills}
    gap_s: dict[str, list[float]] = {s: [] for s in skills}
    in_top: dict[str, int] = dict.fromkeys(skills, 0)
    rnd = random.Random(seed)
    done = 0
    for _ in range(n_boot):
        cnt = [0] * n
        for _ in range(n):
            cnt[rnd.randrange(n)] += 1
        num: dict[str, float] = {}
        total = 0.0
        for c, (w, items) in zip(cnt, plist, strict=True):
            if not c:
                continue
            total += c * w
            for s, wr in items:
                num[s] = num.get(s, 0.0) + c * w * wr
        if not total:
            continue
        done += 1
        gaps = {}
        for s in skills:
            d = 100 * num.get(s, 0.0) / total
            demand_s[s].append(d)
            g = d * half[s]
            gap_s[s].append(g)
            gaps[s] = g
        for s in sorted((s for s in skills if gaps[s] > 0), key=lambda s: (-gaps[s], s))[:top_n]:
            in_top[s] += 1
    if not done:
        return
    for r in rows:
        r.demand_lo, r.demand_hi = _interval(demand_s[r.skill])
        r.gap_lo, r.gap_hi = _interval(gap_s[r.skill])
        r.rank_stability = in_top[r.skill] / done


def group_demand(inp: MatrixInput, cfg: dict, groups: dict[str, str], prefix: str,
                 min_size: int = 1) -> tuple[dict[str, dict[str, float]], dict[str, int]]:
    """Weighted demand % of every skill inside each group of postings: ({skill: {prefix:group: demand}}, sizes)."""
    sizes: dict[str, int] = {}
    out: dict[str, dict[str, float]] = {}
    for g in sorted(set(groups.values())):
        members = [p for p in inp.posting_ids if groups.get(p) == g]
        sizes[g] = len(members)
        if len(members) < min_size:
            continue
        num, total = _aggregate(inp, cfg["w_req"], members)
        for skill, v in num.items():
            out.setdefault(skill, {})[f"{prefix}:{g}"] = 100 * v / total if total else 0.0
    return out, sizes


def required_only_demand(inp: MatrixInput, pids: list[str] | None = None) -> dict[str, float]:
    """Demand % counting ONLY postings that list the skill as required (preferred and unspecified count zero)."""
    num, total = _aggregate(inp, {"required": 1.0, "preferred": 0.0, "unspecified": 0.0},
                            list(inp.posting_ids if pids is None else pids))
    return {skill: 100 * v / total for skill, v in num.items() if v > 0} if total else {}


def attach_groups(rows: list[MatrixRow], *group_tables: dict[str, dict[str, float]]) -> list[str]:
    """Copy group demand onto the rows; returns the sorted list of group columns used."""
    cols: set[str] = set()
    for table in group_tables:
        for r in rows:
            r.by_group.update(table.get(r.skill, {}))
        for per in table.values():
            cols.update(per)
    return sorted(cols)


def _f(v: float | None, nd: int = 2) -> str:
    return "" if v is None else f"{v:.{nd}f}"


def write_matrix_csv(path: Path, rows: list[MatrixRow], group_cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["skill", "category", "level", "n_postings", "demand_pct", "demand_lo", "demand_hi", "required_share",
                    "have", "gap_pct", "gap_lo", "gap_hi", "rank", "rank_stability", *group_cols])
        for r in rows:
            w.writerow([r.skill, r.category, r.level, r.n_postings, _f(r.demand_pct), _f(r.demand_lo), _f(r.demand_hi),
                        _f(r.required_share), r.have, _f(r.gap_pct), _f(r.gap_lo), _f(r.gap_hi), r.rank,
                        _f(r.rank_stability, 3), *[_f(r.by_group.get(c)) for c in group_cols]])


def read_matrix_csv(path: Path) -> list[MatrixRow]:
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for d in csv.DictReader(f):
            num = lambda k: float(d[k]) if d.get(k) not in (None, "") else None  # noqa: E731
            rows.append(MatrixRow(
                skill=d["skill"], category=d.get("category", ""), level=d.get("level", "skill"),
                n_postings=int(d.get("n_postings") or 0), demand_pct=num("demand_pct") or 0.0,
                demand_lo=num("demand_lo"), demand_hi=num("demand_hi"), required_share=num("required_share") or 0.0,
                have=num("have") or 0.0, gap_pct=num("gap_pct") or 0.0, gap_lo=num("gap_lo"), gap_hi=num("gap_hi"),
                rank=int(d.get("rank") or 0), rank_stability=num("rank_stability")))
    return rows


def write_meta(path: Path, meta: dict) -> None:
    """Per-track sizes and coverage, so later steps (module decision) know how large each track is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta, indent=1, sort_keys=True), encoding="utf-8")


def read_meta(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
