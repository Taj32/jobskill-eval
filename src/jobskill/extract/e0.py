"""E0: keyword/alias baseline with a section-header heuristic for requiredness."""
from __future__ import annotations

import re
from dataclasses import dataclass

from jobskill.extract.normalize import Dictionary

REQUIRED_HEADER = re.compile(
    r"^(?:basic |minimum |required |key )?(?:requirements?|qualifications?|what you(?:'|\u2019)?ll need|"
    r"what you will need|must[- ]haves?|you have|you bring|what you bring|about you|who you are|"
    r"what we(?:'|\u2019)?re looking for|skills|experience)\b", re.I)
PREFERRED_HEADER = re.compile(
    r"^(?:preferred|nice[- ]to[- ]haves?|bonus|pluses|a plus|ideal(?:ly)?|desired|good to have|"
    r"additional (?:qualifications|skills)|extra credit)\b", re.I)
OTHER_HEADER = re.compile(
    r"^(?:responsibilit|what you(?:'|\u2019)?ll do|what you will do|about (?:the|this) (?:role|team|job)|"
    r"about us|who we are|benefits|perks|compensation|salary|why |the role|overview|our |equal opportunity)", re.I)
PREFERRED_CUE = re.compile(r"\b(?:preferred|nice to have|a plus|bonus|ideally|desirable|familiarity with)\b", re.I)
REQUIRED_CUE = re.compile(r"\b(?:must|required|minimum|you have|proficien(?:t|cy)|strong)\b", re.I)
_RANK = {"required": 2, "preferred": 1, "unspecified": 0}


@dataclass
class Mention:
    surface: str
    canonical: str | None
    category: str | None
    requirement: str
    evidence_quote: str
    evidence_ok: bool = True
    canonical_guess: str | None = None
    reject_reason: str | None = None


def _pattern(alias: str, case_sensitive: bool) -> re.Pattern:
    body = re.escape(alias.strip())
    # whole-token match that still works for c++, c#, node.js, ci/cd: no letter/digit/+/# neighbours
    return re.compile(rf"(?<![A-Za-z0-9_+#]){body}(?![A-Za-z0-9_+#]|\.[A-Za-z0-9])",
                      0 if case_sensitive else re.I)


class E0Extractor:
    def __init__(self, dictionary: Dictionary) -> None:
        self.dictionary = dictionary
        self._patterns: list[tuple[re.Pattern, str, str]] = []
        for e in dictionary.entries.values():
            names = list(e.aliases) if e.case_sensitive else [e.canonical, *e.aliases]
            for alias in names:
                if len(alias.strip()) < 2:  # bare "c" / "r" are only matched via phrases
                    continue
                self._patterns.append((_pattern(alias, e.case_sensitive), e.canonical, alias))
        self._patterns.sort(key=lambda p: -len(p[2]))  # longer aliases claim their span first

    @staticmethod
    def _sections(lines: list[str]) -> list[str]:
        section, out = "unspecified", []
        for ln in lines:
            s = ln.strip().lstrip("-*\u2022# ").strip().rstrip(":")
            if 0 < len(s) < 70 and not ln.lstrip().startswith("- "):
                if PREFERRED_HEADER.match(s):
                    section = "preferred"
                elif REQUIRED_HEADER.match(s):
                    section = "required"
                elif OTHER_HEADER.match(s):
                    section = "unspecified"
            out.append(section)
        return out

    def extract(self, text: str) -> list[Mention]:
        lines = text.split("\n")
        sections = self._sections(lines)
        best: dict[str, Mention] = {}
        for ln, section in zip(lines, sections, strict=True):
            if not ln.strip():
                continue
            taken: list[tuple[int, int]] = []
            for pat, canonical, alias in self._patterns:
                for m in pat.finditer(ln):
                    if any(s <= m.start() < e or s < m.end() <= e for s, e in taken):
                        continue
                    taken.append(m.span())
                    req = section
                    if PREFERRED_CUE.search(ln):
                        req = "preferred"
                    elif REQUIRED_CUE.search(ln) and section == "unspecified":
                        req = "required"
                    mention = Mention(
                        surface=m.group(0), canonical=canonical,
                        category=self.dictionary.category(canonical), requirement=req,
                        evidence_quote=ln.strip()[:200], canonical_guess=canonical)
                    cur = best.get(canonical)
                    if cur is None or _RANK[req] > _RANK[cur.requirement]:
                        best[canonical] = mention
        return list(best.values())
