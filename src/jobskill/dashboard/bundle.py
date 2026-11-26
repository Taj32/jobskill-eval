"""Assemble the dashboard bundle from the analysis outputs (pure functions; the CLI feeds them data and writes files).

Everything in the bundle is derived data (counts, rates, demand percentages, short evidence quotes). No full posting
text is included, and the author's own skill ratings are included only in a private bundle.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from jobskill.dashboard.core import PRIVATE_COLS

LABELS = {"e0": "E0 keyword search", "e2": "E2 language model (zero-shot)", "e3": "E3 language model (few-shot)"}
VERDICT_LABELS = {"gold_miss": "Posting names it; my labels missed it", "normalization_error": "Wording or mapping mismatch",
                  "not_a_skill": "Named, but not a skill", "truly_absent": "Not in the posting at all"}


def wilson(x: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion x/n."""
    if n <= 0:
        return 0.0, 1.0
    p, d = x / n, 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, sort_keys=False, default=str), encoding="utf-8")


def copy_matrix(src: Path, dst: Path, private: bool) -> int:
    """Copy a gap matrix CSV; a public copy drops the author's ratings and everything derived from them."""
    with open(src, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        cols = [c for c in reader.fieldnames if private or c not in PRIVATE_COLS]
        rows = [{c: r[c] for c in cols} for r in reader]
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


# ---------------------------------------------------------------- evaluation
def _view(m: dict | None) -> dict | None:
    if not m:
        return None
    ci = m.get("ci95", {})
    return {"precision": m["micro_precision"], "recall": m["micro_recall"], "f1": m["micro_f1"], "macro_f1": m.get("macro_f1"),
            "req_acc": m.get("requirement_accuracy"), "n_gold": m["n_gold"], "n_pred": m["n_pred"],
            "tp": m["tp"], "fp": m["fp"], "fn": m["fn"],
            "ci": {"precision": ci.get("micro_precision"), "recall": ci.get("micro_recall"), "f1": ci.get("micro_f1"),
                   "req_acc": ci.get("requirement_accuracy")}}


def audit_bundle(rows: list[dict], tp: int, fp: int, extractor: str = "e2") -> dict | None:
    """Verdict counts with Wilson intervals, and what they imply for the extractor's precision."""
    judged = [r["verdict"] for r in rows if r.get("verdict") in VERDICT_LABELS]
    if not judged:
        return None
    n = len(judged)
    counts = {v: judged.count(v) for v in VERDICT_LABELS}
    share = {v: counts[v] / n for v in counts}
    supported = share["gold_miss"] + share["normalization_error"]
    return {"extractor": extractor, "sampled": len(rows), "judged": n, "false_positives_total": fp, "true_positives": tp,
            "counts": counts, "shares": share, "ci": {v: list(wilson(counts[v], n)) for v in counts},
            "labels": VERDICT_LABELS, "supported_share": supported, "supported_ci": list(wilson(counts["gold_miss"] + counts["normalization_error"], n)),
            "precision_measured": tp / (tp + fp) if tp + fp else None,
            "precision_if_supported_correct": (tp + fp * supported) / (tp + fp) if tp + fp else None,
            "fabrication_share_of_all_predictions": fp * share["truly_absent"] / (tp + fp) if tp + fp else None,
            "fabrication_ci_of_all_predictions": [fp * x / (tp + fp) for x in wilson(counts["truly_absent"], n)] if tp + fp else None}


def eval_bundle(metrics_json: dict, audit_rows: list[dict] | None = None, kappa: dict | None = None,
                audit_extractor: str = "e2") -> dict:
    results = metrics_json.get("results", {})
    out: dict = {"split": "test", "extractors": {}, "sensitivity": {}, "audit": None, "kappa": kappa}
    for name, r in results.items():
        m, cl = r["metrics"], r.get("cost_latency") or {}
        out["extractors"][name] = {
            "label": LABELS.get(name, name.upper()), "version": r.get("version"), "open": _view(m), "closed": _view(r.get("closed")),
            "evidence_fail": (r.get("evidence") or {}).get("rate"), "evidence_items": (r.get("evidence") or {}).get("total"),
            "unsupported": m.get("unsupported_rate"), "latency_s_per_1000": cl.get("latency_s_per_1000"),
            "usd_per_1000": cl.get("hosted_equivalent_usd_per_1000"), "tokens_in": cl.get("tokens_in_per_posting"),
            "most_missed": r.get("errors", {}).get("most_missed", [])[:10],
            "most_over_extracted": r.get("errors", {}).get("most_over_extracted", [])[:10],
            "req_confusion": r.get("req_confusion", {})}
    first = next(iter(out["extractors"].values()), None)
    if first:
        out["n_postings"] = results[next(iter(results))]["metrics"].get("n_postings")
        out["n_gold_pairs"] = first["open"]["n_gold"]
        closed = first.get("closed")
        out["gold_in_dictionary"] = closed["n_gold"] / first["open"]["n_gold"] if closed and first["open"]["n_gold"] else None
    for name, s in (metrics_json.get("sensitivity") or {}).items():
        out["sensitivity"][name] = {"spearman": s.get("spearman"), "jaccard": s.get("jaccard_top_n"),
                                    "spearman_ci": s.get("spearman_ci95"), "jaccard_ci": s.get("jaccard_ci95")}
    if audit_rows and audit_extractor in results:
        m = results[audit_extractor]["metrics"]
        out["audit"] = audit_bundle(audit_rows, m["tp"], m["fp"], audit_extractor)
    return out


# ---------------------------------------------------------------- posting explorer (gold vs prediction)
def explorer_bundle(postings: dict[str, dict], gold: dict[str, dict[str, str]], pred: dict[str, dict[str, str]],
                    meta: dict[str, dict[str, dict]], audit: dict[tuple[str, str], str] | None = None,
                    max_quote: int = 200) -> dict:
    """One entry per test posting; one row per skill with status TP / FP / FN (against the hand labels)."""
    audit = audit or {}
    out = []
    for pid in sorted(postings):
        g, p = gold.get(pid, {}), pred.get(pid, {})
        rows = []
        for skill in sorted(set(g) | set(p)):
            status = "TP" if skill in g and skill in p else "FP" if skill in p else "FN"
            d = (meta.get(pid, {}) or {}).get(skill, {}) if skill in p else {}
            rows.append({"skill": skill, "gold": g.get(skill), "pred": p.get(skill), "status": status,
                         "surface": d.get("surface"), "quote": (d.get("quote") or "")[:max_quote],
                         "audit": audit.get((pid, skill))})
        rows.sort(key=lambda r: ({"TP": 0, "FP": 1, "FN": 2}[r["status"]], r["skill"]))
        info = postings[pid]
        out.append({"posting_id": pid, "title": info.get("title", ""), "company": info.get("company", ""),
                    "track": info.get("track", ""), "url": info.get("url", ""), "rows": rows})
    return {"extractor": "e2", "split": "test", "postings": out}


# ---------------------------------------------------------------- funnel
def funnel_bundle(rows: list[tuple], stages: list[str], corpus: dict | None = None) -> dict:
    """rows: (track, stage ('kept' or the stage that dropped it), stratum, count)."""
    tracks: dict[str, dict] = {}
    for track, stage, stratum, n in rows:
        t = tracks.setdefault(track, {"total": 0, "dropped": dict.fromkeys(stages, 0), "kept": {}})
        t["total"] += n
        if stage == "kept":
            t["kept"][stratum or "main"] = t["kept"].get(stratum or "main", 0) + n
        else:
            t["dropped"][stage] = t["dropped"].get(stage, 0) + n
    for t in tracks.values():
        remaining, t["remaining"] = t["total"], {}
        for s in stages:
            remaining -= t["dropped"].get(s, 0)
            t["remaining"][s] = remaining
        t["kept_total"] = sum(t["kept"].values())
    return {"stages": stages, "tracks": tracks, "corpus": corpus or {}}


def projects_bundle(projects: list[dict]) -> dict:
    return {"projects": [{"key": p["key"], "name": p["name"], "covers": list(p["covers"]), "sessions": float(p["sessions"]),
                          "artifact": p["artifact"], "notes": p.get("notes", "")} for p in projects]}


def write_bundle_dir(out: Path, meta: dict, eval_json: dict, explorer: dict, projects: dict, funnel: dict,
                     matrix_sources: dict[str, Path], private: bool, texts: dict[str, str] | None = None) -> list[str]:
    """Write one dashboard bundle directory. A public bundle (private=False) never contains the author's skill ratings."""
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("gap_matrix_*.csv"):
        old.unlink()
    files = []
    for track, src in sorted(matrix_sources.items()):
        copy_matrix(src, out / f"gap_matrix_{track}.csv", private)
        files.append(f"gap_matrix_{track}.csv")
    write_json(out / "meta.json", {**meta, "private": private})
    write_json(out / "eval.json", eval_json)
    write_json(out / "explorer.json", explorer)
    write_json(out / "projects.json", projects)
    write_json(out / "funnel.json", funnel)
    files += ["meta.json", "eval.json", "explorer.json", "projects.json", "funnel.json"]
    for name, text in (texts or {}).items():
        (out / name).write_text(text, encoding="utf-8")
        files.append(name)
    return files
