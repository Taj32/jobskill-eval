"""Truth-file loader. Validates ALL problems at once so you fix the file in one pass."""
from __future__ import annotations

import json
from pathlib import Path

from jobskill.models import TruthEntry

VALID_HAVE = (0, 0.5, 1, 2)
_NO_EVIDENCE = {"", "none", "n/a", "na"}


class TruthFileError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("truth file has problems:\n  - " + "\n  - ".join(problems))


def validate_truth(data: object, require_verified: bool = True) -> tuple[list[TruthEntry], list[str]]:
    problems: list[str] = []
    entries: list[TruthEntry] = []
    if not isinstance(data, dict) or not isinstance(data.get("skills"), list):
        return [], ["top level must be an object with a 'skills' list"]
    seen: dict[str, int] = {}
    for i, raw in enumerate(data["skills"]):
        label = f"skills[{i}]"
        if not isinstance(raw, dict):
            problems.append(f"{label}: not an object")
            continue
        canonical = raw.get("canonical")
        if not isinstance(canonical, str) or not canonical.strip():
            problems.append(f"{label}: missing 'canonical'")
            continue
        key = canonical.strip().lower()
        label = f"'{key}'"
        if key in seen:
            problems.append(f"{label}: duplicate of skills[{seen[key]}]")
        seen[key] = i
        have = raw.get("have")
        ok_have = isinstance(have, (int, float)) and not isinstance(have, bool) and have in VALID_HAVE
        if not ok_have:
            problems.append(f"{label}: have={have!r} is not one of {list(VALID_HAVE)}")
            continue
        evidence = str(raw.get("evidence", "")).strip()
        if have > 0 and evidence.lower() in _NO_EVIDENCE:
            problems.append(f"{label}: have={have} but evidence is {evidence!r}; name the exposure or set 0")
        verified = raw.get("verified")
        if not isinstance(verified, bool):
            problems.append(f"{label}: 'verified' must be true/false")
            continue
        if require_verified and not verified:
            problems.append(f"{label}: not verified")
        entries.append(
            TruthEntry(
                canonical=key,
                have=float(have),
                evidence=evidence,
                verified=verified,
                note=raw.get("note"),
            )
        )
    return entries, problems


def load_truth(path: Path, require_verified: bool = True) -> list[TruthEntry]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    entries, problems = validate_truth(data, require_verified=require_verified)
    if problems:
        raise TruthFileError(problems)
    return entries
