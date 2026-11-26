"""The static figure set (SVG) for the README and the plain-English summary, built from the bundle."""
from __future__ import annotations

try:
    from jobskill.dashboard import charts as ch
    from jobskill.dashboard import core, summary
except ImportError:  # flat layout inside a Hugging Face Space
    import charts as ch
    import core
    import summary

STRATA_COLORS = {"main": ch.BLUE, "stretch": ch.ORANGE, "internship": ch.GREEN}
HAVE_COLOR = {0.0: ch.BLUE, 0.5: ch.ORANGE, 1.0: ch.ORANGE, 2.0: ch.GREEN}


def _n(b: core.Bundle, t: str) -> int | None:
    return b.meta.get("tracks", {}).get(t, {}).get("n_postings")


def demand_chart(b: core.Bundle, t: str) -> str:
    rows = summary.demand_rows(b, t)[:15]
    return ch.hbar_chart(
        [{"label": r["skill"], "value": r["demand_pct"], "lo": r.get("demand_lo"), "hi": r.get("demand_hi")} for r in rows],
        f"Role family {t}: the skills employers ask for most", f"{b.track_name(t)}, {_n(b, t)} postings. Bars show 95% margins of error.",
        xlabel="demand (weighted % of postings)")


def gap_chart(b: core.Bundle, t: str) -> str:
    rows = summary.gap_rows(b, t)[:15]
    return ch.hbar_chart(
        [{"label": r["skill"], "value": r["gap"], "lo": r.get("gap_lo"), "hi": r.get("gap_hi"),
          "color": HAVE_COLOR.get(r["have"], ch.ORANGE), "note": f"have {r['have']:g}" if r["have"] else ""} for r in rows],
        f"Role family {t}: the biggest skill gaps", f"{b.track_name(t)}, {_n(b, t)} postings. Demand discounted by what I already have.",
        xlabel="gap (weighted % of postings)", legend=[("don't have it", ch.BLUE), ("partly have it", ch.ORANGE), ("strong", ch.GREEN)])


def demand_heatmap(b: core.Bundle) -> str:
    tracks = b.tracks
    pick: list[str] = []
    for t in tracks:
        for r in summary.demand_rows(b, t)[:6]:
            if r["skill"] not in pick:
                pick.append(r["skill"])
    best = {s: max((next((r["demand_pct"] for r in b.matrices[t] if r["skill"] == s), 0) or 0) for t in tracks) for s in pick}
    pick.sort(key=lambda s: (-best[s], s))
    matrix = [[next((r["demand_pct"] for r in b.matrices[t] if r["skill"] == s), None) for t in tracks] for s in pick]
    return ch.heatmap(pick, [f"Role family {t}" for t in tracks], matrix, "Which skills matter in which role family",
                      "Weighted % of postings asking for each skill (darker = more)")


def extractor_chart(b: core.Bundle, view: str) -> str:
    ex = b.eval.get("extractors", {})
    keys = [k for k in ("e0", "e2", "e3") if k in ex and ex[k].get(view)]
    if not keys:
        return ch.empty_chart("Reader comparison")
    names = {"e0": "E0 keyword search", "e2": "E2 language model", "e3": "E3 model + examples"}

    def series(metric: str, name: str, color: str) -> dict:
        ci = [(ex[k][view].get("ci") or {}).get(metric) for k in keys]
        return {"name": name, "color": color, "values": [ex[k][view][metric] for k in keys],
                "lo": [c[0] if c else None for c in ci], "hi": [c[1] if c else None for c in ci]}
    n = ex[keys[0]][view]["n_gold"]
    if view == "closed":
        title, sub = "Finding known skills: keyword search vs language models", f"Locked test set, skills in my dictionary only ({n} hand-labelled mentions)."
    else:
        gd = b.eval.get("gold_in_dictionary")
        title = "Finding every skill, including rarer ones"
        sub = f"Locked test set, {n} hand-labelled mentions" + (f"; only {gd:.0%} are in the dictionary, which caps every reader's score." if gd else ".")
    return ch.grouped_bar_chart([names[k] for k in keys],
                                [series("precision", "Precision (right when it speaks)", ch.BLUE),
                                 series("recall", "Recall (found what is there)", ch.ORANGE), series("f1", "F1 (balance)", ch.GREEN)], title, sub)


