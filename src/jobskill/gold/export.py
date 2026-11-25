"""Turn replayed gold events into rows for the `gold_labels` table, and list skills the dictionary lacks."""
from __future__ import annotations

from jobskill.extract.normalize import Dictionary
from jobskill.extract.suggest import suggest_canonical
from jobskill.gold.labels import NEW_PREFIX

_RANK = {"required": 2, "preferred": 1, "unspecified": 0}


def gold_rows(labels: dict, done: dict, sample_by_id: dict[str, dict], dictionary: Dictionary,
              skill_ids: dict[str, int], only_done: bool = True) -> list[dict]:
    """One row per (posting, pass, canonical skill). Only COMPLETED (posting, pass) pairs by default, so a
    half-labeled posting never leaks into scoring. A new-skill key that the dictionary has since learned is
    resolved to its canonical skill; two keys resolving to one skill keep the strongest requirement."""
    merged: dict[tuple, dict] = {}
    for (pid, pass_no), skills in labels.items():
        if pid not in sample_by_id or (only_done and (pid, pass_no) not in done):
            continue
        for key, info in skills.items():
            if key.startswith(NEW_PREFIX):
                canon = dictionary.normalize_all(key[len(NEW_PREFIX):]) or [key]
            else:
                canon = [key]
            for c in canon:
                k = (pid, pass_no, c)
                row = {"posting_id": pid, "annotator_pass": pass_no, "canonical": c,
                       "is_new": c.startswith(NEW_PREFIX), "requirement": info["requirement"],
                       "labeled_at": info["ts"], "split": sample_by_id[pid]["split"],
                       "surface": info.get("surface"), "skill_id": skill_ids.get(c)}
                if k not in merged or _RANK[row["requirement"]] > _RANK[merged[k]["requirement"]]:
                    merged[k] = row
    return sorted(merged.values(), key=lambda r: (r["posting_id"], r["annotator_pass"], r["canonical"]))


def new_skill_rows(rows: list[dict], dictionary: Dictionary) -> list[dict]:
    """Free-text gold skills ranked by postings; same columns as unmatched_surfaces.csv so `apply-aliases` takes it."""
    agg: dict[str, dict] = {}
    for r in rows:
        if not r["is_new"]:
            continue
        text = r["canonical"][len(NEW_PREFIX):]
        a = agg.setdefault(text, {"surface": text, "postings": set(), "mentions": 0, "example": r.get("surface") or ""})
        a["postings"].add(r["posting_id"])
        a["mentions"] += 1
    out = [{"surface": a["surface"], "postings": len(a["postings"]), "mentions": a["mentions"],
            "llm_canonical_guess": "", "category": "", "example_quote": a["example"],
            "suggested": suggest_canonical(a["surface"], dictionary), "add_to_dictionary_as": ""}
           for a in agg.values()]
    return sorted(out, key=lambda r: (-r["postings"], -r["mentions"], r["surface"]))
