"""Funnel counts per track (rows are dicts shaped like the `postings` table) and markdown report."""
from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime

from jobskill.process.pipeline import STAGES

LABELS = {
    "date": "Date (<= window days)",
    "geo": "Geography (United States only)",
    "title_include": "Title include",
    "title_exclude": "Title exclude",
    "yoe": "Years of experience (strata, no drops)",
    "healthcare": "Healthcare flag (a tag; drops only if configured)",
    "dedupe": "Dedupe",
}
TARGET_MAIN = 150


def remaining_after(rows: list[dict], stage: str) -> list[dict]:
    """Rows still alive once `stage` has been applied."""
    idx = STAGES.index(stage)
    return [r for r in rows if r["stage_dropped"] is None or STAGES.index(r["stage_dropped"]) > idx]


def summarize(rows: list[dict], track_hints: list[str] | None = None) -> dict:
    """rows: all (posting, track) rows for ONE track."""
    sources = sorted({r["source"] for r in rows})
    stages = []
    prev = rows
    for stage in STAGES:
        alive = remaining_after(rows, stage)
        stages.append({
            "stage": stage,
            "remaining": len(alive),
            "dropped": len(prev) - len(alive),
            "by_source": {s: sum(1 for r in alive if r["source"] == s) for s in sources},
        })
        prev = alive
    final = [r for r in rows if r["stage_dropped"] is None]
    main_rows = [r for r in final if r["stratum"] == "main"]
    n_main = len(main_rows)
    company_counts = Counter(r.get("company_id") or "(unknown)" for r in main_rows)
    kept_titles = sorted({r["title"] for r in main_rows})
    step = max(len(kept_titles) // 25, 1)
    composition = {
        "n_main": n_main,
        "companies": len(company_counts),
        "top_companies": [(c, n, n / n_main) for c, n in company_counts.most_common(10)] if n_main else [],
        "yoe_stated": sum(1 for r in main_rows if r.get("min_yoe") is not None),
        "early_signal": sum(1 for r in main_rows if r.get("early_career_signal")),
        "top_titles": Counter(r["title"] for r in main_rows).most_common(15),
        "title_sample": kept_titles[::step][:25],
    }
    hints = [re.compile(h, re.I) for h in (track_hints or [])]
    dropped_titles = sorted({r["title"] for r in rows if r["stage_dropped"] == "title_include"
                             and any(h.search(r["title"]) for h in hints)})
    return {
        "raw": len(rows),
        "raw_by_source": {s: sum(1 for r in rows if r["source"] == s) for s in sources},
        "sources": sources,
        "stages": stages,
        "final": len(final),
        "strata": dict(Counter(r["stratum"] for r in final)),
        "main": [r for r in final if r["stratum"] == "main"],
        "main_geo": dict(Counter(r["geo_bucket"] for r in final if r["stratum"] == "main")),
        "main_healthcare": dict(Counter(bool(r["healthcare_flag"]) for r in final if r["stratum"] == "main")),
        "main_source": dict(Counter(r["source"] for r in final if r["stratum"] == "main")),
        "geo_dropped_locations": Counter((r["location"] or "(none)") for r in rows
                                         if r["stage_dropped"] == "geo").most_common(15),
        "exclude_reasons": Counter(r["drop_reason"] for r in rows
                                   if r["stage_dropped"] == "title_exclude").most_common(10),
        "dropped_title_candidates": dropped_titles[:25],
        "collapsed": sum(1 for r in rows if r["stage_dropped"] == "dedupe"),
        "composition": composition,
    }


def render_markdown(track: str, track_name: str, snapshot_date: str, s: dict) -> str:
    n_main = len(s["main"])
    status = "MEETS" if n_main >= TARGET_MAIN else f"SHORT by {TARGET_MAIN - n_main}"
    cols = s["sources"]
    lines = [
        f"# Funnel: Track {track} ({track_name})",
        "",
        f"Snapshot {snapshot_date}. Generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}. "
        "Tracks are title-defined: one posting can appear in several tracks.",
        "",
        f"**Main-stratum postings: {n_main} (target {TARGET_MAIN}): {status}.** "
        "Shortfalls are reported, not padded.",
        "",
        "| Stage | Remaining | Dropped here | " + " | ".join(cols) + " |",
        "|---|---:|---:|" + "---:|" * len(cols),
        f"| Raw (fetched + manual) | {s['raw']} | | " + " | ".join(str(s["raw_by_source"][c]) for c in cols) + " |",
    ]
    for st in s["stages"]:
        lines.append(f"| {LABELS[st['stage']]} | {st['remaining']} | {st['dropped']} | "
                     + " | ".join(str(st["by_source"][c]) for c in cols) + " |")
    lines += [
        "",
        f"Final kept: **{s['final']}**; by stratum: "
        + ", ".join(f"{k} {v}" for k, v in sorted(s["strata"].items())) + ". "
        f"Clones collapsed by dedupe: {s['collapsed']}.",
        "",
        "## Main stratum breakdown",
        "",
        "- By source: " + (", ".join(f"{k} {v}" for k, v in sorted(s["main_source"].items())) or "none"),
        "- By geography: " + (", ".join(f"{k} {v}" for k, v in sorted(s["main_geo"].items())) or "none"),
        "- Healthcare flag: " + (", ".join(f"{'yes' if k else 'no'} {v}" for k, v in sorted(s["main_healthcare"].items())) or "none"),
        "",
        "## Main stratum composition (is this a good corpus?)",
        "",
    ] + _composition_lines(s["composition"]) + [
        "",
        "## Diagnostics (tune the filters from these)",
        "",
        "**Most common locations dropped by the geography filter:**",
        "",
    ]
    lines += [f"- {loc}: {n}" for loc, n in s["geo_dropped_locations"]] or ["- none"]
    lines += ["", "**Why titles were excluded:**", ""]
    lines += [f"- {reason}: {n}" for reason, n in s["exclude_reasons"]] or ["- none"]
    lines += ["", "**Dropped at title-include but matching a hint word (did a regex miss a real role?):**", ""]
    lines += [f"- {t}" for t in s["dropped_title_candidates"]] or ["- none"]
    return "\n".join(lines) + "\n"


def _composition_lines(c: dict) -> list[str]:
    if not c["n_main"]:
        return ["No main-stratum postings."]
    pct = lambda x: f"{100 * x / c['n_main']:.0f}%"  # noqa: E731
    lines = [
        f"- {c['n_main']} postings from {c['companies']} companies.",
        f"- Years of experience stated: {c['yoe_stated']} ({pct(c['yoe_stated'])}); "
        f"not stated: {c['n_main'] - c['yoe_stated']} ({pct(c['n_main'] - c['yoe_stated'])}). "
        "Unstated counts as main until S3 reconciles it with the LLM.",
        f"- Early-career signal in title/text: {c['early_signal']} ({pct(c['early_signal'])}).",
        "",
        "**Top companies (share of main; heavy concentration skews the gap analysis):**",
        "",
    ]
    lines += [f"- {cid}: {n} ({share:.0%})" for cid, n, share in c["top_companies"]]
    lines += ["", "**Most common kept titles:**", ""]
    lines += [f"- {t}: {n}" for t, n in c["top_titles"]]
    lines += ["", "**Evenly spaced sample of kept titles (look for false positives):**", ""]
    lines += [f"- {t}" for t in c["title_sample"]]
    return lines
