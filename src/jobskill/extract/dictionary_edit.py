"""Apply a reviewed unmatched_surfaces.csv to config/skills.yaml (fill `add_to_dictionary_as`)."""
from __future__ import annotations

import csv
from pathlib import Path

import yaml

from jobskill.extract.normalize import CATEGORIES, Dictionary, Entry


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
    aliases_added, created, skipped, from_suggestions = [], [], 0, 0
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
            "from_suggestions": from_suggestions,
            "total_skills": len(raw["skills"])}
