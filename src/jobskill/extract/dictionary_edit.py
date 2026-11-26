"""Apply a reviewed unmatched_surfaces.csv to config/skills.yaml (fill `add_to_dictionary_as`)."""
from __future__ import annotations

import csv
from pathlib import Path

import yaml

from jobskill.extract.normalize import CATEGORIES, Dictionary, Entry
from jobskill.extract.suggest import is_junk_phrase


def _entries(raw: dict) -> list[Entry]:
    return [Entry(r["c"], r["cat"], list(r.get("a") or []), r.get("p"), bool(r.get("cs"))) for r in raw["skills"]]


def apply_alias_csv(csv_path: Path, yaml_path: Path, dry_run: bool = False,
                    accept_suggestions: bool = False) -> dict:
    """Rows with `add_to_dictionary_as` set: add the surface as an alias of that skill, or create the
    skill (category from the CSV, default tool) if it does not exist. Validates the whole result with
    Dictionary(...) first: on any conflict nothing is written and DictionaryError is raised."""
    text = yaml_path.read_text(encoding="utf-8")
    header = "".join(ln for ln in text.splitlines(True) if ln.startswith("#"))
    raw = yaml.safe_load(text)
    by = {r["c"]: r for r in raw["skills"]}
    aliases_added, created, skipped, from_suggestions, rejected_junk = [], [], 0, 0, []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            target = (row.get("add_to_dictionary_as") or "").strip().lower()
            if not target and accept_suggestions:
                target = (row.get("suggested") or "").strip().lower()
                from_suggestions += bool(target)
            surface = (row.get("surface") or "").strip().lower()
            if not target or not surface:
                skipped += 1
                continue
            if is_junk_phrase(surface) or (target not in by and is_junk_phrase(target)):
                rejected_junk.append((surface, target))   # generic filler names no skill; never add it
                continue
            if target in by:
                entry = by[target]
                if surface != target and surface not in [a.lower() for a in entry.get("a", [])]:
                    entry.setdefault("a", []).append(surface)
                    aliases_added.append((surface, target))
            else:
                cat = (row.get("category") or "").strip()
                entry = {"c": target, "cat": cat if cat in CATEGORIES else "tool"}
                if surface != target:
                    entry["a"] = [surface]
                raw["skills"].append(entry)
                by[target] = entry
                created.append(target)
    Dictionary(_entries(raw))  # raises DictionaryError listing every conflict; nothing written yet
    if not dry_run:
        yaml_path.write_text(
            header + yaml.safe_dump(raw, sort_keys=False, allow_unicode=True, default_flow_style=None, width=140),
            encoding="utf-8")
    return {"aliases_added": aliases_added, "created": created, "skipped_blank": skipped,
            "from_suggestions": from_suggestions, "rejected_junk": rejected_junk,
            "total_skills": len(raw["skills"])}


def remove_alias(yaml_path: Path, alias: str, dry_run: bool = False) -> tuple[str, str]:
    """Remove one alias from whichever skill owns it (undo a wrong mapping). The canonical name itself cannot be
    removed. Returns (canonical, alias removed). Raises KeyError if no skill has that alias."""
    from jobskill.extract.normalize import norm_key

    text = yaml_path.read_text(encoding="utf-8")
    header = "".join(ln for ln in text.splitlines(True) if ln.startswith("#"))
    raw = yaml.safe_load(text)
    key = norm_key(alias)
    for entry in raw["skills"]:
        if norm_key(entry["c"]) == key:
            raise KeyError(f"{alias!r} is the canonical name of {entry['c']!r}, not an alias")
    for entry in raw["skills"]:
        hit = [a for a in entry.get("a", []) if norm_key(a) == key]
        if hit:
            entry["a"] = [a for a in entry["a"] if norm_key(a) != key]
            if not entry["a"]:
                del entry["a"]
            Dictionary(_entries(raw))  # still valid?
            if not dry_run:
                yaml_path.write_text(
                    header + yaml.safe_dump(raw, sort_keys=False, allow_unicode=True, default_flow_style=None, width=140),
                    encoding="utf-8")
            return entry["c"], hit[0]
    raise KeyError(f"no skill has the alias {alias!r}")


def junk_aliases(dictionary: Dictionary) -> list[tuple[str, str]]:
    """(alias, canonical) for aliases made only of generic filler words, e.g. ("programming language", "go")."""
    return sorted((a, e.canonical) for e in dictionary.entries.values() for a in e.aliases if is_junk_phrase(a))


def _is_subphrase(short: list[str], long: list[str]) -> bool:
    n = len(short)
    return 0 < n < len(long) and any(long[i:i + n] == short for i in range(len(long) - n + 1))


def diff_dictionaries(old_yaml: Path, new_yaml: Path) -> dict:
    """What `new_yaml` has that `old_yaml` lacks (and the reverse), with a suspicion note per added alias."""
    from jobskill.extract.normalize import norm_key

    def load(path: Path) -> dict[str, list[str]]:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return {e["c"]: [a for a in e.get("a", [])] for e in raw["skills"]}

    old, new = load(old_yaml), load(new_yaml)
    added, removed, suspicious = [], [], {}
    for canon, aliases in new.items():
        if canon not in old:
            continue
        before = {norm_key(a) for a in old[canon]}
        siblings = [norm_key(canon)] + [norm_key(a) for a in aliases]
        for a in aliases:
            if norm_key(a) in before:
                continue
            added.append((canon, a))
            note = None
            if is_junk_phrase(a):
                note = "only generic words"
            elif any(_is_subphrase(norm_key(a).split(), sib.split()) for sib in siblings):
                note = "a sub-phrase of another alias of the same skill"
            if note:
                suspicious[(canon, a)] = note
        removed += [(canon, a) for a in old[canon] if norm_key(a) not in {norm_key(x) for x in aliases}]
    return {"skills_added": sorted(set(new) - set(old)), "skills_removed": sorted(set(old) - set(new)),
            "aliases_added": sorted(added), "aliases_removed": sorted(removed), "suspicious": suspicious}
