"""Presence precision/recall/F1 (micro and macro), requirement accuracy on true positives, error tables,
and bootstrap confidence intervals over postings (spec s11)."""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from collections.abc import Callable

METRICS = ("micro_precision", "micro_recall", "micro_f1", "macro_f1", "requirement_accuracy")


def prf(tp: int, fp: int, fn: int) -> tuple[float | None, float | None, float | None]:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    # F1 = 2TP / (2TP + FP + FN): 0 when items exist but none match (a category the extractor missed entirely
    # must count as 0 in the macro average, not vanish from it); undefined only when there is nothing at all.
    denom = 2 * tp + fp + fn
    return p, r, (2 * tp / denom if denom else None)


def per_posting(gold: dict[str, str], pred: dict[str, str], cat_of: Callable[[str], str]) -> dict[str, list[int]]:
    """{category: [tp, fp, fn, requirement_correct]} for ONE posting."""
    out: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for skill in set(gold) | set(pred):
        row = out[cat_of(skill)]
        if skill in gold and skill in pred:
            row[0] += 1
            row[3] += gold[skill] == pred[skill]
        elif skill in pred:
            row[1] += 1
        else:
            row[2] += 1
    return dict(out)


def _pool(rows: list[dict[str, list[int]]]) -> dict[str, list[int]]:
    tot: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        for cat, v in r.items():
            for i in range(4):
                tot[cat][i] += v[i]
    return dict(tot)


def _metrics(pooled: dict[str, list[int]]) -> dict:
    tp = sum(v[0] for v in pooled.values())
    fp = sum(v[1] for v in pooled.values())
    fn = sum(v[2] for v in pooled.values())
    ok = sum(v[3] for v in pooled.values())
    p, r, f = prf(tp, fp, fn)
    by_cat = {}
    for cat, (ctp, cfp, cfn, _) in sorted(pooled.items()):
        cp, cr, cf = prf(ctp, cfp, cfn)
        by_cat[cat] = {"tp": ctp, "fp": cfp, "fn": cfn, "precision": cp, "recall": cr, "f1": cf}
    macro_cats = [c for c, v in by_cat.items() if c != "unmapped" and v["tp"] + v["fn"] > 0 and v["f1"] is not None]
    return {
        "tp": tp, "fp": fp, "fn": fn, "n_gold": tp + fn, "n_pred": tp + fp,
        "micro_precision": p, "micro_recall": r, "micro_f1": f,
        "macro_f1": sum(by_cat[c]["f1"] for c in macro_cats) / len(macro_cats) if macro_cats else None,
        "requirement_accuracy": ok / tp if tp else None,
        "unsupported_rate": 1 - p if p is not None else None,   # 1 - precision (spec s11), post-guard
        "by_category": by_cat,
    }


def evaluate(gold: dict[str, dict[str, str]], pred: dict[str, dict[str, str]], cat_of: Callable[[str], str],
             n_boot: int = 1000, seed: int = 7) -> dict:
    """Scores over the postings in `gold`. A posting with no prediction counts as predicting nothing."""
    pids = sorted(gold)
    rows = {pid: per_posting(gold[pid], pred.get(pid, {}), cat_of) for pid in pids}
    out = _metrics(_pool(list(rows.values())))
    rnd = random.Random(seed)
    boots: dict[str, list[float]] = {m: [] for m in METRICS + ("unsupported_rate",)}
    for _ in range(n_boot if len(pids) > 1 else 0):
        m = _metrics(_pool([rows[rnd.choice(pids)] for _ in pids]))
        for k in boots:
            if m[k] is not None:
                boots[k].append(m[k])
    out["ci95"] = {k: (sorted(v)[int(0.025 * len(v))], sorted(v)[min(int(0.975 * len(v)), len(v) - 1)])
                   for k, v in boots.items() if v}
    out["n_postings"] = len(pids)
    return out


def error_tables(gold: dict[str, dict[str, str]], pred: dict[str, dict[str, str]], top: int = 20) -> dict:
    """Most-missed and most over-extracted skills (counted in postings)."""
    missed: Counter = Counter()
    extra: Counter = Counter()
    for pid in gold:
        g, p = gold[pid], pred.get(pid, {})
        missed.update(s for s in g if s not in p)
        extra.update(s for s in p if s not in g)
    return {"most_missed": missed.most_common(top), "most_over_extracted": extra.most_common(top)}


def false_positives(gold: dict, pred: dict) -> list[tuple[str, str]]:
    return sorted((pid, s) for pid in gold for s in pred.get(pid, {}) if s not in gold[pid])


def requirement_confusion(gold: dict[str, dict[str, str]], pred: dict[str, dict[str, str]]) -> dict[str, dict[str, int]]:
    """{gold requirement: {predicted requirement: count}} over true-positive (posting, skill) pairs."""
    out: dict[str, dict[str, int]] = {}
    for pid, g in gold.items():
        for skill, req in g.items():
            if skill in pred.get(pid, {}):
                row = out.setdefault(req, {})
                row[pred[pid][skill]] = row.get(pred[pid][skill], 0) + 1
    return out
