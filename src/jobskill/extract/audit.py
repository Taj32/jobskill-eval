"""Diagnose rejected LLM quotes: is the guard too strict, or is the model paraphrasing/fabricating?

For every rejected mention we find the closest span of the posting and classify the failure:
  near_miss    closest span is >= 0.90 similar  -> formatting/punctuation; the guard (or prompt) is the problem
  paraphrase   0.70-0.90                        -> the model reworded the text
  fabricated   < 0.70                           -> nothing like it in the posting
  surface_missing / too_long / empty            -> the other guard rules
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from jobskill.extract.evidence import _BOUNDARY, normalize_for_match

NEAR, PARAPHRASE = 0.90, 0.70


@dataclass
class Diagnosis:
    posting_id: str
    surface: str
    reason: str
    quote: str
    category: str
    similarity: float | None
    closest: str


def closest_span(quote_norm: str, text_norm: str) -> tuple[float, str]:
    """Best-matching window of the posting for a (normalized) quote: (similarity 0-1, text)."""
    n = len(quote_norm)
    if not n or not text_norm:
        return 0.0, ""
    if quote_norm in text_norm:
        return 1.0, quote_norm
    step = max(n // 6, 1)
    best, best_i = 0.0, 0
    for i in range(0, max(len(text_norm) - n, 0) + 1, step):
        window = text_norm[i:i + n]
        sm = SequenceMatcher(None, quote_norm, window, autojunk=False)
        if sm.real_quick_ratio() <= best or sm.quick_ratio() <= best:
            continue
        r = sm.ratio()
        if r > best:
            best, best_i = r, i
    lo, hi = max(best_i - step, 0), min(best_i + n + step, len(text_norm))
    return best, text_norm[lo:hi]


def classify(reason: str, similarity: float | None) -> str:
    if reason == "surface_not_in_quote":
        return "surface_missing"
    if reason == "quote_too_long":
        return "too_long"
    if reason == "empty_quote":
        return "empty"
    if similarity is None:
        return "fabricated"
    return "near_miss" if similarity >= NEAR else "paraphrase" if similarity >= PARAPHRASE else "fabricated"


def diagnose(rejected: list[dict], texts: dict[str, str]) -> list[Diagnosis]:
    """rejected: dicts with posting_id, surface, evidence_quote, reject_reason."""
    cache: dict[str, str] = {}
    out: list[Diagnosis] = []
    for m in rejected:
        pid, reason = m["posting_id"], m["reject_reason"] or "unknown"
        text_norm = cache.setdefault(pid, normalize_for_match(texts.get(pid, "")))
        quote = m["evidence_quote"] or ""
        sim, closest = (None, "")
        if reason == "quote_not_in_text":
            sim, closest = closest_span(normalize_for_match(quote).strip(_BOUNDARY), text_norm)
        out.append(Diagnosis(pid, m["surface"], reason, quote, classify(reason, sim), sim, closest))
    return out


def summarize(diags: list[Diagnosis]) -> dict[str, int]:
    return dict(Counter(d.category for d in diags))
