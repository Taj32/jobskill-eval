"""Intra-annotator agreement between two labeling passes (spec s10).

  presence κ     over the UNION of (posting, skill) pairs: present in pass 1? present in pass 2?
  requirement κ  over the pairs present in BOTH passes: required / preferred / unspecified
A bootstrap over postings gives a confidence interval (n = 15 is small, so the interval matters).
"""
from __future__ import annotations

import random

from jobskill.extract.normalize import Dictionary
from jobskill.gold.labels import NEW_PREFIX

_RANK = {"required": 2, "preferred": 1, "unspecified": 0}


def cohen_kappa(a: list, b: list) -> float | None:
    n = len(a)
    if n == 0 or n != len(b):
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    cats = set(a) | set(b)
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def canonical_sets(labels: dict[str, dict], dictionary: Dictionary) -> dict[str, str]:
    """{raw key: info} for one posting+pass -> {canonical skill: requirement}; new keys the dictionary has since
    learned are resolved, two keys resolving to one skill keep the strongest requirement."""
    out: dict[str, str] = {}
    for key, info in labels.items():
        canon = (dictionary.normalize_all(key[len(NEW_PREFIX):]) or [key]) if key.startswith(NEW_PREFIX) else [key]
        for c in canon:
            if c not in out or _RANK[info["requirement"]] > _RANK[out[c]]:
                out[c] = info["requirement"]
    return out


def pair_table(set1: dict[str, dict[str, str]], set2: dict[str, dict[str, str]]) -> list[dict]:
    """One row per (posting, skill) in the union, for postings that have BOTH passes."""
    rows = []
    for pid in sorted(set(set1) & set(set2)):
        for skill in sorted(set(set1[pid]) | set(set2[pid])):
            rows.append({"posting_id": pid, "skill": skill, "in1": skill in set1[pid], "in2": skill in set2[pid],
                         "req1": set1[pid].get(skill), "req2": set2[pid].get(skill)})
    return rows


def _kappas(rows: list[dict]) -> tuple[float | None, float | None]:
    presence = cohen_kappa([r["in1"] for r in rows], [r["in2"] for r in rows])
    shared = [r for r in rows if r["in1"] and r["in2"]]
    return presence, cohen_kappa([r["req1"] for r in shared], [r["req2"] for r in shared])


def agreement(set1: dict[str, dict[str, str]], set2: dict[str, dict[str, str]], n_boot: int = 1000,
              seed: int = 0) -> dict:
    rows = pair_table(set1, set2)
    pids = sorted({r["posting_id"] for r in rows})
    presence, requirement = _kappas(rows)
    shared = [r for r in rows if r["in1"] and r["in2"]]
    by_post: dict[str, list[dict]] = {p: [] for p in pids}
    for r in rows:
        by_post[r["posting_id"]].append(r)
    rnd, boots = random.Random(seed), []
    for _ in range(n_boot if len(pids) > 1 else 0):
        sample = [r for p in (rnd.choice(pids) for _ in pids) for r in by_post[p]]
        k = _kappas(sample)[0]
        if k is not None:
            boots.append(k)
    boots.sort()
    ci = (boots[int(0.025 * len(boots))], boots[min(int(0.975 * len(boots)), len(boots) - 1)]) if boots else None
    return {
        "postings": len(pids), "pairs": len(rows),
        "percent_agreement_presence": sum(r["in1"] == r["in2"] for r in rows) / len(rows) if rows else None,
        "kappa_presence": presence, "kappa_presence_ci95": ci,
        "shared_pairs": len(shared), "kappa_requirement": requirement,
        "percent_agreement_requirement": (sum(r["req1"] == r["req2"] for r in shared) / len(shared)) if shared else None,
        "disagreements": [r for r in rows if r["in1"] != r["in2"] or (r["in1"] and r["req1"] != r["req2"])],
    }


def describe(kappa: float | None) -> str:
    """Landis & Koch style rule-of-thumb wording (a convention, not a test)."""
    if kappa is None:
        return "undefined"
    for cut, word in ((0.8, "almost perfect"), (0.6, "substantial"), (0.4, "moderate"), (0.2, "fair"), (0.0, "slight")):
        if kappa >= cut:
            return word
    return "poor (worse than chance)"
