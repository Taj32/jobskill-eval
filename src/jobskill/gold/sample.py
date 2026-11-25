"""Seeded, stratified gold-set sampler (spec s10): 60 postings, 20 per track, stratified by employer type,
dev/test split, and a re-label subset for inter-pass agreement. Pure functions: no I/O, no extractor output."""
from __future__ import annotations

import csv
import random
from collections import Counter, defaultdict
from pathlib import Path

SAMPLE_FIELDS = ["posting_id", "track", "split", "relabel", "employer_type", "company_id", "title", "url", "n_chars"]


def _largest_remainder(counts: dict[str, int], n: int) -> dict[str, int]:
    total = sum(counts.values())
    if total <= n:
        return dict(counts)
    raw = {k: n * v / total for k, v in counts.items()}
    alloc = {k: int(x) for k, x in raw.items()}
    for k in sorted(raw, key=lambda k: (-(raw[k] - alloc[k]), k))[: n - sum(alloc.values())]:
        alloc[k] += 1
    return {k: min(v, counts[k]) for k, v in alloc.items()}


def _round_robin(rows: list[dict], need: int, cap: int, used: Counter, rnd: random.Random) -> list[dict]:
    """Take up to `need` rows, cycling over companies (shuffled) so no company exceeds `cap` overall."""
    queues: dict[str, list[dict]] = defaultdict(list)
    for r in sorted(rows, key=lambda r: r["posting_id"]):
        queues[r["company_id"]].append(r)
    order = sorted(queues)
    rnd.shuffle(order)
    for q in queues.values():
        rnd.shuffle(q)
    picked: list[dict] = []
    progressed = True
    while need > 0 and progressed:
        progressed = False
        for c in order:
            if need <= 0:
                break
            if queues[c] and used[c] < cap:
                picked.append(queues[c].pop())
                used[c] += 1
                need -= 1
                progressed = True
    return picked


def pick_stratified(pool: list[dict], n: int, max_per_company: int, rnd: random.Random) -> list[dict]:
    """n postings, quota per employer type (largest remainder), company cap, relaxed only if it must be."""
    pool = sorted(pool, key=lambda r: r["posting_id"])
    by_type: dict[str, list[dict]] = defaultdict(list)
    for r in pool:
        by_type[r["employer_type"]].append(r)
    quotas = _largest_remainder({t: len(v) for t, v in by_type.items()}, n)
    used: Counter = Counter()
    picked: list[dict] = []
    for t in sorted(by_type):
        picked += _round_robin(by_type[t], quotas.get(t, 0), max_per_company, used, rnd)
    for cap in (max_per_company, 10**6):  # fill any shortfall: other types first, then ignore the cap
        if len(picked) >= n:
            break
        taken = {r["posting_id"] for r in picked}
        picked += _round_robin([r for r in pool if r["posting_id"] not in taken], n - len(picked), cap, used, rnd)
    return picked[:n]


def sample_gold(candidates: list[dict], cfg: dict) -> tuple[list[dict], list[str]]:
    """candidates: one dict per (posting, track): posting_id, track, company_id, employer_type, title, url, text.

    Returns (sample rows, notes). A posting that matches several tracks is used once, in the scarcest track
    first. Postings shorter than min_chars are ignored.
    """
    rnd = random.Random(cfg["seed"])
    notes: list[str] = []
    pools: dict[str, list[dict]] = defaultdict(list)
    for c in candidates:
        if len(c["text"]) >= cfg["min_chars"]:
            pools[c["track"]].append(c)
    chosen: dict[str, dict] = {}
    for track in sorted(pools, key=lambda t: (len(pools[t]), t)):  # scarcest track picks first
        pool = [c for c in pools[track] if c["posting_id"] not in chosen]
        picks = pick_stratified(pool, cfg["per_track"], cfg["max_per_company"], rnd)
        if len(picks) < cfg["per_track"]:
            notes.append(f"Track {track}: only {len(picks)} eligible postings (wanted {cfg['per_track']})")
        for p in picks:
            chosen[p["posting_id"]] = {**p, "track": track}
    by_track: dict[str, list[dict]] = defaultdict(list)
    for p in chosen.values():
        by_track[p["track"]].append(p)
    out: list[dict] = []
    for track in sorted(by_track):
        rows = sorted(by_track[track], key=lambda r: r["posting_id"])
        rnd.shuffle(rows)
        n_dev = min(cfg["dev_per_track"].get(track, 0), len(rows))
        dev, test = rows[:n_dev], rows[n_dev:]
        relabel = {r["posting_id"] for r in test[: cfg["relabel_per_track"]]}  # test is already shuffled
        for split, group in (("dev", dev), ("test", test)):
            for r in group:
                out.append({
                    "posting_id": r["posting_id"], "track": track, "split": split,
                    "relabel": split == "test" and r["posting_id"] in relabel,
                    "employer_type": r["employer_type"], "company_id": r["company_id"],
                    "title": r["title"], "url": r.get("url") or "", "n_chars": len(r["text"])})
    out.sort(key=lambda r: (r["track"], r["split"], r["posting_id"]))
    return out, notes


def write_sample_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SAMPLE_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({**r, "relabel": "yes" if r["relabel"] else "no"})


def read_sample_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return [{**r, "relabel": r["relabel"] == "yes", "n_chars": int(r["n_chars"])} for r in csv.DictReader(f)]
