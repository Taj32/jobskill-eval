"""Command line entry point: python -m jobskill.cli <command>."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jobskill.companies import (
    load_companies,
    load_resolutions,
    save_resolutions,
    track_summary,
)
from jobskill.config import ConfigError, Settings, get_settings, load_yaml
from jobskill.models import ATS_NAMES, Company, SeedEntry


def _client(settings: Settings):
    from jobskill.http import PoliteClient

    cfg = load_yaml(settings.config_dir / "http.yaml") or {}
    return PoliteClient(
        user_agent=settings.user_agent,
        cache_dir=settings.cache_dir,
        min_interval=cfg.get("min_interval_s", 1.0),
        max_retries=cfg.get("max_retries", 4),
        backoff_base=cfg.get("backoff_base_s", 2.0),
        timeout=cfg.get("timeout_s", 30),
        max_bytes=cfg.get("max_bytes", 15_000_000),
        respect_robots=cfg.get("respect_robots", True),
    )


def _companies(settings: Settings, include_review: bool = False) -> list[Company]:
    return load_companies(
        settings.config_dir / "companies.yaml", settings.tokens_path, include_review=include_review
    )


def _load_seed_entries(settings: Settings) -> list[SeedEntry]:
    path = settings.seeds_dir / "seed_entries.json"
    if not path.exists():
        raise ConfigError(f"{path} not found. Run seeds-fetch and seeds-parse first.")
    return [SeedEntry(**e) for e in json.loads(path.read_text(encoding="utf-8"))]


# ---- commands --------------------------------------------------------------------------
def cmd_init_db(args, settings: Settings) -> int:
    from jobskill.store import db

    conn = db.connect(settings.db_path)
    n = db.upsert_companies(conn, _companies(settings))
    print(f"db ready at {settings.db_path}; {n} companies loaded")
    return 0


def cmd_truth_validate(args, settings: Settings) -> int:
    from jobskill.truth import TruthFileError, load_truth

    path = Path(args.path) if args.path else settings.truth_path
    try:
        entries = load_truth(path, require_verified=not args.allow_unverified)
    except TruthFileError as exc:
        print(exc)
        return 1
    print(f"OK: {len(entries)} skills valid ({sum(1 for e in entries if e.have == 0)} at 0)")
    if args.load:
        from jobskill.store import db

        conn = db.connect(settings.db_path)
        print(f"loaded {db.load_truth_table(conn, entries)} rows into truth")
    return 0


def cmd_seeds_fetch(args, settings: Settings) -> int:
    cfg = load_yaml(settings.config_dir / "seeds.yaml")
    settings.seeds_dir.mkdir(parents=True, exist_ok=True)
    rc = 0
    with _client(settings) as client:
        for src in cfg["sources"]:
            try:
                res = client.get(src["url"])
            except Exception as exc:  # report and continue with the other sources
                print(f"FAIL {src['name']}: {exc}")
                rc = 1
                continue
            if res.status != 200:
                print(f"FAIL {src['name']}: HTTP {res.status} (check the URL in seeds.yaml)")
                rc = 1
                continue
            suffix = ".json" if src["kind"] == "simplify_json" else ".md"
            out = settings.seeds_dir / f"{src['name']}{suffix}"
            out.write_text(res.text, encoding="utf-8")
            print(f"saved {out} ({len(res.text):,} chars)")
    return rc


def cmd_seeds_parse(args, settings: Settings) -> int:
    import time

    from jobskill.seeds.markdown_tables import parse_markdown_tables
    from jobskill.seeds.simplify import parse_listings_json

    files = [Path(f) for f in args.file] if args.file else sorted(settings.seeds_dir.glob("*.*"))
    entries: list[SeedEntry] = []
    for f in files:
        if f.name == "seed_entries.json":
            continue
        print(f"reading {f.name} ({f.stat().st_size:,} bytes)...", flush=True)
        t0 = time.perf_counter()
        text = f.read_text(encoding="utf-8")
        t_read = time.perf_counter() - t0
        got = parse_listings_json(json.loads(text), f.stem) if f.suffix == ".json" \
            else parse_markdown_tables(text, f.stem)
        print(f"  {len(got)} rows, {len({e.company for e in got})} companies "
              f"(read {t_read:.1f}s, total {time.perf_counter() - t0:.1f}s)", flush=True)
        entries.extend(got)
    settings.seeds_dir.mkdir(parents=True, exist_ok=True)
    out = settings.seeds_dir / "seed_entries.json"
    t0 = time.perf_counter()
    out.write_text(json.dumps([e.model_dump() for e in entries]), encoding="utf-8")
    print(f"wrote {out} ({len(entries)} rows, {time.perf_counter() - t0:.1f}s)", flush=True)
    return 0 if entries else 1


def cmd_resolve(args, settings: Settings) -> int:
    from jobskill.seeds.resolve import probe_company, resolve_from_seeds

    companies = _companies(settings)
    existing = load_resolutions(settings.tokens_path)
    have_accepted = {r.company_id for r in existing if r.status == "accepted" and r.token}
    keep = list(existing)  # never drop earlier results (incl. ones awaiting review)
    new = []
    try:
        new += resolve_from_seeds(companies, _load_seed_entries(settings))
    except ConfigError as exc:
        print(f"note: {exc} (skipping seed-based resolution)")
    if args.probe:
        todo = [
            c for c in companies
            if c.company_id not in have_accepted and (c.ats == "unresolved" or args.probe_all)
        ]
        print(f"probing {len(todo)} companies (<=2 slugs x 3 ATS, 1 req/s/host; cached)")
        with _client(settings) as client:
            for i, c in enumerate(todo, 1):
                print(f"[{i}/{len(todo)}] {c.name}", flush=True)
                new += probe_company(
                    client, c, on_error=lambda co, slug, exc: print(f"   probe error {slug}: {exc}")
                )
    merged = {(r.company_id, r.ats, r.token): r for r in keep}
    for r in new:
        merged.setdefault((r.company_id, r.ats, r.token), r)
    save_resolutions(settings.tokens_path, list(merged.values()))
    review = sum(1 for r in merged.values() if r.status == "review")
    print(f"saved {len(merged)} resolutions to {settings.tokens_path} ({review} need review)")
    return 0


def cmd_review_list(args, settings: Settings) -> int:
    names = {c.company_id: c.name for c in _companies(settings)}
    rows = [r for r in load_resolutions(settings.tokens_path) if r.status == "review"]
    if not rows:
        print("nothing to review")
    for r in rows:
        print(f"{names.get(r.company_id, r.company_id):40s} {r.ats:10s} {r.token}  {r.evidence}")
    print("\nOpen each link, confirm it is the right company, then set status: accepted in "
          f"{settings.tokens_path} (or delete the entry).")
    return 0


def cmd_fetch(args, settings: Settings) -> int:
    from jobskill.fetch.registry import FETCHERS
    from jobskill.net_types import FetchError
    from jobskill.store import db

    companies = [
        c for c in _companies(settings, include_review=args.include_review)
        if c.ats in ATS_NAMES and c.token
        and (not args.track or args.track in c.tracks)
        and (not args.company or c.company_id == args.company)
    ]
    if args.limit_companies:
        companies = companies[: args.limit_companies]
    conn = db.connect(settings.db_path)
    db.upsert_companies(conn, _companies(settings, include_review=args.include_review))
    total = 0
    with _client(settings) as client:
        for i, c in enumerate(companies, 1):
            try:
                postings = FETCHERS[c.ats](client, c.token, c.region)
            except (FetchError, NotImplementedError) as exc:
                db.log_fetch(conn, c, settings.snapshot_date, "error", 0, str(exc))
                print(f"[{i}/{len(companies)}] {c.name}: ERROR {exc}")
                continue
            if postings is None:
                db.log_fetch(conn, c, settings.snapshot_date, "not_found")
                print(f"[{i}/{len(companies)}] {c.name} ({c.ats}:{c.token}): board not found")
                continue
            n = db.insert_raw_postings(conn, c.company_id, settings.snapshot_date, postings)
            db.log_fetch(conn, c, settings.snapshot_date, "ok", n)
            total += n
            print(f"[{i}/{len(companies)}] {c.name} ({c.ats}:{c.token}): {n} postings")
        print(f"done: {total} postings; {client.requests_made} network requests")
    return 0


def cmd_report(args, settings: Settings) -> int:
    from jobskill.store import db

    companies = _companies(settings)
    summary = track_summary(companies)
    posted = {}
    if settings.db_path.exists():
        posted = db.postings_per_track(db.connect(settings.db_path), settings.snapshot_date)
    print(f"snapshot {settings.snapshot_date}")
    ok = True
    for t, s in summary.items():
        resolved = s["with_token"] + s["manual"]
        passed = resolved >= 40
        ok &= passed
        print(f"Track {t}: {s['total']} companies | token {s['with_token']} | manual {s['manual']} "
              f"| unresolved {s['unresolved']} | raw postings {posted.get(t, 0)} "
              f"| resolved-or-manual {resolved}/40 {'PASS' if passed else 'FAIL'}")
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="jobskill")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db").set_defaults(fn=cmd_init_db)
    t = sub.add_parser("truth-validate")
    t.add_argument("--path")
    t.add_argument("--allow-unverified", action="store_true")
    t.add_argument("--load", action="store_true", help="also load into DuckDB")
    t.set_defaults(fn=cmd_truth_validate)
    sub.add_parser("seeds-fetch").set_defaults(fn=cmd_seeds_fetch)
    sp = sub.add_parser("seeds-parse")
    sp.add_argument("--file", nargs="*")
    sp.set_defaults(fn=cmd_seeds_parse)
    r = sub.add_parser("resolve")
    r.add_argument("--probe", action="store_true", help="probe slugs for unresolved companies")
    r.add_argument("--probe-all", action="store_true", help="also probe manual-default companies")
    r.set_defaults(fn=cmd_resolve)
    sub.add_parser("review-list").set_defaults(fn=cmd_review_list)
    f = sub.add_parser("fetch")
    f.add_argument("--track", choices=["A", "B", "C"])
    f.add_argument("--company", help="company_id slug, e.g. flatiron-health")
    f.add_argument("--limit-companies", type=int)
    f.add_argument("--include-review", action="store_true")
    f.set_defaults(fn=cmd_fetch)
    sub.add_parser("report").set_defaults(fn=cmd_report)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args, get_settings())
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())