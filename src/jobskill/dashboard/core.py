"""Dashboard data layer (stdlib only, so it also runs inside a Hugging Face Space).

The public bundle contains DEMAND (what postings ask for, with 95% CIs, by lens). It deliberately omits the author's
self-assessed `have` ratings: a visitor enters their own skills and the gap is computed here as
    gap = demand * (1 - have / 2)         have in {0, 0.5, 1, 2}
which is the same formula as the analysis. A private bundle (built with --private) also carries the author's ratings.
"""
from __future__ import annotations

import csv
import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

PRIVATE_COLS = ("have", "gap_pct", "gap_lo", "gap_hi", "rank", "rank_stability")
GROUP_PREFIXES = ("cluster:", "geo:", "seg:", "req:")
HAVE_LEVELS = {"Strong (shipped it)": 2.0, "Solid": 1.0, "Some exposure": 0.5}
CREDIBILITY = {"deployable": 1.5, "eval": 1.5, "none": 1.0}


@dataclass
class Bundle:
    path: Path
    meta: dict = field(default_factory=dict)
    matrices: dict[str, list[dict]] = field(default_factory=dict)
    eval: dict = field(default_factory=dict)
    explorer: dict = field(default_factory=dict)
    projects: dict = field(default_factory=dict)
    funnel: dict = field(default_factory=dict)
    summary: str = ""
    model_card: str = ""
    data_statement: str = ""

    @property
    def private(self) -> bool:
        return bool(self.meta.get("private"))

    @property
    def tracks(self) -> list[str]:
        return sorted(self.matrices)

    def track_name(self, track: str) -> str:
        return self.meta.get("tracks", {}).get(track, {}).get("name", f"Track {track}")


def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(v)
    except ValueError:
        return v


