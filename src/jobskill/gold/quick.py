"""Fast skill entry for the labeler: type skills as you read them, one per line or comma-separated.
"AWS (S3, Lambda)" becomes AWS, S3 and Lambda (label every skill the posting NAMES). Names the dictionary
knows become canonical skills; anything else is saved as a new skill ("new:<text>") for the dictionary."""
from __future__ import annotations

import re

from jobskill.extract.normalize import Dictionary, norm_key
from jobskill.gold.labels import NEW_PREFIX, LabelStore


def split_entries(text: str) -> list[str]:
    entries: list[str] = []
    for line in re.split(r"[\n;]", text or ""):
        depth, cur = 0, ""
        for ch in line:
            depth += ch == "("
            depth = max(depth - (ch == ")"), 0)
            if ch == "," and depth == 0:
                entries.append(cur)
                cur = ""
            else:
                cur += ch
        entries.append(cur)
    out: list[str] = []
    for e in (x.strip() for x in entries):
        if not e:
            continue
        m = re.match(r"^(.*?)\((.*)\)\s*$", e)
        if m:
            if m.group(1).strip():
                out.append(m.group(1).strip())
            out += [x.strip() for x in re.split(r"[,;]", m.group(2)) if x.strip()]
        else:
            out.append(e)
    return out


def resolve_entry(entry: str, dictionary: Dictionary) -> tuple[list[str], bool]:
    """(skill keys, is_new). Compounds like "C/C++" give several keys."""
    canon = dictionary.normalize_all(entry)
    if canon:
        return canon, False
    key = norm_key(entry)
    return ([NEW_PREFIX + key], True) if key else ([], False)


def add_quick(store: LabelStore, posting_id: str, pass_no: int, text: str, requirement: str,
              dictionary: Dictionary, source: str = "quick") -> dict[str, list[str]]:
    added: list[str] = []
    new: list[str] = []
    for entry in split_entries(text):
        keys, is_new = resolve_entry(entry, dictionary)
        for k in keys:
            store.add(posting_id, pass_no, k, requirement, surface=entry, source=source)
            added.append(k)
            if is_new:
                new.append(k[len(NEW_PREFIX):])
    return {"added": added, "new": new}
