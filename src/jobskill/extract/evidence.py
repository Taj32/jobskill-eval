"""Evidence guard: an LLM-extracted skill survives only if its quote really is in the posting."""
from __future__ import annotations

import re
import unicodedata

MAX_QUOTE_CHARS = 200
_PUNCT = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-",
    "\u2212": "-", "\u2026": "...", "\u00ad": None,  # soft hyphen is invisible: drop it
})
_BOUNDARY = " \t.,;:!?-\u2022*\"'()[]"  # punctuation at the edges of a quote carries no evidence
_LIST_MARKER = re.compile(r"(?m)^\s*[-\u2022*]\s+")


def normalize_for_match(text: str) -> str:
    """NFKC, straighten quotes/dashes, casefold, drop line-start bullets, treat in-word hyphens as spaces,
    collapse whitespace."""
    t = unicodedata.normalize("NFKC", text).translate(_PUNCT).casefold()
    t = _LIST_MARKER.sub(" ", t)
    t = re.sub(r"(?<=\w)-(?=\w)", " ", t)  # "hands-on" == "hands on" == "hands\u2011on": formatting, not content
    return re.sub(r"\s+", " ", t).strip()


def check_evidence(quote: str, surface: str, text_norm: str) -> tuple[bool, str | None]:
    """Return (ok, reject_reason). `text_norm` is normalize_for_match(posting text), computed once.

    Rules (spec s6): quote <= 200 chars, quote is a substring of the posting after normalization,
    and the surface phrase appears inside the quote as whole words.
    """
    if not quote or not quote.strip():
        return False, "empty_quote"
    if len(quote) > MAX_QUOTE_CHARS:
        return False, "quote_too_long"
    q = normalize_for_match(quote).strip(_BOUNDARY)  # tolerate a trailing period / leading bullet etc.
    if not q or q not in text_norm:
        return False, "quote_not_in_text"
    s = normalize_for_match(surface or "").strip(_BOUNDARY)
    if not s or not _contains_phrase(q, s):
        return False, "surface_not_in_quote"
    return True, None


def _contains_phrase(haystack: str, phrase: str) -> bool:
    """`phrase` occurs in `haystack` as whole words: "structured data" is NOT found inside "unstructured data"
    (a plain substring test accepted it)."""
    return re.search(r"(?<![a-z0-9_])" + re.escape(phrase) + r"(?![a-z0-9_])", haystack) is not None
