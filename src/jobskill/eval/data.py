"""Gold and prediction label sets in ONE shared label space.

A label set is {skill: requirement} per posting. Skills are canonical names, or "new:<text>" for skills the
dictionary does not know: gold and predictions both use that rule, so an unknown skill is never unfairly
counted against an extractor just because the dictionary lacks it. Soft skills are dropped on both sides.
"""
from __future__ import annotations

from jobskill.extract.e0 import E0Extractor
from jobskill.extract.normalize import Dictionary, norm_key
from jobskill.gold.agreement import canonical_sets
from jobskill.gold.labels import NEW_PREFIX

RANK = {"required": 2, "preferred": 1, "unspecified": 0}


def scoring_key(key: str) -> str:
    """Light, SYMMETRIC normalization of unknown-skill keys so gold and predictions match on trivial variants:
    case, hyphens (already in norm_key) and a trailing plural s ("data pipelines" == "data pipeline"). It is
    applied identically to both sides and uses no labels, so it cannot favor an extractor."""
    if not key.startswith(NEW_PREFIX):
        return key
    words = norm_key(key[len(NEW_PREFIX):]).split()
    if words and len(words[-1]) > 3 and words[-1].endswith("s") and not words[-1].endswith(("ss", "us", "is")):
        words[-1] = words[-1][:-1]
    return NEW_PREFIX + " ".join(words)


def normalize_new_keys(sets: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for pid, skills in sets.items():
        merged: dict[str, str] = {}
        for k, req in skills.items():
            sk = scoring_key(k)
            if sk not in merged or RANK[req] > RANK[merged[sk]]:
                merged[sk] = req
        out[pid] = merged
    return out


def skill_category(skill: str, dictionary: Dictionary) -> str:
    return dictionary.category(skill) if skill in dictionary.entries else "unmapped"


def drop_soft(sets: dict[str, dict[str, str]], dictionary: Dictionary) -> dict[str, dict[str, str]]:
    return {pid: {s: r for s, r in skills.items() if skill_category(s, dictionary) != "soft"}
            for pid, skills in sets.items()}


def closed_view(sets: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """Only dictionary skills (no `new:` keys): the closed-vocabulary comparison, free of string-mismatch noise
    on skills the dictionary does not know."""
    return {pid: {s: r for s, r in skills.items() if not s.startswith(NEW_PREFIX)} for pid, skills in sets.items()}


def gold_sets(labels: dict, done: dict, sample: list[dict], dictionary: Dictionary, split: str,
              pass_no: int = 1) -> dict[str, dict[str, str]]:
    """Gold = completed pass-1 labels of the split's postings (pass 2 only measures consistency)."""
    out = {}
    for r in sorted(sample, key=lambda r: r["posting_id"]):
        pid = r["posting_id"]
        if r["split"] == split and (pid, pass_no) in done:
            out[pid] = canonical_sets(labels.get((pid, pass_no), {}), dictionary)
    return normalize_new_keys(drop_soft(out, dictionary))


def gold_surfaces(labels: dict, pid: str, dictionary: Dictionary, pass_no: int = 1) -> dict[str, str]:
    """{canonical or new:key -> surface the annotator typed}, used to build few-shot examples."""
    out: dict[str, str] = {}
    for key, info in labels.get((pid, pass_no), {}).items():
        canon = (dictionary.normalize_all(key[len(NEW_PREFIX):]) or [key]) if key.startswith(NEW_PREFIX) else [key]
        for c in canon:
            out.setdefault(c, info.get("surface") or key)
    return out


def _resolve(surface: str, guess: str, dictionary: Dictionary) -> list[str]:
    canon = dictionary.normalize_all(surface) or dictionary.normalize_all(guess or "")
    if canon:
        return canon
    key = norm_key(surface)
    return [NEW_PREFIX + key] if key else []


def mentions_to_sets(mentions: list[dict], dictionary: Dictionary,
                     posting_ids: list[str]) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, dict]]]:
    """Evidence-passing mentions -> (label sets, meta[pid][skill] = {surface, quote}); strongest requirement wins."""
    sets: dict[str, dict[str, str]] = {pid: {} for pid in posting_ids}
    meta: dict[str, dict[str, dict]] = {pid: {} for pid in posting_ids}
    for m in mentions:
        pid = m["posting_id"]
        if pid not in sets or not m.get("evidence_ok", True):
            continue
        for c in _resolve(m["surface"] or "", m.get("canonical_guess") or "", dictionary):
            if c not in sets[pid] or RANK[m["requirement"]] > RANK[sets[pid][c]]:
                sets[pid][c] = m["requirement"]
            meta[pid].setdefault(c, {"surface": m["surface"], "quote": m.get("evidence_quote") or ""})
    # the symmetric normalization renames some keys ("prompting skills" -> "prompting skill"): re-key the evidence
    # details too, or the audit looks them up under the old key and finds nothing
    rekeyed: dict[str, dict[str, dict]] = {pid: {} for pid in posting_ids}
    for pid, details in meta.items():
        for key, value in details.items():
            rekeyed[pid].setdefault(scoring_key(key), value)
    return normalize_new_keys(drop_soft(sets, dictionary)), rekeyed


def evidence_failure(mentions: list[dict], posting_ids: list[str]) -> tuple[int, int]:
    """(raw items failing the evidence guard, raw items), BEFORE any filtering (spec s11)."""
    ids = set(posting_ids)
    rel = [m for m in mentions if m["posting_id"] in ids]
    return sum(1 for m in rel if not m["evidence_ok"]), len(rel)


def e0_sets(texts: dict[str, str], dictionary: Dictionary) -> tuple[dict, dict]:
    ex = E0Extractor(dictionary)
    sets: dict[str, dict[str, str]] = {}
    meta: dict[str, dict[str, dict]] = {}
    for pid, text in texts.items():
        ms = ex.extract(text)
        sets[pid] = {m.canonical: m.requirement for m in ms}
        meta[pid] = {m.canonical: {"surface": m.surface, "quote": m.evidence_quote} for m in ms}
    return drop_soft(sets, dictionary), meta
