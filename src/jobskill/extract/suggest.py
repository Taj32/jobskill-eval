"""Suggest a canonical skill for an unmatched surface, with high-precision rules only:
  (a) the surface is a known skill plus generic filler words ("python programming", "sql server knowledge");
  (b) the surface is a near-typo of a known alias (difflib ratio >= 0.92).
Anything less certain stays blank: a wrong suggestion is worse than none."""
from __future__ import annotations

import difflib

from jobskill.extract.normalize import Dictionary, norm_key

GENERIC = {
    "programming", "language", "languages", "development", "developer", "developers", "experience",
    "skills", "skill", "framework", "frameworks", "library", "libraries", "tools", "tool", "platform",
    "platforms", "services", "service", "concepts", "concept", "principles", "systems", "system",
    "technologies", "technology", "proficiency", "knowledge", "basics", "fundamentals", "based", "using",
    "with", "in", "of", "and", "the", "a", "an", "for", "stack", "tooling", "software", "familiarity",
    "expertise", "ecosystem", "environment", "environments", "cloud",
}


def suggest_canonical(surface: str, dictionary: Dictionary) -> str:
    key = norm_key(surface or "")
    tokens = key.split()
    if not tokens:
        return ""
    for n in range(len(tokens), 0, -1):  # longest known sub-phrase first
        for i in range(len(tokens) - n + 1):
            phrase = " ".join(tokens[i:i + n])
            canon = dictionary.alias_map.get(phrase)
            if canon and len(phrase) >= 2 and set(tokens[:i] + tokens[i + n:]) <= GENERIC:
                return canon
    close = difflib.get_close_matches(key, list(dictionary.alias_map), n=1, cutoff=0.92)
    return dictionary.alias_map[close[0]] if close else ""