def read_matrix(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return [{k: (v if k in ("skill", "category", "level") else _num(v)) for k, v in row.items()}
                for row in csv.DictReader(f)]


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load_bundle(path) -> Bundle:
    p = Path(path)
    b = Bundle(p, meta=_json(p / "meta.json"), eval=_json(p / "eval.json"), explorer=_json(p / "explorer.json"),
               projects=_json(p / "projects.json"), funnel=_json(p / "funnel.json"))
    for f in sorted(p.glob("gap_matrix_*.csv")):
        b.matrices[f.stem.removeprefix("gap_matrix_")] = read_matrix(f)
    for attr, name in (("summary", "summary.md"), ("model_card", "model_card.md"), ("data_statement", "data_statement.md")):
        if (p / name).exists():
            setattr(b, attr, (p / name).read_text(encoding="utf-8"))
    return b


def find_data(here: Path, env: str | None = None) -> Path | None:
    """Locate the bundle directory.

    An explicit `env` (the JOBSKILL_DATA setting) is authoritative: if it is set but holds no bundle the answer is None,
    never a silent fallback to some other bundle. Without it: a bundle beside the app (a Hugging Face Space), then, walking
    up the repo, the private bundle before the public one.
    """
    if env:
        explicit = Path(env)
        return explicit if (explicit / "meta.json").exists() else None
    cands = [here / "dashboard_data"]
    for anc in here.parents[:4]:
        cands += [anc / "dashboard_data_private", anc / "dashboard_data"]
    return next((c for c in cands if (c / "meta.json").exists()), None)


# ---------------------------------------------------------------- lenses
def group_columns(rows: list[dict]) -> list[str]:
    return sorted({k for r in rows for k in r if k.startswith(GROUP_PREFIXES)})


def lens_label(col: str, cluster_names: dict[str, str] | None = None) -> str:
    """Readable name for a lens column; `cluster_names` maps "C1" to a descriptive label such as "C1: pytorch, llms"."""
    if col == "all":
        return "All postings"
    kind, _, name = col.partition(":")
    return {"cluster": f"Sub-role cluster {(cluster_names or {}).get(name, name)}", "geo": f"Location: {name}",
            "seg": "Healthcare employers" if name == "healthcare" else "Other employers",
            "req": "Required skills only"}.get(kind, col)


def available_lenses(rows: list[dict]) -> list[str]:
    cols = group_columns(rows)
    order = {"cluster": 0, "seg": 1, "geo": 2, "req": 3}
    return ["all"] + sorted(cols, key=lambda c: (order.get(c.split(":")[0], 9), c))


# ---------------------------------------------------------------- demand -> gap
def gap_table(rows: list[dict], lens: str = "all", have: dict[str, float] | None = None, author: bool = False) -> list[dict]:
    """One dict per skill with demand, gap (+ intervals for the 'all' lens), have and rank, best gap first."""
    have = have or {}
    out = []
    for r in rows:
        demand = r.get("demand_pct") if lens == "all" else r.get(lens)
        if not demand:
            continue
        h = float(r["have"]) if author and r.get("have") is not None else float(have.get(r["skill"], 0.0))
        k = 1 - h / 2
        d = {"skill": r["skill"], "category": r.get("category", ""), "level": r.get("level", "skill"),
             "demand": demand, "have": h, "gap": demand * k, "required_share": r.get("required_share"),
             "n_postings": int(r.get("n_postings") or 0), "demand_lo": None, "demand_hi": None, "gap_lo": None, "gap_hi": None}
        if lens == "all" and r.get("demand_lo") is not None:
            d.update(demand_lo=r["demand_lo"], demand_hi=r["demand_hi"], gap_lo=r["demand_lo"] * k, gap_hi=r["demand_hi"] * k)
        out.append(d)
    out.sort(key=lambda x: (-x["gap"], -x["demand"], x["skill"]))
    for i, d in enumerate(out, 1):
        d["rank"] = i
    return out


def skill_options(matrices: dict[str, list[dict]]) -> list[str]:
    best: dict[str, float] = {}
    for rows in matrices.values():
        for r in rows:
            best[r["skill"]] = max(best.get(r["skill"], 0.0), r.get("demand_pct") or 0.0)
    return [s for s, _ in sorted(best.items(), key=lambda x: (-x[1], x[0]))]


def have_map(selected: dict[str, list[str]]) -> dict[str, float]:
    """{level label: [skills]} -> {skill: have}; the higher level wins if a skill is listed twice."""
    out: dict[str, float] = {}
    for label, skills in selected.items():
        for s in skills:
            out[s] = max(out.get(s, 0.0), HAVE_LEVELS[label])
    return out


# ---------------------------------------------------------------- projects
def project_values(projects: list[dict], gap_by_skill: dict[str, float]) -> list[dict]:
    """project_value = sum(gap of covered skills) * credibility / sessions (same formula as the analysis)."""
    out = []
    for p in projects:
        closes = sorted(((s, gap_by_skill[s]) for s in p["covers"] if gap_by_skill.get(s, 0) > 0), key=lambda x: -x[1])
        cred = CREDIBILITY[p["artifact"]]
        out.append({**p, "value": sum(g for _, g in closes) * cred / p["sessions"], "credibility": cred, "closes": closes})
    out.sort(key=lambda r: (-r["value"], r["key"]))
    return out


def session_robustness(projects: list[dict], gap_by_skill: dict[str, float], n: int = 1000, seed: int = 7,
                       factor: float = 1.5) -> dict[str, dict[str, float]]:
    """Share of random +-50% session perturbations in which each project is #1 / in the top 3."""
    numer = {p["key"]: sum(g for s in p["covers"] if (g := gap_by_skill.get(s, 0.0)) > 0) * CREDIBILITY[p["artifact"]]
             for p in projects}
    rnd, span = random.Random(seed), math.log(factor)
    top1, top3 = dict.fromkeys(numer, 0), dict.fromkeys(numer, 0)
    for _ in range(n if projects else 0):
        val = {p["key"]: numer[p["key"]] / (p["sessions"] * math.exp(rnd.uniform(-span, span))) for p in projects}
        order = sorted(val, key=lambda k: (-val[k], k))
        top1[order[0]] += 1
        for k in order[:3]:
            top3[k] += 1
    return {k: {"top1": top1[k] / n, "top3": top3[k] / n} for k in numer}


# ---------------------------------------------------------------- explorer
def explorer_summary(posting: dict) -> dict:
    rows = posting.get("rows", [])
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("TP", "FP", "FN")}
    p = counts["TP"] / (counts["TP"] + counts["FP"]) if counts["TP"] + counts["FP"] else None
    r = counts["TP"] / (counts["TP"] + counts["FN"]) if counts["TP"] + counts["FN"] else None
    return {**counts, "precision": p, "recall": r}


def highlight_skills(text: str, skills: list[str]) -> str:
    """Local-only helper: wrap each skill phrase in **bold** (case-insensitive, whole words) for a markdown view."""
    import re

    out = text
    for s in sorted({x for x in skills if x}, key=len, reverse=True):
        out = re.sub(rf"(?<![A-Za-z0-9_+#])({re.escape(s)})(?![A-Za-z0-9_+#])", r"**\1**", out, flags=re.I)
    return out