AUDIT_COLORS = {"gold_miss": ch.BLUE, "normalization_error": ch.SKY, "not_a_skill": ch.ORANGE, "truly_absent": ch.RED}


def audit_chart(b: core.Bundle) -> str:
    a = b.eval.get("audit")
    if not a:
        return ch.empty_chart("Why the audited mistakes were wrong", "Audit not done yet")
    parts = [(a["labels"][k], a["counts"][k], AUDIT_COLORS[k]) for k in ("gold_miss", "normalization_error", "not_a_skill", "truly_absent")]
    hi = a["fabrication_ci_of_all_predictions"][1] if a.get("fabrication_ci_of_all_predictions") else None
    note = (f"{a['counts']['truly_absent']} of {a['judged']} was a fabrication that got past the quote check: about "
            f"{a['fabrication_share_of_all_predictions']:.1%} of all predictions" + (f" (at most {hi:.1%} with 95% confidence)." if hi else "."))
    return ch.stacked_bar(parts, "Why the audited mistakes were wrong",
                          f"{a['judged']} of the {a['false_positives_total']} false positives from the language model, judged by hand", note=note)


def funnel_chart(b: core.Bundle) -> str:
    tracks = b.funnel.get("tracks", {})
    if not tracks:
        return ch.empty_chart("Postings kept after filtering")
    ts = sorted(tracks)
    series = [{"name": s, "color": STRATA_COLORS[s], "values": [tracks[t]["kept"].get(s, 0) for t in ts]} for s in ("main", "stretch", "internship")]
    ymax = max(v for s in series for v in s["values"]) or 1
    return ch.grouped_bar_chart([f"Role family {t}" for t in ts], series, "Postings kept after filtering",
                                "US, last 90 days, entry-level titles. main = fits a new grad; stretch = asks 3+ years; internship.",
                                fmt="{:.0f}", ymax=ymax * 1.08)


def projects_chart(b: core.Bundle, t: str) -> str:
    ranked, rob = summary.project_view(b, t)
    rows = [{"label": p["name"][:60], "value": p["value"], "color": ch.GREEN if p["artifact"] != "none" else ch.GREY,
             "note": f"#1 in {rob[p['key']]['top1']:.0%} of re-rankings"} for p in ranked[:5] if p["value"] > 0]
    return ch.hbar_chart(rows, f"Role family {t}: which project closes the most gap per session",
                         "Value = gaps closed x credibility / sessions. Green = ends in something deployable or measurable.",
                         xlabel="project value", label_px=330, legend=[("deployable or measured", ch.GREEN), ("no new artifact", ch.GREY)])


def figure_set(b: core.Bundle, public: bool = False) -> dict[str, str]:
    private = b.private and not public
    out: dict[str, str] = {}
    for t in b.tracks:
        out[f"demand_{t}.svg"] = demand_chart(b, t)
        if private:
            out[f"gaps_{t}.svg"] = gap_chart(b, t)
            if b.projects.get("projects"):
                out[f"projects_{t}.svg"] = projects_chart(b, t)
    if b.tracks:
        out["heatmap_demand.svg"] = demand_heatmap(b)
    if b.eval.get("extractors"):
        out["extractors_closed.svg"] = extractor_chart(b, "closed")
        out["extractors_open.svg"] = extractor_chart(b, "open")
    if b.eval.get("audit"):
        out["audit.svg"] = audit_chart(b)
    if b.funnel.get("tracks"):
        out["funnel.svg"] = funnel_chart(b)
    return out
