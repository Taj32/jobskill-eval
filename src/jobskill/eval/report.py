"""Markdown rendering for eval_summary.md."""
from __future__ import annotations

from datetime import UTC, datetime


def f3(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.3f}"


def with_ci(v: float | None, ci) -> str:
    return "n/a" if v is None else (f"{v:.3f} ({ci[0]:.2f}-{ci[1]:.2f})" if ci else f"{v:.3f}")


def render_summary(split: str, n_postings: int, gold_pairs: int, gold_known_share: float | None,
                   results: dict[str, dict], sensitivity: dict[str, dict], test_runs: list[tuple],
                   audit: dict | None, notes: list[str]) -> str:
    names = list(results)
    L = [f"# Evaluation summary: {split} split", "",
         f"Generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}. {n_postings} postings, {gold_pairs} gold "
         f"(posting, skill) pairs. Gold = my pass-1 labels; soft skills excluded; unknown skills compared as `new:<text>` "
         f"on both sides. Dictionary covers {f3(gold_known_share)} of gold pairs. "
         "Intervals are 95% bootstrap CIs over postings.", ""]
    L += ["## Comparison", "",
          "| Extractor | Version | Micro P | Micro R | Micro F1 | Macro F1 | Requirement acc. | Evidence-fail rate | "
          "Unsupported (1-P) | Latency s/1k | Hosted-equiv. $/1k |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for n in names:
        r = results[n]
        m = r["metrics"]
        ci = m["ci95"]
        cl = r["cost_latency"]
        ev = r["evidence"]["rate"] if r["evidence"] else None
        ev_txt = "n/a (by construction)" if r["evidence"] is None else f3(ev)
        lat = cl["latency_s_per_1000"]
        cost = cl["hosted_equivalent_usd_per_1000"]
        lat_txt = "n/a" if lat is None else f"{lat:.0f}"
        cost_txt = "n/a" if cost is None else f"{cost:.2f}"
        L.append(f"| {n.upper()} | {r['version']} | {with_ci(m['micro_precision'], ci.get('micro_precision'))} | "
                 f"{with_ci(m['micro_recall'], ci.get('micro_recall'))} | {with_ci(m['micro_f1'], ci.get('micro_f1'))} | "
                 f"{with_ci(m['macro_f1'], ci.get('macro_f1'))} | "
                 f"{with_ci(m['requirement_accuracy'], ci.get('requirement_accuracy'))} | {ev_txt} | "
                 f"{with_ci(m['unsupported_rate'], ci.get('unsupported_rate'))} | {lat_txt} | {cost_txt} |")
    if all("closed" in r for r in results.values()):
        L += ["", "## Closed vocabulary: dictionary skills only (no string-mismatch noise from unknown skills)", "",
              "| Extractor | Gold pairs | Micro P | Micro R | Micro F1 | Macro F1 | Requirement acc. |", "|---|--:|---|---|---|---|---|"]
        for n in names:
            c = results[n]["closed"]
            ci = c["ci95"]
            L.append(f"| {n.upper()} | {c['n_gold']} | {with_ci(c['micro_precision'], ci.get('micro_precision'))} | "
                     f"{with_ci(c['micro_recall'], ci.get('micro_recall'))} | {with_ci(c['micro_f1'], ci.get('micro_f1'))} | "
                     f"{with_ci(c['macro_f1'], ci.get('macro_f1'))} | "
                     f"{with_ci(c['requirement_accuracy'], ci.get('requirement_accuracy'))} |")
        L += ["", "Macro F1 averages dictionary categories only (it excludes `unmapped`), so it is higher than micro F1 "
                  "whenever most gold skills are outside the dictionary."]
    cats = sorted({c for r in results.values() for c in r["metrics"]["by_category"]})
    L += ["", "## F1 by category (gold support in brackets)", "", "| Category | Gold | " + " | ".join(n.upper() for n in names) + " |",
          "|---|--:|" + "---:|" * len(names)]
    for c in cats:
        gold_n = max((r["metrics"]["by_category"].get(c, {}).get("tp", 0) + r["metrics"]["by_category"].get(c, {}).get("fn", 0)
                      for r in results.values()), default=0)
        L.append(f"| {c} | {gold_n} | " + " | ".join(f3(results[n]["metrics"]["by_category"].get(c, {}).get("f1")) for n in names) + " |")
    L += ["", "## Requirement confusion on true positives (rows = my gold level, columns = predicted)", ""]
    for n in names:
        conf = results[n].get("req_confusion", {})
        cells = "; ".join(f"gold {g} -> " + ", ".join(f"{p} {k}" for p, k in sorted(row.items()))
                          for g, row in sorted(conf.items())) or "no true positives"
        L.append(f"- **{n.upper()}**: {cells}")
    empties = {n: results[n].get("empty_postings", []) for n in names if results[n].get("empty_postings")}
    if empties:
        L += ["", "Postings with ZERO predicted skills (check these for a broken extraction): " +
              "; ".join(f"{n.upper()}: {', '.join(v[:8])}" for n, v in empties.items())]
    L += ["", "## Error analysis (postings in which the skill is missed / over-extracted)", ""]
    for n in names:
        e = results[n]["errors"]
        L += [f"**{n.upper()}** most missed: " + (", ".join(f"{s} ({k})" for s, k in e["most_missed"]) or "none"), "",
              f"**{n.upper()}** most over-extracted: " + (", ".join(f"{s} ({k})" for s, k in e["most_over_extracted"]) or "none"), ""]
    L += ["## Downstream sensitivity: does the extractor change the top-N gap list?", ""]
    if sensitivity:
        L += ["| Extractor | Spearman rho vs gold | Jaccard@N vs gold | Enter top-N | Leave top-N |", "|---|---|---|---|---|"]
        for n, s in sensitivity.items():
            L.append(f"| {n.upper()} | {with_ci(s['spearman'], s.get('spearman_ci95'))} | "
                     f"{with_ci(s['jaccard_top_n'], s.get('jaccard_ci95'))} | {', '.join(s['entering'][:10]) or '-'} | "
                     f"{', '.join(s['exiting'][:10]) or '-'} |")
    else:
        L.append("not computed")
    L += ["", "## Hallucination audit", ""]
    if audit and audit["judged"]:
        c = audit["counts"]
        L += [f"{audit['judged']} of {audit['sampled']} sampled false positives judged: gold miss {c.get('gold_miss', 0)}, "
              f"normalization error {c.get('normalization_error', 0)}, not a skill {c.get('not_a_skill', 0)}, "
              f"truly absent from the posting {c.get('truly_absent', 0)}.",
              f"Estimated share of false positives that are fabrications: {f3(audit['estimated_true_hallucination_rate_of_fp'])}; "
              f"estimated precision if the posting-supported ones (gold misses, wording misses) count as correct: "
              f"{f3(audit['estimated_adjusted_precision'])} (a small-sample estimate). Scored predictions have already passed "
              "the evidence guard, so fabrications are the guard's leakage; the guard's catch rate is the evidence-fail column."]
    else:
        L.append("not done yet: run `eval-audit-sample`, fill the `verdict` column, then `eval-audit-summary`.")
    L += ["", "## Test-split usage record", ""]
    if split == "test" and test_runs:
        L += [f"{len(test_runs)} configuration(s) evaluated on test (each row is one configuration):"] + \
             [f"- {e} / {m} / {p}: {k} record(s), first on {t}" for e, m, p, k, t in test_runs]
        L.append("More than one E3 or E2 configuration here means the test set was used for selection; say so in the write-up.")
    elif split == "test":
        L.append("no test-split records yet")
    else:
        L.append("dev split (used for tuning prompts and few-shot settings); test numbers are reported separately.")
    L += ["", "## Limitations", ""] + [f"- {n}" for n in notes]
    return "\n".join(L) + "\n"
