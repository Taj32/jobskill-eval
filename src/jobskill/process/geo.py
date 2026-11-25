"""Location string -> geo bucket, for a US-wide search.

Decision (2026-11-24): the filter asks "is this posting in the United States?", not "is it in one of
four metros". Keep with US evidence; drop with non-US evidence; no evidence -> `unplaced` policy.

Buckets (informational only): boston / nyc / philadelphia / dc (preferred metros), us_remote,
us_other (a US location outside those metros), unplaced (kept for lack of evidence).
Returns bucket None when the posting should be dropped.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_SPLIT = re.compile(r"\s*(?:;|\||\n|/|\bor\b)\s*", re.I)


def _compile(patterns: list[str]) -> list[re.Pattern]:
    return [re.compile(p, re.I) for p in patterns]


def _word_alternation(names: list[str]) -> re.Pattern:
    """Whole-word, case-insensitive alternation of literal names."""
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"\b(?:{alts})\b", re.I)


@dataclass
class GeoRules:
    buckets: dict[str, list[re.Pattern]]
    remote: list[re.Pattern]
    us_markers: list[re.Pattern]
    non_us_markers: list[re.Pattern]
    us_states: re.Pattern
    us_cities: re.Pattern
    non_us_cities: re.Pattern
    state_codes: re.Pattern  # case-sensitive: ", TX"
    unplaced: str = "keep"
    order: list[str] = field(default_factory=list)

    @classmethod
    def from_config(cls, cfg: dict) -> GeoRules:
        buckets = {name: _compile(pats) for name, pats in cfg["buckets"].items()}
        codes = "|".join(cfg["us_state_codes"])
        unplaced = str(cfg.get("unplaced", "keep"))
        if unplaced not in ("keep", "drop"):
            raise ValueError("geo.unplaced must be 'keep' or 'drop'")
        return cls(
            buckets=buckets,
            remote=_compile(cfg["remote"]),
            us_markers=_compile(cfg["us_markers"]),
            non_us_markers=_compile(cfg["non_us_markers"]),
            us_states=_word_alternation(cfg["us_states"]),
            us_cities=_word_alternation(cfg["us_cities"]),
            non_us_cities=_word_alternation(cfg["non_us_cities"]),
            state_codes=re.compile(rf",\s*(?:{codes})\b"),
            unplaced=unplaced,
            order=list(buckets),
        )


def split_locations(location: str | None) -> list[str]:
    parts = [p for p in _SPLIT.split(location or "") if p.strip()]
    return parts or ([location.strip()] if location and location.strip() else [])


def classify_location(location: str | None, rules: GeoRules) -> tuple[str | None, int]:
    """Return (bucket or None to drop, number of distinct locations listed)."""
    if not location or not location.strip():
        return None, 0
    parts = split_locations(location)
    n = len(parts)
    metro = next(
        (b for b in rules.order if any(p.search(part) for part in parts for p in rules.buckets[b])), None
    )
    is_remote = any(p.search(location) for p in rules.remote)
    strong_us = bool(
        metro
        or any(p.search(location) for p in rules.us_markers)
        or rules.us_states.search(location)
        or rules.us_cities.search(location)
    )
    if strong_us:
        return metro or ("us_remote" if is_remote else "us_other"), n
    non_us = bool(
        any(p.search(location) for p in rules.non_us_markers) or rules.non_us_cities.search(location)
    )
    if non_us:  # e.g. "Tel Aviv, IL" (Israel) must not be rescued by the ", IL" state code
        return None, n
    if rules.state_codes.search(location):
        return ("us_remote" if is_remote else "us_other"), n
    if rules.unplaced == "keep":  # "Hybrid", "Remote", "Distributed": no evidence either way
        return ("us_remote" if is_remote else "unplaced"), n
    return None, n
