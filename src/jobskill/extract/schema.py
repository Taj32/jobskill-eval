"""LLM extraction schema (spec s6): strict-mode JSON Schema + a plain-Python validator.

Strict structured outputs on Groq need every property listed in `required` and
additionalProperties: false, so optional values are nullable types instead.
"""
from __future__ import annotations

from pydantic import BaseModel

SENIORITY = ["new_grad", "entry", "mid", "senior", "unknown"]
DEGREE = ["none", "bachelors", "masters", "phd", "unspecified"]
CATEGORIES = ["language", "framework", "library", "cloud", "data_infra", "ml_method",
              "domain_standard", "tool", "soft"]
REQUIREMENT = ["required", "preferred", "unspecified"]

_SKILL_PROPS = {
    "surface": {"type": "string"},
    "canonical_guess": {"type": "string"},
    "category": {"type": "string", "enum": CATEGORIES},
    "requirement": {"type": "string", "enum": REQUIREMENT},
    "evidence_quote": {"type": "string"},
}
EXTRACTION_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title_normalized", "seniority", "min_yoe", "max_yoe", "degree_req",
                 "sponsorship_note", "skills"],
    "properties": {
        "title_normalized": {"type": "string"},
        "seniority": {"type": "string", "enum": SENIORITY},
        "min_yoe": {"type": ["integer", "null"]},
        "max_yoe": {"type": ["integer", "null"]},
        "degree_req": {"type": "string", "enum": DEGREE},
        "sponsorship_note": {"type": ["string", "null"]},
        "skills": {
            "type": "array",
            "items": {"type": "object", "additionalProperties": False,
                      "required": list(_SKILL_PROPS), "properties": _SKILL_PROPS},
        },
    },
}


class SkillItem(BaseModel):
    surface: str
    canonical_guess: str
    category: str
    requirement: str
    evidence_quote: str


class ExtractionResult(BaseModel):
    title_normalized: str
    seniority: str
    min_yoe: int | None = None
    max_yoe: int | None = None
    degree_req: str
    sponsorship_note: str | None = None
    skills: list[SkillItem] = []


def _int_or_none(value: object) -> tuple[int | None, bool]:
    if value is None:
        return None, True
    if isinstance(value, bool) or not isinstance(value, int):
        return None, False
    return value, True


def validate_payload(data: object) -> tuple[ExtractionResult | None, list[str]]:
    """Validate a parsed LLM response. Returns (result, problems); result is None on any problem."""
    problems: list[str] = []
    if not isinstance(data, dict):
        return None, ["response is not a JSON object"]
    for key in EXTRACTION_SCHEMA["required"]:
        if key not in data:
            problems.append(f"missing '{key}'")
    if problems:
        return None, problems
    if not isinstance(data["title_normalized"], str):
        problems.append("title_normalized must be a string")
    if data["seniority"] not in SENIORITY:
        problems.append(f"seniority {data['seniority']!r} not in {SENIORITY}")
    if data["degree_req"] not in DEGREE:
        problems.append(f"degree_req {data['degree_req']!r} not in {DEGREE}")
    min_yoe, ok1 = _int_or_none(data["min_yoe"])
    max_yoe, ok2 = _int_or_none(data["max_yoe"])
    if not (ok1 and ok2):
        problems.append("min_yoe/max_yoe must be integers or null")
    if data["sponsorship_note"] is not None and not isinstance(data["sponsorship_note"], str):
        problems.append("sponsorship_note must be a string or null")
    skills = data["skills"]
    items: list[SkillItem] = []
    if not isinstance(skills, list):
        problems.append("skills must be a list")
    else:
        for i, raw in enumerate(skills):
            if not isinstance(raw, dict):
                problems.append(f"skills[{i}] is not an object")
                continue
            miss = [k for k in _SKILL_PROPS if k not in raw]
            if miss:
                problems.append(f"skills[{i}] missing {miss}")
                continue
            if any(not isinstance(raw[k], str) for k in _SKILL_PROPS):
                problems.append(f"skills[{i}] fields must be strings")
                continue
            if raw["category"] not in CATEGORIES:
                problems.append(f"skills[{i}] category {raw['category']!r} invalid")
                continue
            if raw["requirement"] not in REQUIREMENT:
                problems.append(f"skills[{i}] requirement {raw['requirement']!r} invalid")
                continue
            items.append(SkillItem(**{k: raw[k] for k in _SKILL_PROPS}))
    if problems:
        return None, problems
    return ExtractionResult(
        title_normalized=data["title_normalized"], seniority=data["seniority"], min_yoe=min_yoe,
        max_yoe=max_yoe, degree_req=data["degree_req"], sponsorship_note=data["sponsorship_note"],
        skills=items,
    ), []
