"""Resolve companies to ATS boards: from seed apply URLs first, optionally by probing slugs."""
from __future__ import annotations

from collections import defaultdict

from jobskill.fetch import ashby, greenhouse, lever
from jobskill.fetch.ats import detect_ats
from jobskill.fetch.base import json_validator
from jobskill.models import Company, Resolution, SeedEntry
from jobskill.net_types import FetchError
from jobskill.util import normalize_name


def resolve_from_seeds(companies: list[Company], seeds: list[SeedEntry]) -> list[Resolution]:
    """Match seed rows to our companies by normalized name and read the ATS from apply URLs."""
    by_name = {normalize_name(c.name): c for c in companies}
    found: dict[str, dict[tuple[str, str, str | None], str]] = defaultdict(dict)
    for s in seeds:
        c = by_name.get(normalize_name(s.company))
        if not c or not s.apply_url:
            continue
        ref = detect_ats(s.apply_url)
        if ref and ref.ats in {"greenhouse", "lever", "ashby"} and ref.token:
            found[c.company_id].setdefault((ref.ats, ref.token, ref.region), s.apply_url)
    out: list[Resolution] = []
    for company_id, options in found.items():
        status = "accepted" if len(options) == 1 else "review"  # conflicting boards -> look
        for (ats, token, region), evidence in options.items():
            if ats == "greenhouse" and region == "eu":
                out.append(Resolution(company_id=company_id, ats="manual", source="seed",
                                      status="accepted", evidence=f"EU Greenhouse unsupported: {evidence}"))
                continue
            out.append(Resolution(company_id=company_id, ats=ats, token=token, region=region,
                                  source="seed", status=status, evidence=evidence))
    return out


def guess_slugs(name: str) -> list[str]:
    """At most two slug guesses: concatenated and hyphenated ('Komodo Health' -> komodohealth)."""
    words = normalize_name(name).split()
    if not words:
        return []
    slugs = ["".join(words)]
    if len(words) > 1:
        slugs.append("-".join(words))
    return slugs


def _names_match(a: str, b: str) -> bool:
    x, y = normalize_name(a).replace(" ", ""), normalize_name(b).replace(" ", "")
    return bool(x and y) and (x == y or (min(len(x), len(y)) >= 4 and (x in y or y in x)))


def probe_company(
    client, company: Company, on_error=None, skip_ats: frozenset[str] | set[str] = frozenset()
) -> list[Resolution]:
    """Probe candidate slugs on each ATS with a cheap call. Hits are 'review' unless the
    Greenhouse board's own name matches the company (the only ATS that returns a name)."""
    hits: list[Resolution] = []
    for slug in guess_slugs(company.name):
        try:
            gh = (client.get(greenhouse.board_url(slug), validate=json_validator(dict))
                  if "greenhouse" not in skip_ats else None)
            if gh is not None and gh.status == 200:
                board_name = str(gh.json().get("name", ""))
                ok = _names_match(board_name, company.name)
                hits.append(Resolution(
                    company_id=company.company_id, ats="greenhouse", token=slug, source="probe",
                    status="accepted" if ok else "review",
                    evidence=f"{greenhouse.board_url(slug)} name={board_name!r}"))
            lv = (client.get(lever.postings_url(slug), params={"mode": "json", "limit": 1},
                             validate=json_validator(list))
                  if "lever" not in skip_ats else None)
            if lv is not None and lv.status == 200:
                hits.append(Resolution(
                    company_id=company.company_id, ats="lever", token=slug, source="probe",
                    status="review", evidence=f"https://jobs.lever.co/{slug}"))
            ab = (client.get(ashby.board_url(slug), validate=json_validator(dict, "jobs"))
                  if "ashby" not in skip_ats else None)
            if ab is not None and ab.status == 200:
                hits.append(Resolution(
                    company_id=company.company_id, ats="ashby", token=slug, source="probe",
                    status="review", evidence=f"https://jobs.ashbyhq.com/{slug}"))
        except FetchError as exc:
            if on_error:
                on_error(company, slug, exc)
    return hits
