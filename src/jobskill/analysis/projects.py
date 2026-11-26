"""Project ranking (spec s8) and the data-driven decision on the optional modules M1 (dbt) and M2 (AWS)."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from pathlib import Path

import yaml

from jobskill.analysis.matrix import MatrixRow
from jobskill.extract.normalize import Dictionary

CREDIBILITY = {"deployable": 1.5, "eval": 1.5, "none": 1.0}
MODULES = {"M1": ("dbt", "dbt-duckdb transform layer"), "M2": ("aws", "AWS S3 snapshot storage")}


class ProjectsError(ValueError):
    pass


@dataclass
class Project:
    key: str
    name: str
    covers: list[str]
    sessions: float
    artifact: str
    notes: str = ""

    @property
    def credibility(self) -> float:
        return CREDIBILITY[self.artifact]


def load_projects(path: Path, dictionary: Dictionary) -> list[Project]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    problems, out, seen = [], [], set()
    for i, p in enumerate(raw.get("projects") or [], 1):
        key = str(p.get("key") or f"#{i}")
        local = []
        if key in seen:
            local.append(f"duplicate project key {key!r}")
        seen.add(key)
        if not p.get("covers"):
            local.append(f"{key}: covers nothing")
        unknown = [sk for sk in p.get("covers", []) if sk not in dictionary.entries]
        if unknown:
            local.append(f"{key}: skills not in the dictionary: {unknown}")
        if float(p.get("sessions", 0)) <= 0:
            local.append(f"{key}: sessions must be > 0")
        if p.get("artifact") not in CREDIBILITY:
            local.append(f"{key}: artifact must be one of {sorted(CREDIBILITY)}")
        if local:
            problems += local
        else:
            out.append(Project(key, p["name"], list(p["covers"]), float(p["sessions"]), p["artifact"], p.get("notes", "")))
    if problems:
        raise ProjectsError("; ".join(problems))
    return out


def rank_projects(projects: list[Project], rows: list[MatrixRow], top: int = 5) -> list[dict]:
    gap = {r.skill: r for r in rows}
    ranked = []
    for p in projects:
        closes = sorted(((s, gap[s].gap_pct, gap[s].rank) for s in p.covers if s in gap and gap[s].gap_pct > 0),
                        key=lambda x: -x[1])
        value = sum(g for _, g, _ in closes) * p.credibility / p.sessions
        ranked.append({"key": p.key, "name": p.name, "value": value, "sessions": p.sessions, "credibility": p.credibility,
                       "artifact": p.artifact, "closes": closes,
                       "no_demand": [s for s in p.covers if s not in {c for c, _, _ in closes}]})
    ranked.sort(key=lambda r: (-r["value"], r["key"]))
    return ranked[:top]


def session_sensitivity(projects: list[Project], rows: list[MatrixRow], n: int = 1000, seed: int = 7,
                        factor: float = 1.5) -> dict[str, dict[str, float]]:
    """How often each project is #1 / in the top 3 when every project's session estimate is independently scaled by a
    random factor between 1/factor and factor (log-uniform). Session counts are guesses; this says how much the ranking
    depends on them."""
    gap = {r.skill: r.gap_pct for r in rows}
    numerator = {p.key: sum(gap.get(sk, 0.0) for sk in p.covers if gap.get(sk, 0.0) > 0) * p.credibility for p in projects}
    rnd = random.Random(seed)
    top1 = dict.fromkeys(numerator, 0)
    top3 = dict.fromkeys(numerator, 0)
    span = math.log(factor)
    for _ in range(n if projects else 0):
        value = {p.key: numerator[p.key] / (p.sessions * math.exp(rnd.uniform(-span, span))) for p in projects}
        order = sorted(value, key=lambda k: (-value[k], k))
        top1[order[0]] += 1
        for k in order[:3]:
            top3[k] += 1
    return {k: {"top1": top1[k] / n, "top3": top3[k] / n} for k in numerator}


def modules_decision(rows_by_track: dict[str, list[MatrixRow]], top: int = 15, sizes: dict[str, int] | None = None,
                     small: int = 60) -> dict:
    """M1/M2 are justified only if their skill is a top-`top` gap in at least one track (spec s14). A module is flagged
    BORDERLINE when every justifying track sits within 3 ranks of the cutoff AND is small (fewer than `small` postings):
    a rank like that in a 36-posting track is within the noise."""
    sizes = sizes or {}
    out = {}
    for mod, (skill, label) in MODULES.items():
        ranks = {}
        for track, rows in rows_by_track.items():
            hit = next((r for r in rows if r.skill == skill and r.gap_pct > 0), None)
            ranks[track] = hit.rank if hit else None
        justifying = {t: r for t, r in ranks.items() if r is not None and r <= top}
        borderline = bool(justifying) and all(r > top - 3 and sizes.get(t, small) < small for t, r in justifying.items())
        note = ""
        if borderline:
            note = "only " + ", ".join(f"#{r} in Track {t} ({sizes.get(t, '?')} postings)" for t, r in justifying.items())
        out[mod] = {"skill": skill, "label": label, "ranks": ranks, "justified": bool(justifying),
                    "borderline": borderline, "note": note}
    return out


def decision_text(d: dict) -> str:
    if not d["justified"]:
        return "skip"
    return f"BORDERLINE ({d['note']}): lean skip" if d["borderline"] else "DO IT"


def render_projects_md(ranked_by_track: dict[str, list[dict]], decision: dict, names: dict[str, str], top: int,
                       stability: dict[str, dict[str, dict[str, float]]] | None = None) -> str:
    L = ["# Projects ranked by the gaps they close", "",
         "`project_value = sum(gap(s) for skills the project covers) x credibility / sessions` (credibility 1.5 for a deployable "
         "artifact or reported eval numbers, else 1.0). Gap values are weighted % of postings discounted by what the truth "
         "file says you already have. Sessions and coverage are estimates in `config/projects.yaml`: edit them and re-run.", ""]
    for track, ranked in ranked_by_track.items():
        stab = (stability or {}).get(track, {})
        L += [f"## Track {track}: {names.get(track, '')}", "",
              "| # | Project | Value | Sessions | #1 / top-3 if sessions are off by up to 50% | Skills it closes (gap %, gap rank) |",
              "|--:|---|--:|--:|--:|---|"]
        for i, r in enumerate(ranked, 1):
            closes = ", ".join(f"{s} ({g:.1f}, #{k})" for s, g, k in r["closes"][:8]) or "none with demand"
            st = stab.get(r["key"])
            robust = f"{st['top1']:.0%} / {st['top3']:.0%}" if st else "n/a"
            L.append(f"| {i} | {r['name']} | {r['value']:.2f} | {r['sessions']:g} | {robust} | {closes} |")
        L.append("")
    L += ["## Optional modules (decided by this analysis, spec s14)", "",
          f"A module is justified only if its skill is a top-{top} gap in at least one track; BORDERLINE means the only support "
          f"is a rank within 3 of the cutoff in a small track, which is within the noise.", "",
          "| Module | Skill | Gap rank by track | Decision |", "|---|---|---|---|"]
    for mod, d in decision.items():
        ranks = ", ".join(f"{t}: {('#' + str(r)) if r else 'not a gap'}" for t, r in d["ranks"].items())
        L.append(f"| {mod}: {d['label']} | {d['skill']} | {ranks} | {decision_text(d)} |")
    L.append("")
    return "\n".join(L)
