"""Discover extra Greenhouse/Lever boards from the seed lists (company names + ATS tokens only).

The seed lists are new-grad / early-career job lists, so companies on them are the ones most likely
to have entry-level postings. We rank boards by how many ACTIVE seed listings point at them.
"""
from __future__ import annotations

from collections import Counter

from jobskill.companies import DISCOVERED_PREFIX
from jobskill.fetch.ats import detect_ats
from jobskill.models import Company, SeedEntry
from jobskill.util import slugify

SUPPORTED = ("greenhouse", "lever")


def discover_boards(
    seeds: list[SeedEntry],
    known_boards: set[tuple[str, str]],
    known_ids: set[str],
    max_boards: int = 400,
) -> tuple[list[Company], dict]:
    counts: Counter = Counter()
    names: dict[tuple, Counter] = {}
    for s in seeds:
        if s.active is False or not s.apply_url:
            continue
        ref = detect_ats(s.apply_url)
        if not ref or ref.ats not in SUPPORTED or not ref.token:
            continue
        if ref.ats == "greenhouse" and ref.region == "eu":
            continue  # EU Greenhouse is unsupported
        key = (ref.ats, ref.token, ref.region)
        counts[key] += 1
        names.setdefault(key, Counter())[s.company] += 1
    known_lower = {(a, t.lower()) for a, t in known_boards}
    out: list[Company] = []
    used = set(known_ids)
    skipped_known = 0
    for (ats, token, region), n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0][1].lower())):
        if (ats, token.lower()) in known_lower:
            skipped_known += 1
            continue
        if len(out) >= max_boards:
            break
        name = names[(ats, token, region)].most_common(1)[0][0]
        cid = slugify(name)
        if cid in used:
            cid = f"{cid}-{slugify(token)}"
        used.add(cid)
        out.append(Company(
            company_id=cid, name=name, tracks=["A", "B", "C"], employer_type="other", is_target=False,
            ats=ats, token=token, region=region, notes=f"{DISCOVERED_PREFIX}: {n} active listing(s)"))
    stats = {
        "candidate_boards": len(counts),
        "by_ats": dict(Counter(ats for ats, _, _ in counts)),
        "already_known": skipped_known,
        "selected": len(out),
        "not_selected": max(len(counts) - skipped_known - len(out), 0),
    }
    return out, stats
