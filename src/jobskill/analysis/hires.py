"""Real-hire comparison (spec s12): what recent hires at target employers list vs what postings ask for.

The profiles are collected BY HAND (data/manual/real_hires.csv, template columns below) with no tools. With n of about
20 per track the output is ratios and flags, never p-values. "Wish-list" skills are high in postings and rare among
hires; "hidden signals" are common among hires and rare in postings (internships, certifications, publications...).
"""
from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from jobskill.analysis.matrix import MatrixRow
from jobskill.extract.normalize import Dictionary

COLUMNS = ["profile_id", "track", "employer", "employer_type", "current_title", "start_month", "grad_year", "degree_level",
           "n_internships", "n_coops", "has_publication", "certifications", "skills_listed", "project_types", "notes"]
WISH_MIN_DEMAND, WISH_MAX_HIRE = 5.0, 0.15        # posting demand >= 5% of weighted postings, but <= 15% of hires list it
HIDDEN_MIN_HIRE, HIDDEN_MAX_DEMAND = 0.30, 3.0    # >= 30% of hires list it, but postings barely ask (< 3%)


def read_hires(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    missing = [c for c in ("profile_id", "track", "skills_listed") if rows and c not in rows[0]]
    if missing:
        raise ValueError(f"{path.name} lacks columns {missing}; start from the template (05_real_hire_profiles_template.csv)")
    # the template ships one example row (employer "Example Health AI"): never count it as a real hire
    return [r for r in rows if (r.get("track") or "").strip() and (r.get("employer") or "").strip().lower() != "example health ai"]


def _split(cell: str) -> list[str]:
    return [t.strip() for t in (cell or "").replace(",", ";").split(";") if t.strip()]


def _num(v: str | None) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def profile_summary(hires: list[dict], dictionary: Dictionary) -> dict[str, dict]:
    """Per track: n, skill prevalence (share of profiles listing the canonical skill), unknown tokens, other signals."""
    out: dict[str, dict] = {}
    for track in sorted({h["track"].strip().upper() for h in hires}):
        ps = [h for h in hires if h["track"].strip().upper() == track]
        n = len(ps)
        count: Counter = Counter()
        unknown: Counter = Counter()
        for h in ps:
            mine = set()
            for tok in _split(h.get("skills_listed", "")):
                canon = dictionary.normalize_all(tok)
                if canon:
                    mine.update(canon)
                else:
                    unknown[tok.lower()] += 1
            count.update(mine)
        intern = [v for v in (_num(h.get("n_internships")) for h in ps) if v is not None]
        coop = [v for v in (_num(h.get("n_coops")) for h in ps) if v is not None]
        out[track] = {
            "n": n, "prevalence": {s: c / n for s, c in count.items()}, "unknown": unknown,
            "publication_share": sum(1 for h in ps if (h.get("has_publication") or "").strip().lower() in ("yes", "y", "true")) / n,
            "mean_internships": sum(intern) / len(intern) if intern else None,
            "mean_coops": sum(coop) / len(coop) if coop else None,
            "degrees": Counter((h.get("degree_level") or "unknown").strip().lower() for h in ps),
            "certifications": Counter(c.lower() for h in ps for c in _split(h.get("certifications", ""))),
            "project_types": Counter(c.lower() for h in ps for c in _split(h.get("project_types", ""))),
        }
    return out


def compare(summary: dict, rows: list[MatrixRow]) -> list[dict]:
    """One row per skill seen in either source, flagged wish-list / hidden signal / aligned."""
    demand = {r.skill: r.demand_pct for r in rows if r.level == "skill"}
    prev = summary["prevalence"]
    out = []
    for skill in sorted(set(demand) | set(prev)):
        d, h = demand.get(skill, 0.0), prev.get(skill, 0.0)
        flag = ""
        if d >= WISH_MIN_DEMAND and h <= WISH_MAX_HIRE:
            flag = "wish-list"
        elif h >= HIDDEN_MIN_HIRE and d < HIDDEN_MAX_DEMAND:
            flag = "hidden signal"
        out.append({"skill": skill, "demand_pct": d, "hire_pct": 100 * h, "ratio": (100 * h / d) if d else None, "flag": flag})
    out.sort(key=lambda r: (r["flag"] == "", -max(r["demand_pct"], r["hire_pct"]), r["skill"]))
    return out


def render_hires_md(track: str, summary: dict, table: list[dict]) -> str:
    n = summary["n"]
    L = [f"# Real hires vs postings: Track {track}", "",
         f"{n} anonymized profiles. With n this small, read the ratios as direction, not evidence of difference; no p-values.", ""]
    if n < 10:
        L += [f"**Only {n} profiles:** collect at least 15 before drawing anything from the flags.", ""]
    L += [f"- Internships per hire: {summary['mean_internships'] if summary['mean_internships'] is None else round(summary['mean_internships'], 1)}; "
          f"co-ops: {summary['mean_coops'] if summary['mean_coops'] is None else round(summary['mean_coops'], 1)}; "
          f"with a publication: {summary['publication_share']:.0%}",
          f"- Degrees: {', '.join(f'{k} {v}' for k, v in summary['degrees'].most_common())}",
          f"- Certifications: {', '.join(f'{k} ({v})' for k, v in summary['certifications'].most_common(8)) or 'none listed'}",
          f"- Project types: {', '.join(f'{k} ({v})' for k, v in summary['project_types'].most_common(8)) or 'none listed'}", ""]
    for flag, title in (("wish-list", "Wish-list: asked for in postings, rarely listed by hires"),
                        ("hidden signal", "Hidden signals: listed by many hires, barely asked for")):
        rows = [r for r in table if r["flag"] == flag]
        L += [f"## {title}", ""]
        if rows:
            L += ["| Skill | Posting demand % | Hires listing it % |", "|---|--:|--:|"]
            L += [f"| {r['skill']} | {r['demand_pct']:.1f} | {r['hire_pct']:.0f} |" for r in rows[:15]]
        else:
            L.append("none")
        L.append("")
    if summary["unknown"]:
        L += [f"Skills listed by hires that the dictionary does not know ({sum(summary['unknown'].values())} mentions): "
              + ", ".join(f"{k} ({v})" for k, v in summary["unknown"].most_common(15)), ""]
    return "\n".join(L)
