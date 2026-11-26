"""Suggest a canonical skill for an unmatched surface, with high-precision rules only:
  (a) the surface is a known skill plus generic filler words ("python programming", "sql server knowledge");
  (b) the surface is a near-typo of a known SINGLE-WORD alias (one word, 9+ characters, difflib ratio >= 0.93).
Anything less certain stays blank: a wrong suggestion is worse than none. Phrases made only of generic filler
words ("programming language", "software tools") are never suggested and never accepted as aliases."""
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


# "cloud" is filler when it trails a product ("aws cloud") but names a field on its own ("cloud services" is a real
# synonym of cloud computing), so it does not count toward a phrase being junk.
JUNK_WORDS = GENERIC - {"cloud"}


def is_junk_phrase(text: str) -> bool:
    """True if every word is generic filler: such a phrase names no skill and must never be an alias."""
    tokens = norm_key(text or "").split()
    return bool(tokens) and set(tokens) <= JUNK_WORDS


def suggest_canonical(surface: str, dictionary: Dictionary) -> str:
    key = norm_key(surface or "")
    tokens = key.split()
    if not tokens or is_junk_phrase(surface):
        return ""
    for n in range(len(tokens), 0, -1):  # longest known sub-phrase first
        for i in range(len(tokens) - n + 1):
            phrase = " ".join(tokens[i:i + n])
            canon = dictionary.alias_map.get(phrase)
            if canon and len(phrase) >= 2 and set(tokens[:i] + tokens[i + n:]) <= GENERIC:
                return canon
    # Typo rule, deliberately narrow: ONE word of 9+ characters, compared only with single-word aliases. A
    # multi-word surface that is a sub-phrase of a longer alias is not a typo ("programming language" is 0.93 similar
    # to "go programming language" and was once suggested as an alias of go); a one-letter slip in a short word is
    # usually a different word ("caching" is not "coaching").
    if len(tokens) == 1 and len(key) >= 9:
        singles = [k for k in dictionary.alias_map if " " not in k and len(k) >= 8]
        close = difflib.get_close_matches(key, singles, n=1, cutoff=0.93)
        if close:
            return dictionary.alias_map[close[0]]
    return ""
