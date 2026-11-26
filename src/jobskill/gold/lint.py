"""Sanity checks on gold labels: catches placeholder text typed as a skill ("none", "n/a"), sentences, and noise.

It only REPORTS; fix a label in the labeler (Reopen, remove, mark done). Run it before the final evaluation so the
test set is cleaned by label text alone, never by looking at extractor output.
"""
from __future__ import annotations

from jobskill.gold.labels import NEW_PREFIX

PLACEHOLDERS = {"none", "n/a", "na", "nan", "null", "nil", "no", "nothing", "unknown", "tbd", "not applicable",
                "no skills", "no skill", "none listed", "none named", "-", "--", "?", "."}


def lint_labels(labels: dict, done: dict, sample: list[dict]) -> list[dict]:
    split = {r["posting_id"]: r["split"] for r in sample}
    out = []
    for (pid, pass_no), items in sorted(labels.items()):
        if (pid, pass_no) not in done:
            continue
        for key, info in sorted(items.items()):
            text = key[len(NEW_PREFIX):] if key.startswith(NEW_PREFIX) else key
            t = text.strip().lower()
            reason = kind = None
            if t in PLACEHOLDERS:
                reason, kind = "placeholder, not a skill (use the 'no skills named' checkbox instead)", "placeholder"
            elif len(t) > 60:
                reason, kind = "looks like a sentence, not a skill name", "sentence"
            elif t and not any(ch.isalnum() for ch in t):
                reason, kind = "no letters or digits", "noise"
            elif len(t) == 1 and t not in ("c", "r"):
                reason, kind = "single character", "noise"
            if reason:
                out.append({"posting_id": pid, "split": split.get(pid, "?"), "pass": pass_no, "key": key,
                            "requirement": info["requirement"], "reason": reason, "kind": kind})
    return out


def fix_findings(store, findings: list[dict], kinds: tuple[str, ...] = ("placeholder", "noise")) -> list[tuple]:
    """Remove the flagged labels through the append-only log (reopen, remove, mark done again), so the change is
    auditable. Only the given kinds are touched; the caller decides what counts. Returns [(posting, pass, key)]."""
    by_post: dict[tuple[str, int], list[str]] = {}
    for f in findings:
        if f["kind"] in kinds:
            by_post.setdefault((f["posting_id"], f["pass"]), []).append(f["key"])
    removed = []
    for (pid, pass_no), keys in sorted(by_post.items()):
        store.reopen(pid, pass_no)
        for key in keys:
            store.remove(pid, pass_no, key)
            removed.append((pid, pass_no, key))
        store.mark_done(pid, pass_no)
    return removed
