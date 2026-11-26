"""Manual audit of false positives (spec s11). Every scored LLM prediction already passed the evidence guard, so its
words are in the posting; the audit asks WHY it is still a false positive against my gold labels."""
from __future__ import annotations

import csv
import random
from collections import Counter
from pathlib import Path

from jobskill.eval.fewshot import find_quote

VERDICTS = ("truly_absent", "gold_miss", "normalization_error", "not_a_skill")
VERDICT_HELP = {
    "gold_miss": "the posting names it as a skill and my gold labels missed it (the extractor was right)",
    "normalization_error": "named, but wording/mapping made it miss a gold label (e.g. a lumped compound, a wrong alias)",
    "not_a_skill": "the words are in the posting, but by my guidelines they are not a skill (duty, data type, soft, implied)",
    "truly_absent": "the posting does NOT contain it at all: a real fabrication that got past the guard",
}
FIELDS = ["posting_id", "track", "skill", "predicted_requirement", "surface", "evidence_quote", "closest_in_posting",
          "verdict", "notes"]


def sample_false_positives(fps: list[tuple[str, str]], n: int, seed: int) -> list[tuple[str, str]]:
    rnd = random.Random(seed)
    pool = sorted(fps)
    return sorted(rnd.sample(pool, min(n, len(pool))))


def audit_rows(sample: list[tuple[str, str]], pred: dict, meta: dict, texts: dict[str, str],
               tracks: dict[str, str]) -> list[dict]:
    rows = []
    for pid, skill in sample:
        m = meta.get(pid, {}).get(skill, {})
        surface = m.get("surface") or skill
        found = find_quote(texts.get(pid, ""), [surface, skill.removeprefix("new:")])
        rows.append({"posting_id": pid, "track": tracks.get(pid, ""), "skill": skill,
                     "predicted_requirement": pred[pid][skill], "surface": surface,
                     "evidence_quote": m.get("quote", ""), "closest_in_posting": found[1] if found else "(not found)",
                     "verdict": "", "notes": ""})
    return rows


def write_audit(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def merge_existing(rows: list[dict], old: list[dict]) -> tuple[list[dict], int]:
    """Refresh quote columns but keep verdict/notes already typed for the same (posting, skill)."""
    prior = {(r["posting_id"], r["skill"]): r for r in old}
    kept = 0
    for r in rows:
        o = prior.get((r["posting_id"], r["skill"]))
        if o and (o.get("verdict") or o.get("notes")):
            r["verdict"], r["notes"] = o.get("verdict", ""), o.get("notes", "")
            kept += 1
    return rows, kept


def read_audit(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def summarize_audit(rows: list[dict], tp: int, fp: int) -> dict:
    """Counts per verdict and an ESTIMATE of precision if gold misses were counted as correct."""
    bad = [r["verdict"] for r in rows if r["verdict"] and r["verdict"] not in VERDICTS]
    counts = Counter(r["verdict"] for r in rows if r["verdict"] in VERDICTS)
    judged = sum(counts.values())
    out = {"sampled": len(rows), "judged": judged, "unjudged": len(rows) - judged - len(bad),
           "invalid_verdicts": bad, "counts": dict(counts)}
    if judged:
        share = {v: counts[v] / judged for v in VERDICTS}
        out["shares"] = share
        out["estimated_true_hallucination_rate_of_fp"] = share["truly_absent"]
        # "supported" = the posting really names the skill: a gold miss or a wording/mapping miss
        supported = share["gold_miss"] + share["normalization_error"]
        out["estimated_adjusted_precision"] = (tp + fp * supported) / (tp + fp) if tp + fp else None
        out["estimated_hallucination_rate_of_all_predictions"] = fp * share["truly_absent"] / (tp + fp) if tp + fp else None
    return out
