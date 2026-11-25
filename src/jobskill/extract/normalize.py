"""Skill dictionary: canonical names, aliases, hierarchy; surface -> canonical normalization."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from jobskill.config import load_yaml

CATEGORIES = {"language", "framework", "library", "cloud", "data_infra", "ml_method",
              "domain_standard", "tool", "soft"}


class DictionaryError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("skill dictionary has problems:\n  - " + "\n  - ".join(problems))


def norm_key(text: str) -> str:
    """Lowercase, NFKC, keep letters/digits and + # . / & -, collapse spaces."""
    t = unicodedata.normalize("NFKC", text).lower().replace("\u2013", "-").replace("\u2014", "-")
    t = re.sub(r"(?<=\w)-(?=\w)", " ", t)  # "event-driven" == "event driven" (same rule as the evidence guard)
    t = re.sub(r"[^\w+#./&\- ]", " ", t)
    return re.sub(r"\s+", " ", t).strip(" .-")


_VERSION_SUFFIX = re.compile(r"(?:\s+v?\d+(?:\.\d+)*\+?|(?<=[a-z])\d+(?:\.\d+)*)$")


@dataclass
class Entry:
    canonical: str
    category: str
    aliases: list[str] = field(default_factory=list)
    parent: str | None = None
    case_sensitive: bool = False


class Dictionary:
    def __init__(self, entries: list[Entry]) -> None:
        problems: list[str] = []
        self.entries: dict[str, Entry] = {}
        self.alias_map: dict[str, str] = {}
        for e in entries:
            if e.canonical in self.entries:
                problems.append(f"duplicate canonical {e.canonical!r}")
            if e.category not in CATEGORIES:
                problems.append(f"{e.canonical!r}: bad category {e.category!r}")
            self.entries[e.canonical] = e
        for e in entries:
            if e.parent is not None and e.parent not in self.entries:
                problems.append(f"{e.canonical!r}: unknown parent {e.parent!r}")
            if e.parent == e.canonical:
                problems.append(f"{e.canonical!r}: is its own parent")
            for alias in [e.canonical, *e.aliases]:
                key = norm_key(alias)
                if not key:
                    problems.append(f"{e.canonical!r}: empty alias {alias!r}")
                    continue
                owner = self.alias_map.setdefault(key, e.canonical)
                if owner != e.canonical:
                    problems.append(f"alias {alias!r} claimed by both {owner!r} and {e.canonical!r}")
        for e in entries:  # cycle check
            seen, cur = {e.canonical}, e.parent
            while cur:
                if cur in seen:
                    problems.append(f"{e.canonical!r}: parent cycle via {cur!r}")
                    break
                seen.add(cur)
                cur = self.entries[cur].parent if cur in self.entries else None
        if problems:
            raise DictionaryError(problems)
        self.digest = hashlib.sha1(
            "|".join(f"{e.canonical}:{','.join(e.aliases)}:{e.parent}:{e.case_sensitive}"
                     for e in entries).encode()).hexdigest()[:8]

    @classmethod
    def load(cls, path: Path) -> Dictionary:
        raw = load_yaml(path)
        entries = [
            Entry(canonical=r["c"], category=r["cat"], aliases=list(r.get("a") or []),
                  parent=r.get("p"), case_sensitive=bool(r.get("cs")))
            for r in raw["skills"]
        ]
        return cls(entries)

    def normalize(self, surface: str) -> str | None:
        """Map a free-text skill mention to a canonical name, or None if unknown."""
        key = norm_key(surface or "")
        if not key:
            return None
        candidates = [key]
        stripped = _VERSION_SUFFIX.sub("", key).strip()
        if stripped and stripped != key:
            candidates.append(stripped)
        for k in list(candidates):
            if k.endswith("s") and len(k) > 3:
                candidates.append(k[:-1])
        for k in candidates:
            if k in self.alias_map:
                return self.alias_map[k]
        return None

    _SPLIT = re.compile(r"\s*(?:/|,|;|\band\b|&|\bor\b)\s*", re.I)

    def normalize_all(self, surface: str) -> list[str]:
        """Like normalize(), but a compound surface ("C/C++", "javascript/typescript") maps to several
        skills. Conservative: only when EVERY part resolves (so "R&D" does not become the language R)."""
        one = self.normalize(surface)
        if one:
            return [one]
        parts = [p for p in self._SPLIT.split(surface or "") if p.strip()]
        if len(parts) < 2:
            return []
        found = [self.normalize(p) for p in parts]
        if not all(found):
            return []
        return list(dict.fromkeys(found))

    def category(self, canonical: str) -> str:
        return self.entries[canonical].category

    def ancestors(self, canonical: str) -> list[str]:
        out, cur = [], self.entries[canonical].parent
        while cur:
            out.append(cur)
            cur = self.entries[cur].parent
        return out
