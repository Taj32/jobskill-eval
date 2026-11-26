"""Map stored mentions to canonical skills AT READ TIME with the current dictionary.

Extraction stores the model's surface phrase and guess; it never freezes a canonical name. So editing
config/skills.yaml and re-running `gaps` needs no re-extraction.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from jobskill.extract.normalize import Dictionary


@dataclass
class Unmatched:
    surface: str
    mentions: int = 0
    postings: set[str] = field(default_factory=set)
    guess: str = ""
    category: str = ""
    example: str = ""


def resolve_mentions(rows: list[dict], dictionary: Dictionary, extractor: str = "e2") -> tuple[list[dict], list[Unmatched]]:
    """rows: posting_id, surface, canonical_guess, canonical (stored), requirement, category, evidence_quote.

    Returns (resolved mentions: one dict per posting+canonical, unmatched surfaces ranked by postings).
    Order of attempts: surface, then the model's guess, then (E0 only) the stored canonical.
    """
    resolved: list[dict] = []
    unmatched: dict[str, Unmatched] = {}
    for r in rows:
        canon = dictionary.normalize_all(r["surface"]) or dictionary.normalize_all(r.get("canonical_guess") or "")
        if not canon and extractor == "e0" and r.get("canonical") in dictionary.entries:
            canon = [r["canonical"]]
        if canon:
            resolved += [{"posting_id": r["posting_id"], "canonical": c, "requirement": r["requirement"],
                          "surface": r["surface"], "evidence_quote": r.get("evidence_quote") or ""} for c in canon]
            continue
        key = (r["surface"] or "").strip().lower()
        u = unmatched.setdefault(key, Unmatched(key, guess=r.get("canonical_guess") or "",
                                                category=r.get("category") or "", example=r.get("evidence_quote") or ""))
        u.mentions += 1
        u.postings.add(r["posting_id"])
    ranked = sorted(unmatched.values(), key=lambda u: (-len(u.postings), -u.mentions, u.surface))
    return resolved, ranked
