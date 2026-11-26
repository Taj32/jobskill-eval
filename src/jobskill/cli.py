"""Command line entry point: python -m jobskill.cli <command>."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jobskill.companies import (
    is_discovered,
    load_companies,
    load_discovered,
    load_resolutions,
    save_discovered,
    save_resolutions,
    track_summary,
)
from jobskill.config import ConfigError, Settings, get_settings, load_disabled_ats, load_yaml
from jobskill.models import ATS_NAMES, Company, Resolution, SeedEntry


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


def _companies(
    settings: Settings, include_review: bool = False, include_discovered: bool = True
) -> list[Company]:
    curated = load_companies(
        settings.config_dir / "companies.yaml",
        settings.tokens_path,
        include_review=include_review,
        disabled_ats=load_disabled_ats(settings.config_dir),
    )
    if not include_discovered:
        return curated
    return curated + load_discovered(settings.discovered_path, curated)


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

    if args.mark_unresolved_manual and not args.probe:
        print("--mark-unresolved-manual only makes sense with --probe (probe results are cached, "
              "so re-running it is instant)")
        return 2
    companies = _companies(settings)
    skip = set(load_disabled_ats(settings.config_dir))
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
                    client, c, skip_ats=skip,
                    on_error=lambda co, slug, exc: print(f"   probe error {slug}: {exc}"),
                )
    merged = {(r.company_id, r.ats, r.token): r for r in keep}
    for r in new:
        merged.setdefault((r.company_id, r.ats, r.token), r)
    save_resolutions(settings.tokens_path, list(merged.values()))
    if args.mark_unresolved_manual:
        for c in [c for c in _companies(settings) if c.ats == "unresolved"]:
            merged[(c.company_id, "manual", None)] = Resolution(
                company_id=c.company_id, ats="manual", source="probe", status="accepted",
                evidence="no Greenhouse/Lever board found for <=2 guessed slugs; treated as "
                         "manual ingest (custom ATS or a different slug)")
            print(f"marked manual: {c.name}")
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


def cmd_review_set(args, settings: Settings) -> int:
    rows = load_resolutions(settings.tokens_path)
    hit = [r for r in rows if r.company_id == args.company_id and r.ats == args.ats
           and r.status == "review"]
    if not hit:
        print(f"no review entry for {args.company_id} / {args.ats} (see review-list)")
        return 1
    if args.decision == "accepted":
        for r in hit:
            r.status = "accepted"
    else:
        rows = [r for r in rows if not any(r is h for h in hit)]
    save_resolutions(settings.tokens_path, rows)
    print(f"{args.decision}: {args.company_id} / {args.ats}")
    return 0


def cmd_fetch(args, settings: Settings) -> int:
    from jobskill.fetch.base import compact_posting
    from jobskill.fetch.registry import FETCHERS
    from jobskill.net_types import FetchError
    from jobskill.process.pipeline import load_pipeline_config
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
    cfg = load_pipeline_config(settings.config_dir)
    title_matches = lambda t: any(  # noqa: E731
        p.search(t) for tcfg in cfg.tracks.values() for p in tcfg.include)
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
            stubbed = 0
            if not args.full:  # titles no track can match never need their text: store a stub
                kept = []
                for p in postings:
                    if title_matches(p.title):
                        kept.append(p)
                    else:
                        kept.append(compact_posting(p))
                        stubbed += 1
                postings = kept
            n = db.insert_raw_postings(conn, c.company_id, settings.snapshot_date, postings)
            db.log_fetch(conn, c, settings.snapshot_date, "ok", n, f"stubbed {stubbed} non-matching titles")
            total += n
            print(f"[{i}/{len(companies)}] {c.name} ({c.ats}:{c.token}): {n} postings ({stubbed} stubbed)")
        print(f"done: {total} postings; {client.requests_made} network requests")
    return 0


def cmd_discover(args, settings: Settings) -> int:
    from jobskill.seeds.discover import discover_boards

    curated = _companies(settings, include_discovered=False)
    known_boards = {(c.ats, c.token) for c in curated if c.token}
    selected, stats = discover_boards(
        _load_seed_entries(settings), known_boards, {c.company_id for c in curated}, args.max_boards)
    save_discovered(settings.discovered_path, selected)
    print(f"seed lists point at {stats['candidate_boards']} Greenhouse/Lever boards "
          f"({stats['by_ats']}); {stats['already_known']} already in companies.yaml")
    print(f"selected the top {stats['selected']} by active listings "
          f"({stats['not_selected']} not selected); saved to {settings.discovered_path}")
    print("next: python -m jobskill.cli fetch   (about 1 request/second per host)")
    return 0 if selected else 1


def cmd_ingest_manual(args, settings: Settings) -> int:
    from jobskill.manual import ManualFileError, load_manual_dir
    from jobskill.store import db
    from jobskill.util import normalize_name, slugify

    manual_dir = settings.data_dir / "manual"
    try:
        items = load_manual_dir(manual_dir)
    except ManualFileError as exc:
        print(exc)
        return 1
    if not items:
        print(f"no manual postings found in {manual_dir} (copy _TEMPLATE.md and fill it in)")
        return 1
    conn = db.connect(settings.db_path)
    known = {normalize_name(c.name): c for c in _companies(settings)}
    added = 0
    by_company: dict[str, int] = {}
    for posting, fm in items:
        existing = known.get(normalize_name(str(fm["company"])))
        company = existing or Company(
            company_id=slugify(str(fm["company"])), name=str(fm["company"]).strip(),
            tracks=[fm["track"]] if fm.get("track") else ["A", "B", "C"],
            employer_type=fm["employer_type"], ats="manual",
            notes="added by manual ingest (not in companies.yaml)")
        db.upsert_companies(conn, [company])
        db.insert_raw_postings(conn, company.company_id, settings.snapshot_date, [posting])
        by_company[company.name] = by_company.get(company.name, 0) + 1
        added += 1
    print(f"ingested {added} manual postings from {len(by_company)} companies into snapshot "
          f"{settings.snapshot_date}")
    for name, n in sorted(by_company.items()):
        print(f"  {name}: {n}")
    return 0


def _write_funnels(rows: list[dict], settings: Settings, cfg) -> int:
    from jobskill.process.funnel import render_markdown, summarize

    reports = settings.data_dir.parent / "reports"
    reports.mkdir(exist_ok=True)
    rc = 0
    for track, tcfg in cfg.tracks.items():
        track_rows = [r for r in rows if r["track"] == track]
        s = summarize(track_rows, [p.pattern for p in tcfg.hints])
        (reports / f"funnel_{track}.md").write_text(
            render_markdown(track, tcfg.name, settings.snapshot_date, s), encoding="utf-8")
        n_main = len(s["main"])
        status = "meets target" if n_main >= 150 else f"SHORT by {150 - n_main}"
        print(f"Track {track}: raw {s['raw']} -> kept {s['final']} "
              f"(main {n_main}, stretch {s['strata'].get('stretch', 0)}, "
              f"internship {s['strata'].get('internship', 0)}) | main {status} "
              f"| reports/funnel_{track}.md")
    return rc


def cmd_process(args, settings: Settings) -> int:
    from jobskill.process.pipeline import load_pipeline_config, run_pipeline
    from jobskill.store import db

    cfg = load_pipeline_config(settings.config_dir)
    conn = db.connect(settings.db_path)
    raw = db.load_raw_for_process(conn, settings.snapshot_date)
    if not raw:
        print(f"no raw postings for snapshot {settings.snapshot_date}; run fetch / ingest-manual first")
        return 1
    print(f"processing {len(raw)} raw postings x {len(cfg.tracks)} tracks...", flush=True)
    processed = run_pipeline(raw, cfg, settings.snapshot_date)
    db.replace_postings(conn, settings.snapshot_date, processed)
    return _write_funnels(db.load_postings_for_funnel(conn, settings.snapshot_date), settings, cfg)


def cmd_funnel(args, settings: Settings) -> int:
    from jobskill.process.pipeline import load_pipeline_config
    from jobskill.store import db

    cfg = load_pipeline_config(settings.config_dir)
    conn = db.connect(settings.db_path)
    rows = db.load_postings_for_funnel(conn, settings.snapshot_date)
    if not rows:
        print("no processed postings for this snapshot; run `process` first")
        return 1
    return _write_funnels(rows, settings, cfg)


def _dictionary(settings: Settings):
    from jobskill.extract.normalize import Dictionary

    return Dictionary.load(settings.config_dir / "skills.yaml")


def cmd_build_dictionary(args, settings: Settings) -> int:
    from jobskill.extract.normalize import DictionaryError
    from jobskill.store import db

    try:
        dictionary = _dictionary(settings)
    except DictionaryError as exc:
        print(exc)
        return 1
    conn = db.connect(settings.db_path)
    ids = db.load_dictionary_tables(conn, dictionary)
    cats = {}
    for e in dictionary.entries.values():
        cats[e.category] = cats.get(e.category, 0) + 1
    print(f"dictionary OK: {len(ids)} skills, {len(dictionary.alias_map)} aliases, digest {dictionary.digest}")
    print("by category:", ", ".join(f"{k} {v}" for k, v in sorted(cats.items())))
    if len(ids) < 300:
        print("note: spec target is 300-500 skills; grow it from reports/unmatched_surfaces.csv")
    from jobskill.extract.dictionary_edit import junk_aliases

    junk = junk_aliases(dictionary)
    if junk:
        print(f"WARNING: {len(junk)} alias(es) are made only of generic words and will create false matches. Remove each:")
        for alias, canon in junk:
            print(f'  python -m jobskill.cli remove-alias "{alias}"      (currently maps to {canon})')
    truth = db.load_truth_have(conn)
    missing = sorted(t for t in truth if t not in dictionary.entries)
    if missing:
        print(f"WARNING: {len(missing)} truth-file skills are not in the dictionary, so their `have` can "
              f"never apply: {missing}")
    return 0


def cmd_extract(args, settings: Settings) -> int:
    import os

    from jobskill.extract.e2 import build_prompt
    from jobskill.extract.normalize import DictionaryError
    from jobskill.extract.run import estimate_run, run_e0, run_e2
    from jobskill.llm.client import GroqClient, LlmError, OllamaClient
    from jobskill.store import db

    try:
        dictionary = _dictionary(settings)
    except DictionaryError as exc:
        print(exc)
        return 1
    conn = db.connect(settings.db_path)
    ids = db.load_dictionary_tables(conn, dictionary)
    tracks = [t for t in (args.tracks or "").split(",") if t] or None
    postings = db.select_postings(conn, settings.snapshot_date, args.strata.split(","), tracks, args.limit)
    if not postings:
        print("no kept postings found for those strata/tracks; run `process` first")
        return 1
    store = db.DuckStore(conn, ids)
    if args.extractor == "e0":
        summary = run_e0(store, dictionary, postings)
        print(summary.metrics())
        return 0
    cfg = load_yaml(settings.config_dir / "llm.yaml")
    provider = args.provider or cfg["provider"]
    prompt, version = build_prompt(settings.config_dir.parent / "prompts" / f"{cfg['prompt_version']}.txt",
                                   bool(cfg["extract_soft_skills"]))
    if provider == "ollama":
        o = cfg["ollama"]
        client = OllamaClient(
            model=args.model or o["model"], host=o["host"], num_ctx=o["num_ctx"], num_predict=o["num_predict"],
            temperature=cfg["temperature"], timeout_s=o["timeout_s"], keep_alive=o["keep_alive"],
            format_mode=o["format_mode"], think=o.get("think"), seed=o.get("seed"))
        model_key, budget, price = client.model, None, {"input": 0.0, "output": 0.0}
    else:
        g = cfg["groq"]
        model_key = args.model or g["model"]
        tpm, budget = g["tpm_limit"], g["daily_token_budget"]
        if args.paid:  # Developer tier: much higher pacing limit, no daily cap of our own
            tpm, budget = 200000, None
        price = g["price_per_mtok"] | {"cached_input_discount": g["cached_input_discount"]}
        try:
            client = GroqClient(
                api_key=os.environ.get("GROQ_API_KEY"), model=model_key,
                reasoning_effort=g["reasoning_effort"], temperature=cfg["temperature"],
                max_completion_tokens=g["max_completion_tokens"], max_retries=cfg["max_retries"],
                tpm_limit=tpm, daily_token_budget=budget, used_today=store.tokens_today(model_key))
        except LlmError as exc:
            if not args.dry_run:
                print(f"config error: {exc}")
                return 2
            client = None  # a dry run needs no API key
    done = store.done_ids("e2", model_key, version)
    todo = [p for p in postings if p.posting_id not in done]
    est = estimate_run(todo, prompt, cfg["max_text_chars"], budget, price,
                       observed=store.observed_tokens(model_key, version))
    print(f"{provider} / {model_key} / prompt {version}: {est['postings']} postings to extract "
          f"({len(postings) - len(todo)} already done).")
    print(f"  tokens counted against limits: ~{est['tokens_total']:,} "
          f"(~{est['tokens_in']:,} in, ~{est['tokens_out']:,} out)  [{est['basis']}]")
    if provider == "groq":
        print(f"  paid-tier cost estimate: ${est['paid_cost_usd']:.2f}"
              + (f" | free tier at {budget:,} tokens/day: about {est['free_tier_days']} day(s)" if budget else ""))
    else:
        print("  local model: no cost and no daily limit; speed depends on your GPU. Run --limit 5 first and "
              "read 'model time' to get seconds per posting.")
    if args.dry_run:
        print("dry run: nothing was sent.")
        return 0
    summary = run_e2(store, client, dictionary, postings, prompt, version, cfg["max_text_chars"], price)
    m = summary.metrics()
    print(f"\nrun {summary.run_id}: ok {summary.n_ok}, failed {summary.n_failed}, already done "
          f"{summary.n_already_done}, skills {summary.skills_total}, evidence failures "
          f"{summary.skills_evidence_failed} ({m['evidence_fail_rate'] or 0:.1%}), unmatched to dictionary "
          f"{summary.skills_unmatched}, truncated postings {summary.n_truncated}")
    print(f"tokens {summary.tokens_in:,} in ({summary.tokens_cached:,} cached) / {summary.tokens_out:,} out | "
          f"est. paid cost ${summary.cost_usd:.3f} | model time {summary.latency_s:.0f}s "
          f"({summary.latency_s / max(summary.n_ok + summary.n_failed, 1):.1f}s per posting)")
    if summary.stopped_early:
        print(f"stopped early: {summary.stopped_early}")
        return 3
    return 0


def _pick_version(conn, args):
    from jobskill.store import db

    if args.model and args.prompt_version:
        return args.model, args.prompt_version
    return db.pick_extraction_version(conn, args.extractor)


def cmd_audit_evidence(args, settings: Settings) -> int:
    from collections import Counter

    from jobskill.extract.audit import diagnose, summarize
    from jobskill.store import db

    conn = db.connect(settings.db_path)
    version = _pick_version(conn, args)
    if not version:
        print(f"no successful {args.extractor} extractions yet")
        return 1
    model, pv = version
    everything = db.load_mentions(conn, args.extractor, model, pv, posting_id=args.posting)
    rejected = [m for m in everything if not m["evidence_ok"]]
    print(f"{args.extractor} / {model} / {pv}: {len(everything)} mentions, {len(rejected)} rejected "
          f"({len(rejected) / max(len(everything), 1):.1%})")
    print("reasons:", dict(Counter(m["reject_reason"] for m in rejected)))
    per = Counter(m["posting_id"] for m in everything)
    bad = Counter(m["posting_id"] for m in rejected)
    worst = sorted(per, key=lambda k: (-bad[k] / per[k], -per[k]))[:8]
    print("worst postings (rejected / mentions):", ", ".join(f"{k.split(':', 1)[-1]} {bad[k]}/{per[k]}" for k in worst))
    if not rejected:
        return 0
    step = max(len(rejected) / args.limit, 1)
    sample = [rejected[int(i * step)] for i in range(min(args.limit, len(rejected)))]
    texts = db.load_posting_texts(conn, settings.snapshot_date, sorted({m["posting_id"] for m in sample}))
    diags = diagnose(sample, texts)
    print(f"\nclassification of {len(diags)} sampled rejections: {summarize(diags)}")
    print("  near_miss = formatting only (guard/prompt) | paraphrase = reworded | fabricated = not in posting\n")
    for d in diags:
        sim = f"{d.similarity:.2f}" if d.similarity is not None else "  - "
        print(f"[{d.category} {sim}] {d.surface!r} ({d.reason})")
        print(f"   quote  : {d.quote[:150]}")
        if d.closest:
            print(f"   closest: {d.closest[:150]}")
    return 0


def cmd_recheck_evidence(args, settings: Settings) -> int:
    from jobskill.extract.evidence import check_evidence, normalize_for_match
    from jobskill.store import db

    conn = db.connect(settings.db_path)
    version = _pick_version(conn, args)
    if not version:
        print(f"no successful {args.extractor} extractions yet")
        return 1
    model, pv = version
    max_chars = load_yaml(settings.config_dir / "llm.yaml")["max_text_chars"]
    mentions = db.load_mentions(conn, args.extractor, model, pv)
    texts = db.load_posting_texts(conn, settings.snapshot_date, sorted({m["posting_id"] for m in mentions}))
    norm: dict[str, str] = {}
    changes, before = [], sum(1 for m in mentions if not m["evidence_ok"])
    for m in mentions:
        tn = norm.setdefault(m["posting_id"], normalize_for_match(texts.get(m["posting_id"], "")[:max_chars]))
        ok, reason = check_evidence(m["evidence_quote"] or "", m["surface"], tn)
        if ok != m["evidence_ok"] or reason != m["reject_reason"]:
            changes.append((ok, reason, m["rowid"]))
    db.update_evidence(conn, changes)
    new_ok = {rid: ok for ok, _reason, rid in changes}
    after = sum(1 for m in mentions if not new_ok.get(m["rowid"], m["evidence_ok"]))
    print(f"rechecked {len(mentions)} mentions with the current guard: {len(changes)} changed; "
          f"rejected {before} -> {after} ({after / max(len(mentions), 1):.1%})")
    return 0


def cmd_gaps(args, settings: Settings) -> int:
    import csv

    from jobskill.extract.resolve import resolve_mentions
    from jobskill.gap import PostingMeta, compute_gaps, render_gap_markdown, write_gap_csv
    from jobskill.process.pipeline import load_pipeline_config
    from jobskill.store import db

    dictionary = _dictionary(settings)
    cfg = load_yaml(settings.config_dir / "gap.yaml")
    conn = db.connect(settings.db_path)
    version = (args.model, args.prompt_version) if args.model and args.prompt_version \
        else db.pick_extraction_version(conn, args.extractor)
    if not version:
        print(f"no successful {args.extractor} extractions yet; run `extract --extractor {args.extractor}`")
        return 1
    model, prompt_version = version
    truth = db.load_truth_have(conn)
    if not truth:
        print("note: the truth table is empty, so every `have` is 0. Run `truth-validate --load` first.")
    reports = settings.data_dir.parent / "reports"
    reports.mkdir(exist_ok=True)
    # skill names are mapped HERE with the current dictionary, so editing skills.yaml needs no re-extraction
    mentions, unmatched = resolve_mentions(db.load_gap_mentions(conn, args.extractor, model, prompt_version),
                                           dictionary, args.extractor)
    tracks = load_pipeline_config(settings.config_dir).tracks
    for track, tcfg in tracks.items():
        posting_rows, n_selected = db.load_gap_inputs(
            conn, settings.snapshot_date, track, args.extractor, model, prompt_version)
        metas = [PostingMeta(pid, bool(tgt), etype or "other") for pid, tgt, etype in posting_rows]
        rows = compute_gaps(metas, mentions, truth, dictionary, cfg)
        write_gap_csv(reports / f"gaps_prelim_{track}.csv", rows)
        md = render_gap_markdown(track, tcfg.name, len(metas), n_selected, rows, int(cfg["top_n"]),
                                 f"{args.extractor} / {model} / {prompt_version}")
        (reports / f"gaps_prelim_{track}.md").write_text(md, encoding="utf-8")
        top = [r.skill for r in rows if r.gap_pct > 0][:5]
        print(f"Track {track}: {len(metas)}/{n_selected} postings used; top gaps: {', '.join(top) or 'none'}"
              f" | reports/gaps_prelim_{track}.md")
    from jobskill.extract.suggest import suggest_canonical

    with open(reports / "unmatched_surfaces.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["surface", "postings", "mentions", "llm_canonical_guess", "category", "example_quote",
                    "suggested", "add_to_dictionary_as"])
        w.writerows([[u.surface, len(u.postings), u.mentions, u.guess, u.category, u.example[:120],
                      suggest_canonical(u.surface, dictionary), ""] for u in unmatched[:400]])
    total = len(mentions) + sum(u.mentions for u in unmatched)
    print(f"reports/unmatched_surfaces.csv: {len(unmatched)} distinct surfaces unknown to the dictionary "
          f"({sum(u.mentions for u in unmatched)} of {total} mentions). Fill `add_to_dictionary_as`, "
          f"then run `apply-aliases` (or `apply-aliases --accept-suggestions` to take the high-confidence ones).")
    return 0


def cmd_apply_aliases(args, settings: Settings) -> int:
    from jobskill.extract.dictionary_edit import apply_alias_csv
    from jobskill.extract.normalize import DictionaryError

    path = Path(args.csv) if args.csv else settings.data_dir.parent / "reports" / "unmatched_surfaces.csv"
    try:
        res = apply_alias_csv(path, settings.config_dir / "skills.yaml", dry_run=args.dry_run,
                              accept_suggestions=args.accept_suggestions)
    except DictionaryError as exc:
        print(exc)
        print("nothing was written")
        return 1
    print(f"{'(dry run) ' if args.dry_run else ''}{len(res['aliases_added'])} aliases added, "
          f"{len(res['created'])} new skills ({', '.join(res['created'][:12])}{'...' if len(res['created']) > 12 else ''}), "
          f"{res['skipped_blank']} rows left blank; dictionary now {res['total_skills']} skills")
    for surface, target in res["aliases_added"][:40]:
        print(f"   {surface!r} -> {target}")
    if res["rejected_junk"]:
        print(f"refused {len(res['rejected_junk'])} junk alias(es) made only of generic words: "
              + ", ".join(repr(a) for a, _ in res["rejected_junk"][:8]))
    if res["from_suggestions"]:
        print(f"{res['from_suggestions']} rows came from the `suggested` column")
    if not args.dry_run:
        print("next: python -m jobskill.cli build-dictionary ; python -m jobskill.cli gaps")
    return 0


def _gold_paths(settings: Settings) -> dict:
    d = settings.data_dir / "gold"
    return {"dir": d, "sample": d / "sample.csv", "texts": d / "sample_texts.json", "labels": d / "labels.jsonl"}


def cmd_gold_sample(args, settings: Settings) -> int:
    import json
    from collections import Counter

    from jobskill.gold.sample import sample_gold, write_sample_csv
    from jobskill.store import db

    gp = _gold_paths(settings)
    if gp["labels"].exists() and gp["labels"].stat().st_size:
        print(f"{gp['labels']} already has labels: the sample is frozen and will NOT be redrawn.")
        return 1
    if gp["sample"].exists() and not args.force:
        print(f"{gp['sample']} already exists. The gold sample is drawn once; use --force only before labeling.")
        return 1
    cfg = load_yaml(settings.config_dir / "gold.yaml")
    cands = db.gold_candidates(db.connect(settings.db_path), settings.snapshot_date)
    rows, notes = sample_gold(cands, cfg)
    if not rows:
        print("no eligible main-stratum postings; run `process` first")
        return 1
    write_sample_csv(gp["sample"], rows)
    text_by_id = {c["posting_id"]: c for c in cands}
    gp["texts"].write_text(json.dumps({
        r["posting_id"]: {"title": r["title"], "company_id": r["company_id"], "url": r["url"], "track": r["track"],
                          "text": text_by_id[r["posting_id"]]["text"]} for r in rows}, ensure_ascii=False),
        encoding="utf-8")
    print(f"drew {len(rows)} postings (seed {cfg['seed']}) -> {gp['sample']}")
    for (track, split), n in sorted(Counter((r["track"], r["split"]) for r in rows).items()):
        print(f"  Track {track} {split}: {n}")
    print(f"  re-label set: {sum(r['relabel'] for r in rows)} test postings | companies: "
          f"{len({r['company_id'] for r in rows})} | employer types: {dict(Counter(r['employer_type'] for r in rows))}")
    for n in notes:
        print(f"  NOTE: {n}")
    print(f"texts for labeling saved to {gp['texts']} (gitignored, third-party text: back it up).")
    print("next: streamlit run src/jobskill/gold/app.py")
    return 0


def cmd_gold_status(args, settings: Settings) -> int:
    from datetime import UTC, datetime, timedelta

    from jobskill.gold.labels import LabelStore
    from jobskill.gold.sample import read_sample_csv
    from jobskill.gold.status import days_since, progress

    gp = _gold_paths(settings)
    if not gp["sample"].exists():
        print("no sample yet: run `gold-sample`")
        return 1
    cfg = load_yaml(settings.config_dir / "gold.yaml")
    sample = read_sample_csv(gp["sample"])
    store = LabelStore(gp["labels"], cfg["annotator"])
    labels, done = store.replay()
    if store.corrupt_lines:
        print(f"WARNING: {store.corrupt_lines} unreadable line(s) in {gp['labels']} were skipped")
    for pass_no in (1, 2):
        pr = progress(sample, done, pass_no)
        cells = ", ".join(f"{sp} {tr}: {d}/{t}" for (sp, tr), (d, t) in pr["cells"].items())
        print(f"pass {pass_no}: {pr['overall'][0]}/{pr['overall'][1]} done  ({cells})")
    empty = [r["posting_id"] for r in sample for p in (1, 2) if (r["posting_id"], p) in done
             and not labels.get((r["posting_id"], p))]
    if empty:
        print(f"note: {len(empty)} postings were marked done with ZERO skills: {empty[:5]}")
    from jobskill.gold.labels import revision_summary

    rev = revision_summary(store.events(), 1)
    if rev["postings_with_changes"] or rev["reopen_events"]:
        print(f"revisions after first 'done' (pass 1): {rev['postings_with_changes']} postings, +{rev['skills_added']} "
              f"added, -{rev['skills_removed']} removed, {rev['requirement_changed']} level changes, "
              f"{rev['reopen_events']} reopen events")
    ready = [(r["posting_id"], done[(r["posting_id"], 1)]) for r in sample if r["relabel"] and (r["posting_id"], 1) in done]
    if ready:
        gap = timedelta(days=cfg["min_days_between_passes"])
        first = min(datetime.fromisoformat(ts) for _, ts in ready) + gap
        last = max(datetime.fromisoformat(ts) for _, ts in ready) + gap
        print(f"pass 2 (kappa): {len(ready)}/{sum(r['relabel'] for r in sample)} re-label postings finished pass 1; "
              f"each is eligible >= {cfg['min_days_between_passes']} days later: "
              f"{first.astimezone().strftime('%Y-%m-%d %H:%M')} to {last.astimezone().strftime('%Y-%m-%d %H:%M')}")
        young = [pid for pid, ts in ready if (days_since(ts, datetime.now(UTC)) or 0) < cfg["min_days_between_passes"]]
        print(f"  still too recent for pass 2: {len(young)}")
    return 0


def cmd_gold_kappa(args, settings: Settings) -> int:
    import csv

    from jobskill.gold.agreement import agreement, canonical_sets, describe
    from jobskill.gold.labels import LabelStore, replay_events, revision_summary, snapshot_at_first_done
    from jobskill.gold.sample import read_sample_csv

    gp = _gold_paths(settings)
    if not gp["sample"].exists():
        print("no sample yet: run `gold-sample`")
        return 1
    dictionary = _dictionary(settings)
    sample = read_sample_csv(gp["sample"])
    relabel = {r["posting_id"] for r in sample if r["relabel"]}
    events = LabelStore(gp["labels"]).events()
    final, done = replay_events(events)
    first = snapshot_at_first_done(events)
    both = sorted(pid for pid in relabel if (pid, 1) in done and (pid, 2) in done)
    print(f"re-label postings finished in BOTH passes: {len(both)} of {len(relabel)}")
    rev = revision_summary(events, 1)
    print(f"pass-1 revisions after the first 'done' (e.g. after an external cross-check): {rev['postings_with_changes']} "
          f"postings changed, +{rev['skills_added']} skills added, -{rev['skills_removed']} removed, "
          f"{rev['requirement_changed']} requirement changes, {rev['reopen_events']} reopen events")
    if not both:
        print("pass 2 is not done for any re-label posting yet (see `gold-status` for when it opens)")
        return 0

    def sets(src: dict, p: int) -> dict:
        return {pid: canonical_sets(src[(pid, p)], dictionary) for pid in both if (pid, p) in src}

    pass2 = sets(final, 2)
    results = {"pass-1 at first done (human only) vs pass 2": agreement(sets(first, 1), pass2),
               "pass-1 final (after edits) vs pass 2": agreement(sets(final, 1), pass2)}
    for name, r in results.items():
        ci = r["kappa_presence_ci95"]
        kp, kr = r["kappa_presence"], r["kappa_requirement"]
        print(f"\n{name}: {r['postings']} postings, {r['pairs']} (posting, skill) pairs")
        pa = r["percent_agreement_presence"]
        print(f"  presence    kappa {kp:.3f} ({describe(kp)})" if kp is not None else "  presence kappa undefined",
              f"| 95% CI {ci[0]:.2f}-{ci[1]:.2f}" if ci else "",
              f"| raw agreement {pa:.1%}" if pa is not None else "")
        print(f"  requirement kappa {kr:.3f} ({describe(kr)}) on {r['shared_pairs']} shared pairs"
              if kr is not None else f"  requirement kappa undefined ({r['shared_pairs']} shared pairs)")
    import json

    out = settings.data_dir.parent / "reports" / "gold_disagreements.csv"
    out.parent.mkdir(exist_ok=True)
    kappa_json = {"relabel_postings_done": len(both), "revision": rev,
                  "headline": {k: v for k, v in results["pass-1 at first done (human only) vs pass 2"].items() if k != "disagreements"},
                  "secondary": {k: v for k, v in results["pass-1 final (after edits) vs pass 2"].items() if k != "disagreements"}}
    (out.parent / "gold_kappa.json").write_text(json.dumps(kappa_json, indent=1, default=str), encoding="utf-8")
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["posting_id", "skill", "in_pass1_first_done", "in_pass2", "req_pass1", "req_pass2"])
        for d in results["pass-1 at first done (human only) vs pass 2"]["disagreements"]:
            w.writerow([d["posting_id"], d["skill"], d["in1"], d["in2"], d["req1"] or "", d["req2"] or ""])
    print(f"\ndisagreements (headline comparison) -> {out}\nDo NOT edit pass-1 labels to resolve them: the gold set "
          f"is pass 1, and agreement only measures how stable your labeling is.")
    return 0


def cmd_gold_load(args, settings: Settings) -> int:
    from jobskill.gold.export import gold_rows
    from jobskill.gold.labels import LabelStore
    from jobskill.gold.sample import read_sample_csv
    from jobskill.store import db

    gp = _gold_paths(settings)
    if not gp["sample"].exists():
        print("no sample yet: run `gold-sample`")
        return 1
    dictionary = _dictionary(settings)
    conn = db.connect(settings.db_path)
    ids = db.load_dictionary_tables(conn, dictionary)
    sample = read_sample_csv(gp["sample"])
    labels, done = LabelStore(gp["labels"]).replay()
    rows = gold_rows(labels, done, {r["posting_id"]: r for r in sample}, dictionary, ids)
    db.load_gold(conn, sample, rows)
    done_posts = {(r["posting_id"], r["annotator_pass"]) for r in rows}
    new = [r for r in rows if r["is_new"]]
    print(f"loaded {len(sample)} sampled postings and {len(rows)} gold labels from {len(done_posts)} completed "
          f"(posting, pass) pairs; {len(new)} labels are skills the dictionary does not know yet "
          f"(run `gold-new-skills`).")
    return 0


def cmd_gold_new_skills(args, settings: Settings) -> int:
    import csv

    from jobskill.gold.export import gold_rows, new_skill_rows
    from jobskill.gold.labels import LabelStore
    from jobskill.gold.sample import read_sample_csv

    gp = _gold_paths(settings)
    dictionary = _dictionary(settings)
    sample = read_sample_csv(gp["sample"])
    labels, done = LabelStore(gp["labels"]).replay()
    chosen = {r["posting_id"]: r for r in sample if args.split in ("all", r["split"])}
    if args.split == "all":
        print("WARNING: using TEST labels to grow the dictionary leaks test information into normalization.")
    else:
        print(f"using {args.split} labels only (test labels never feed the dictionary)")
    rows = new_skill_rows(gold_rows(labels, done, chosen, dictionary, {}, only_done=False), dictionary)
    out = settings.data_dir.parent / "reports" / "gold_new_skills.csv"
    out.parent.mkdir(exist_ok=True)
    cols = ["surface", "postings", "mentions", "llm_canonical_guess", "category", "example_quote", "suggested",
            "add_to_dictionary_as"]
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} gold skills are not in the dictionary -> {out}\n"
          f"fill add_to_dictionary_as, then: python -m jobskill.cli apply-aliases --csv {out}")
    return 0


def _eval_context(settings: Settings, split: str):
    import json

    from jobskill.eval.data import gold_sets
    from jobskill.gold.labels import LabelStore
    from jobskill.gold.sample import read_sample_csv

    gp = _gold_paths(settings)
    if not gp["sample"].exists():
        raise ConfigError("no gold sample yet: run `gold-sample` and label the postings first")
    cfg = load_yaml(settings.config_dir / "eval.yaml")
    dictionary = _dictionary(settings)
    sample = read_sample_csv(gp["sample"])
    labels, done = LabelStore(gp["labels"]).replay()
    texts = json.loads(gp["texts"].read_text(encoding="utf-8")) if gp["texts"].exists() else {}
    gold = gold_sets(labels, done, sample, dictionary, split)
    return cfg, dictionary, sample, labels, gold, texts


def _eval_predictions(conn, name: str, pids: list[str], texts: dict, dictionary, override: str | None = None,
                      prefer: str | None = None):
    """(pred sets, meta, evidence (failed, total) | None, usage | None, version label, runtime_s | None, model, pv)."""
    import time

    from jobskill.eval.data import e0_sets, evidence_failure, mentions_to_sets
    from jobskill.store import db

    if name == "e0":
        t0 = time.perf_counter()
        sets, meta = e0_sets({p: texts[p]["text"] for p in pids}, dictionary)
        return sets, meta, None, None, f"keyword/e0_{dictionary.digest}", time.perf_counter() - t0, "keyword", f"e0_{dictionary.digest}"
    from jobskill.eval.runner import pick_version

    chosen = pick_version(db.versions_covering(conn, name, pids), override, prefer)
    if chosen is None:
        return None
    model, pv, covered = chosen
    if covered < len(pids):
        missing = sorted(set(pids) - db.covered_ids(conn, name, model, pv, pids))
        print(f"  WARNING {name.upper()}: only {covered} of {len(pids)} postings have extractions for {model} / {pv}; "
              f"missing (counted as predicting nothing): {', '.join(missing[:6])}")
    mentions = db.load_eval_mentions(conn, name, model, pv, pids)
    sets, meta = mentions_to_sets(mentions, dictionary, pids)
    return (sets, meta, evidence_failure(mentions, pids), db.extraction_usage(conn, name, model, pv, pids),
            f"{model} / {pv}", None, model, pv)


def cmd_eval_e3(args, settings: Settings) -> int:
    import os

    from jobskill.eval.data import gold_surfaces
    from jobskill.eval.fewshot import EmbeddingRetriever, OllamaEmbedder, TfidfRetriever, build_examples, fewshot_note
    from jobskill.extract.e2 import build_prompt
    from jobskill.extract.run import PostingInput, run_e2
    from jobskill.llm.client import GroqClient, LlmError, OllamaClient
    from jobskill.store import db

    split = args.split
    conn = db.connect(settings.db_path)
    if split == "test":
        if not args.confirm_final:
            print("E3 on the TEST split must be run once per FINAL configuration. Tune k / retriever / prompt on --split dev.")
            print("If this configuration is final, re-run with --confirm-final.")
            prior = db.test_run_records(conn)
            if prior:
                print("test-split configurations recorded so far:")
                for e, m, p, k, t in prior:
                    print(f"  {e} / {m} / {p} ({k} record(s), first {t})")
            return 2
    cfg, dictionary, sample, labels, _gold_target, texts = _eval_context(settings, split)
    _c, _d, _s, _l, dev_gold, _t = _eval_context(settings, "dev")
    e3 = cfg["e3"]
    if not dev_gold or not texts:
        print("need completed dev labels and data/gold/sample_texts.json (run gold-sample and label the postings)")
        return 1
    pool = {pid: {"title": texts[pid]["title"], "text": texts[pid]["text"], "gold": g,
                  "surfaces": gold_surfaces(labels, pid, dictionary)} for pid, g in dev_gold.items()}
    docs = {pid: p["text"] for pid, p in pool.items()}
    llm = load_yaml(settings.config_dir / "llm.yaml")
    try:
        retriever = (EmbeddingRetriever(docs, OllamaEmbedder(e3["embed_model"], llm["ollama"]["host"]))
                     if e3["retriever"] == "ollama" else TfidfRetriever(docs))
    except LlmError as exc:
        print(f"retriever error: {exc}\n(or set eval.yaml e3.retriever: tfidf to run without an embedding model)")
        return 2
    provider = args.provider or llm["provider"]
    base_prompt, base_version = build_prompt(settings.config_dir.parent / "prompts" / f"{llm['prompt_version']}.txt",
                                             bool(llm["extract_soft_skills"]))
    try:
        note = fewshot_note(e3["prompt_label"])
    except KeyError as exc:
        print(exc.args[0])
        return 2
    version = f"{base_version}+{e3['prompt_label']}+k{e3['k']}+{e3['retriever']}"
    if provider == "ollama":
        o = llm["ollama"]
        client = OllamaClient(model=args.model or o["model"], host=o["host"], num_ctx=e3["num_ctx"],
                              num_predict=o["num_predict"], temperature=llm["temperature"], timeout_s=o["timeout_s"],
                              keep_alive=o["keep_alive"], format_mode=o["format_mode"], think=o.get("think"),
                              seed=o.get("seed"))
        price = {"input": 0.0, "output": 0.0}
    else:
        g = llm["groq"]
        price = g["price_per_mtok"] | {"cached_input_discount": g["cached_input_discount"]}
        try:
            client = GroqClient(api_key=os.environ.get("GROQ_API_KEY"), model=args.model or g["model"],
                                reasoning_effort=g["reasoning_effort"], temperature=llm["temperature"],
                                max_completion_tokens=g["max_completion_tokens"], max_retries=llm["max_retries"],
                                tpm_limit=200000 if args.paid else g["tpm_limit"],
                                daily_token_budget=None if args.paid else g["daily_token_budget"])
        except LlmError as exc:
            print(f"config error: {exc}")
            return 2
    targets = [PostingInput(r["posting_id"], texts[r["posting_id"]]["title"], texts[r["posting_id"]]["text"], [r["track"]])
               for r in sample if r["split"] == split and r["posting_id"] in texts]
    if args.limit:
        targets = targets[: args.limit]
    store = db.DuckStore(conn)
    print(f"E3 {split}: {len(targets)} postings, k={e3['k']}, retriever={e3['retriever']}, model {client.model}, "
          f"prompt {version}. Few-shot examples come from the {len(pool)} DEV postings only.")
    summary = run_e2(
        store, client, dictionary, targets, base_prompt + note, version, e3["max_text_chars"], price,
        extractor="e3", split=split,
        examples_fn=lambda p: build_examples(p.posting_id, p.text, retriever, pool, e3["k"], e3["example_chars"],
                                             dictionary, exclude_self=(split == "dev")))
    print(f"run {summary.run_id}: ok {summary.n_ok}, failed {summary.n_failed}, already done {summary.n_already_done}, "
          f"skills {summary.skills_total}, evidence failures {summary.skills_evidence_failed}, "
          f"tokens {summary.tokens_in:,} in / {summary.tokens_out:,} out, model time {summary.latency_s:.0f}s")
    print(f"next: python -m jobskill.cli eval-score --split {split}")
    return 3 if summary.stopped_early else 0


def cmd_eval_score(args, settings: Settings) -> int:
    import csv
    import json
    from pathlib import Path

    from jobskill.eval.audit import read_audit, summarize_audit
    from jobskill.eval.data import closed_view, skill_category
    from jobskill.eval.metrics import evaluate, requirement_confusion
    from jobskill.eval.mlflow_log import log_run
    from jobskill.eval.report import render_summary
    from jobskill.eval.runner import build_result
    from jobskill.eval.sensitivity import bootstrap, compare, rank_gaps
    from jobskill.gap import PostingMeta
    from jobskill.store import db

    split = args.split
    cfg, dictionary, sample, _labels, gold, texts = _eval_context(settings, split)
    if not gold or not texts:
        print(f"no completed gold labels for the {split} split (or no sample_texts.json)")
        return 1
    pids = sorted(gold)
    conn = db.connect(settings.db_path)
    llm = load_yaml(settings.config_dir / "llm.yaml")
    price = llm["groq"]["price_per_mtok"] | {"cached_input_discount": llm["groq"]["cached_input_discount"]}
    cat_of = lambda sk: skill_category(sk, dictionary)  # noqa: E731
    overrides = {"e2": args.e2_version, "e3": args.e3_version}
    results: dict = {}
    preds: dict = {}
    for name in [x for x in args.extractors.split(",") if x]:
        prefer = f"+{cfg['e3']['prompt_label']}+" if name == "e3" else None
        got = _eval_predictions(conn, name, pids, texts, dictionary, overrides.get(name), prefer)
        if got is None:
            print(f"  skipping {name.upper()}: no extractions cover these postings (run `eval-e3 --split {split}` for E3)")
            continue
        sets, meta, evidence, usage, version, runtime, model, pv = got
        preds[name] = (sets, meta, model, pv)
        results[name] = build_result(name, version, gold, sets, cat_of, evidence, usage, price, cfg["bootstrap"], runtime)
        results[name]["closed"] = evaluate(closed_view(gold), closed_view(sets), cat_of, cfg["bootstrap"]["n"],
                                           cfg["bootstrap"]["seed"])
        results[name]["empty_postings"] = [p for p in pids if not sets.get(p)]
        results[name]["req_confusion"] = requirement_confusion(gold, sets)
    if not results:
        return 1
    # ---- downstream sensitivity ----
    by_id = {r["posting_id"]: r for r in sample}
    cmeta = db.company_meta(conn, sorted({by_id[p]["company_id"] for p in pids}))
    metas = {p: PostingMeta(p, *cmeta.get(by_id[p]["company_id"], (False, "other"))) for p in pids}
    truth = db.load_truth_have(conn)
    gap_cfg = load_yaml(settings.config_dir / "gap.yaml")
    sc = cfg["sensitivity"]
    gold_rows = rank_gaps(gold, metas, truth, dictionary, gap_cfg)
    sens = {}
    for name, (sets, _m, _mo, _pv) in preds.items():
        res = compare(gold_rows, rank_gaps(sets, metas, truth, dictionary, gap_cfg), sc["top_n"])
        res.update(bootstrap(gold, sets, metas, truth, dictionary, gap_cfg, sc["top_n"], sc["n_boot"], sc["seed"]))
        sens[name] = res
    # ---- audit (if the verdicts were filled in) ----
    out_dir = settings.data_dir.parent / "reports" / "eval" / split
    out_dir.mkdir(parents=True, exist_ok=True)
    audit = None
    for name in results:
        ap = out_dir / f"hallucination_audit_{name}.csv"
        if ap.exists():
            m = results[name]["metrics"]
            audit = summarize_audit(read_audit(Path(ap)), m["tp"], m["fp"])
            break
    gold_pairs = sum(len(v) for v in gold.values())
    known = sum(1 for v in gold.values() for sk in v if not sk.startswith("new:"))
    notes = [
        "n is small (a few dozen postings, 3 tracks): intervals are wide and per-category numbers are noisy.",
        "Gold is a single annotator (agreement is reported separately by `gold-kappa`); the dev split is used only for tuning.",
        "Soft skills are excluded from extraction, gold and scoring. Parents are not expanded: scoring is at the level named.",
        "The E2 prompt was written after reading about 15 corpus outputs, before the gold sample existed; any overlap with test is incidental.",
        "Latency is measured on a local GPU; the dollar figure prices the same tokens at the hosted Groq rate (local cost is $0).",
        "Pass-1 gold labels were cross-checked against a blind LLM annotator before this evaluation (see docs/DECISIONS.md).",
    ]
    test_runs = db.test_run_records(conn) if split == "test" else []
    md = render_summary(split, len(pids), gold_pairs, known / gold_pairs if gold_pairs else None, results, sens,
                        test_runs, audit, notes)
    (out_dir / "eval_summary.md").write_text(md, encoding="utf-8")
    (out_dir / "eval_metrics.json").write_text(json.dumps({"results": results, "sensitivity": sens}, indent=1, default=str),
                                               encoding="utf-8")
    for name, r in results.items():
        with open(out_dir / f"errors_{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["kind", "skill", "postings"])
            w.writerows([["missed", s_, k] for s_, k in r["errors"]["most_missed"]])
            w.writerows([["over_extracted", s_, k] for s_, k in r["errors"]["most_over_extracted"]])
    from datetime import datetime

    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    for name, r in results.items():
        m = r["metrics"]
        cl = r["cost_latency"]
        _sets, _meta, model, pv = preds[name]
        metrics_flat = {"micro_precision": m["micro_precision"], "micro_recall": m["micro_recall"],
                        "micro_f1": m["micro_f1"], "macro_f1": m["macro_f1"],
                        "requirement_accuracy": m["requirement_accuracy"], "unsupported_rate": m["unsupported_rate"],
                        "evidence_fail_rate": (r["evidence"] or {}).get("rate"),
                        "latency_s_per_1000": cl["latency_s_per_1000"],
                        "hosted_usd_per_1000": cl["hosted_equivalent_usd_per_1000"],
                        "closed_micro_f1": r["closed"]["micro_f1"], "closed_micro_recall": r["closed"]["micro_recall"],
                        "spearman_vs_gold": sens.get(name, {}).get("spearman"),
                        "jaccard_vs_gold": sens.get(name, {}).get("jaccard_top_n")}
        run_id = f"eval-{stamp}-{split}-{name}"
        db.insert_eval_run(conn, run_id, name, model, pv, split, {"split": split, "n_postings": len(pids)},
                           metrics_flat, 0.0, cl["latency_s_per_1000"] or 0.0)
        mlf = log_run(settings.data_dir.parent, cfg["mlflow"], run_id,
                      {"split": split, "extractor": name, "model": model, "prompt_version": pv,
                       "n_postings": len(pids)}, metrics_flat,
                      [out_dir / "eval_summary.md", out_dir / "eval_metrics.json"])
        if mlf is None and name == list(results)[0]:
            print("  (mlflow is not installed: results are in the eval_runs table and reports/eval; "
                  "`python -m pip install mlflow` to log runs)")
    ci = lambda r, k: r["metrics"]["ci95"].get(k)  # noqa: E731
    print(f"\n{split} split: {len(pids)} postings, {gold_pairs} gold pairs ({known / gold_pairs:.0%} in the dictionary)")
    for name, r in results.items():
        print(f"  {name.upper()} version scored: {r['version']}")
    for name, r in results.items():
        m = r["metrics"]
        lo, hi = ci(r, "micro_f1") or (float("nan"), float("nan"))
        ev = r["evidence"]["rate"] if r["evidence"] else None
        ev_txt = "-" if ev is None else f"{ev:.1%}"
        print(f"  {name.upper():3} P {m['micro_precision'] or 0:.3f}  R {m['micro_recall'] or 0:.3f}  "
              f"F1 {m['micro_f1'] or 0:.3f} ({lo:.2f}-{hi:.2f})  macro-F1 {m['macro_f1'] or 0:.3f}  "
              f"req-acc {m['requirement_accuracy'] or 0:.3f}  evidence-fail {ev_txt}")
    print("  closed vocabulary (dictionary skills only):")
    for name, r in results.items():
        c = r["closed"]
        print(f"  {name.upper():3} P {c['micro_precision'] or 0:.3f}  R {c['micro_recall'] or 0:.3f}  "
              f"F1 {c['micro_f1'] or 0:.3f}  macro-F1 {c['macro_f1'] or 0:.3f}  ({c['n_gold']} gold pairs)")
        if r["empty_postings"]:
            print(f"      {name.upper()} predicted ZERO skills for {len(r['empty_postings'])} posting(s): "
                  f"{', '.join(r['empty_postings'][:4])}")
    for name, sres in sens.items():
        print(f"  gap ranking vs gold, {name.upper()}: Spearman {sres['spearman'] if sres['spearman'] is None else round(sres['spearman'], 3)}, "
              f"Jaccard@{sc['top_n']} {sres['jaccard_top_n'] if sres['jaccard_top_n'] is None else round(sres['jaccard_top_n'], 3)}")
    print(f"\nwrote {out_dir / 'eval_summary.md'}")
    return 0


def cmd_eval_audit_sample(args, settings: Settings) -> int:
    from jobskill.eval.audit import (VERDICT_HELP, audit_rows, merge_existing, read_audit, sample_false_positives,
                                     write_audit)
    from jobskill.eval.metrics import false_positives
    from jobskill.store import db

    split = args.split
    cfg, dictionary, sample, _labels, gold, texts = _eval_context(settings, split)
    pids = sorted(gold)
    conn = db.connect(settings.db_path)
    got = _eval_predictions(conn, args.extractor, pids, texts, dictionary, None)
    if got is None:
        print(f"no {args.extractor.upper()} extractions cover the {split} postings")
        return 1
    sets, meta = got[0], got[1]
    fps = false_positives(gold, sets)
    chosen = sample_false_positives(fps, cfg["audit"]["n"], cfg["audit"]["seed"])
    tracks = {r["posting_id"]: r["track"] for r in sample}
    rows = audit_rows(chosen, sets, meta, {p: texts[p]["text"] for p in pids}, tracks)
    out = settings.data_dir.parent / "reports" / "eval" / split / f"hallucination_audit_{args.extractor}.csv"
    kept = 0
    if out.exists():
        rows, kept = merge_existing(rows, read_audit(out))
    write_audit(out, rows)
    print(f"{len(fps)} false positives for {args.extractor.upper()} on {split}; sampled {len(rows)} -> {out}")
    if kept:
        print(f"kept {kept} verdict/notes already in the file; quote columns were refreshed")
    print("Fill `verdict` for each row with exactly one of:")
    for name, text in VERDICT_HELP.items():
        print(f"  {name:20} {text}")
    print("Then run `eval-audit-summary` (and re-run `eval-score` to put it in the report).")
    return 0


def cmd_eval_audit_summary(args, settings: Settings) -> int:
    import json

    from jobskill.eval.audit import read_audit, summarize_audit

    out_dir = settings.data_dir.parent / "reports" / "eval" / args.split
    mpath, apath = out_dir / "eval_metrics.json", out_dir / f"hallucination_audit_{args.extractor}.csv"
    if not mpath.exists() or not apath.exists():
        print("run `eval-score` and `eval-audit-sample` first")
        return 1
    m = json.loads(mpath.read_text(encoding="utf-8"))["results"][args.extractor]["metrics"]
    res = summarize_audit(read_audit(apath), m["tp"], m["fp"])
    print(f"sampled {res['sampled']}, judged {res['judged']}, unjudged {res['unjudged']}")
    if res["invalid_verdicts"]:
        print(f"INVALID verdict values (fix them): {sorted(set(res['invalid_verdicts']))}")
    print("counts:", res["counts"])
    if res["judged"]:
        print(f"estimated true hallucination share of false positives: {res['estimated_true_hallucination_rate_of_fp']:.1%}")
        print(f"estimated hallucination rate over ALL predictions: {res['estimated_hallucination_rate_of_all_predictions']:.1%}")
        print(f"estimated precision if gold misses counted as correct: {res['estimated_adjusted_precision']:.3f} "
              f"(vs {m['micro_precision']:.3f} measured; small-sample estimate)")
    return 0


def cmd_dictionary_diff(args, settings: Settings) -> int:
    from jobskill.extract.dictionary_edit import diff_dictionaries

    seed = Path(args.against) if args.against else settings.config_dir.parent / "tests" / "fixtures" / "skills_seed.yaml"
    if not seed.exists():
        print(f"no seed dictionary at {seed}")
        return 1
    d = diff_dictionaries(seed, settings.config_dir / "skills.yaml")
    print(f"vs {seed.name}: +{len(d['aliases_added'])} aliases, -{len(d['aliases_removed'])} aliases, "
          f"+{len(d['skills_added'])} skills, -{len(d['skills_removed'])} skills")
    for canon, alias in d["aliases_added"]:
        note = d["suspicious"].get((canon, alias))
        print(f"  {'??' if note else '  '} {alias!r} -> {canon}" + (f"   <- SUSPICIOUS: {note}" if note else ""))
    for canon, alias in d["aliases_removed"]:
        print(f"   - removed {alias!r} from {canon}")
    for name in d["skills_added"]:
        print(f"   + new skill {name}")
    if d["suspicious"]:
        print("\nundo the ones that are wrong (judge each: is the left side really another name for the right side?):")
        for (canon, alias) in sorted(d["suspicious"]):
            print(f'  python -m jobskill.cli remove-alias "{alias}"')
    print("\nreview every added alias, not only the flagged ones; then run build-dictionary.")
    return 0


def cmd_inspect_posting(args, settings: Settings) -> int:
    import json

    from jobskill.gold.labels import LabelStore
    from jobskill.store import db

    pid = args.posting
    gp = _gold_paths(settings)
    if gp["texts"].exists():
        info = json.loads(gp["texts"].read_text(encoding="utf-8")).get(pid)
        if info:
            print(f"{pid}\n{info['title']} | {len(info['text'])} chars\n--- start of the posting ---\n"
                  f"{info['text'][:args.chars]}\n--- end of excerpt ---")
        labels, _ = LabelStore(gp["labels"]).replay()
        mine = labels.get((pid, 1), {})
        print(f"\nyour pass-1 gold labels ({len(mine)}): "
              + ", ".join(f"{k}:{v['requirement'][0]}" for k, v in sorted(mine.items())))
    conn = db.connect(settings.db_path)
    rows = db.extraction_details(conn, pid)
    if not rows:
        print("no stored extractions for this posting")
    for d in rows:
        print(f"\n[{d['extractor']}] {d['model']} / {d['prompt_version']}: status {d['status']}, {d['n_mentions']} mentions, "
              f"tokens {d['prompt_tokens']} in / {d['completion_tokens']} out, strict={d['strict_used']}, "
              f"truncated={d['truncated']}, problems={d['problems']}")
        print("   raw reply:", (d["raw_response"] or "")[:args.chars].replace("\n", " "))
    return 0


def cmd_remove_alias(args, settings: Settings) -> int:
    from jobskill.extract.dictionary_edit import remove_alias

    try:
        canon, alias = remove_alias(settings.config_dir / "skills.yaml", args.alias, dry_run=args.dry_run)
    except KeyError as exc:
        print(exc.args[0])
        return 1
    print(f"{'(dry run) ' if args.dry_run else ''}removed alias {alias!r} from {canon!r}")
    if not args.dry_run:
        print("next: python -m jobskill.cli build-dictionary")
    return 0


def cmd_gold_lint(args, settings: Settings) -> int:
    from jobskill.gold.labels import LabelStore
    from jobskill.gold.lint import fix_findings, lint_labels
    from jobskill.gold.sample import read_sample_csv

    gp = _gold_paths(settings)
    if not gp["sample"].exists():
        print("no gold sample yet")
        return 1
    sample = read_sample_csv(gp["sample"])
    labels, done = LabelStore(gp["labels"]).replay()
    findings = lint_labels(labels, done, sample)
    if args.fix and findings:
        kinds = ("placeholder", "noise", "sentence") if args.include_sentences else ("placeholder", "noise")
        removed = fix_findings(LabelStore(gp["labels"], "gold-lint-fix"), findings, kinds)
        print(f"removed {len(removed)} label(s) through the log (annotator 'gold-lint-fix'; each posting was reopened, "
              f"fixed and marked done again):")
        for pid, pass_no, key in removed:
            print(f"  pass {pass_no}  {pid}  {key!r}")
        labels, done = LabelStore(gp["labels"]).replay()
        findings = lint_labels(labels, done, sample)
        print()
    if not findings:
        print("gold labels look clean (no placeholder text, sentences, or single characters)")
        return 0
    print(f"{len(findings)} suspicious label(s). Fix in the labeler: pick the posting, Reopen, click the x next to it, "
          f"mark done again.")
    for f in findings:
        print(f"  {f['split']:4} pass {f['pass']}  {f['posting_id']}  {f['key']!r} ({f['requirement']}): {f['reason']}")
    print("Decide from the label text only; do not look at extractor output while cleaning the TEST labels.")
    return 0


def _group_skills(mentions: list[dict], pids: set[str], dictionary, exclude: set[str]) -> dict[str, list[str]]:
    out: dict[str, set[str]] = {pid: set() for pid in pids}
    for m in mentions:
        if m["posting_id"] in out and m["canonical"] in dictionary.entries and dictionary.category(m["canonical"]) not in exclude:
            out[m["posting_id"]].add(m["canonical"])
    return {pid: sorted(v) for pid, v in out.items()}


def cmd_final_gaps(args, settings: Settings) -> int:
    from jobskill.analysis import cluster as cl
    from jobskill.analysis.matrix import (attach_groups, base_rows, bootstrap, group_demand, prepare,
                                          required_only_demand, write_matrix_csv, write_meta)
    from jobskill.analysis.report import render_clusters_md, render_matrix_md
    from jobskill.analysis.sensitivity import build_variants, render_sensitivity_md, run_variants
    from jobskill.extract.e0 import E0Extractor
    from jobskill.extract.resolve import resolve_mentions
    from jobskill.gap import HEALTHCARE_TYPES, PostingMeta
    from jobskill.process.pipeline import load_pipeline_config
    from jobskill.store import db

    dictionary = _dictionary(settings)
    cfg = load_yaml(settings.config_dir / "gap.yaml")
    top_n = int(cfg["top_n"])
    conn = db.connect(settings.db_path)
    version = (args.model, args.prompt_version) if args.model and args.prompt_version \
        else db.pick_extraction_version(conn, args.extractor)
    if not version:
        print(f"no successful {args.extractor} extractions yet")
        return 1
    model, pv = version
    truth = db.load_truth_have(conn)
    if not truth:
        print("note: the truth table is empty, so every `have` is 0. Run `truth-validate --load` first.")
    root = settings.data_dir.parent
    exports, reports = root / "exports", root / "reports"
    exports.mkdir(exist_ok=True)
    reports.mkdir(exist_ok=True)
    mentions, unmatched = resolve_mentions(db.load_gap_mentions(conn, args.extractor, model, pv), dictionary, args.extractor)
    n_unmapped = sum(u.mentions for u in unmatched)
    coverage = len(mentions) / (len(mentions) + n_unmapped) if mentions or n_unmapped else None
    exclude = set(cfg.get("exclude_categories") or [])
    source = f"{args.extractor} / {model} / {pv}"
    print(f"source {source}; {coverage:.0%} of mentions map to the dictionary ({n_unmapped} unmapped mentions excluded)")
    long_rows: list[tuple] = []
    all_rows: dict[str, list] = {}
    meta: dict[str, dict] = {}
    for track, tcfg in load_pipeline_config(settings.config_dir).tracks.items():
        posts = db.load_track_postings(conn, settings.snapshot_date, track, args.extractor, model, pv)
        n_selected = db.load_gap_inputs(conn, settings.snapshot_date, track, args.extractor, model, pv)[1]
        if not posts:
            print(f"Track {track}: no postings with a usable extraction; skipped")
            continue
        pids = {p["posting_id"] for p in posts}
        metas = [PostingMeta(p["posting_id"], bool(p["is_target"]), p["employer_type"] or "other") for p in posts]
        inp = prepare(metas, mentions, dictionary, cfg)
        rows = base_rows(inp, truth, cfg)
        bootstrap(inp, rows, truth, cfg, args.n_boot, args.seed, top_n)
        # --- sub-role clusters ---
        titles = {p["posting_id"]: p["title"] or "" for p in posts}
        direct = _group_skills(mentions, pids, dictionary, exclude)
        res = cl.cluster_postings(cl.build_docs(titles, direct), (3, 6), args.seed)
        cl.label_clusters(res, {k: set(v) for k, v in direct.items()}, titles)
        by_cluster, _ = group_demand(inp, cfg, res.assign, "cluster")
        geo = {p["posting_id"]: p["geo_bucket"] or "unplaced" for p in posts}
        by_geo, _ = group_demand(inp, cfg, geo, "geo", min_size=args.min_geo)
        seg = {p["posting_id"]: "healthcare" if (p["employer_type"] in HEALTHCARE_TYPES or p["healthcare_flag"]) else "other"
               for p in posts}
        by_seg, _ = group_demand(inp, cfg, seg, "seg", min_size=5)
        by_required = {skill: {"req:required_only": v} for skill, v in required_only_demand(inp).items()}
        cols = attach_groups(rows, by_cluster, by_geo, by_seg, by_required)
        write_matrix_csv(exports / f"gap_matrix_{track}.csv", rows, cols)
        cluster_gaps = {c: base_rows(inp, truth, cfg, [p for p, cc in res.assign.items() if cc == c]) for c in res.sizes}
        (reports / f"gap_matrix_{track}.md").write_text(
            render_matrix_md(track, tcfg.name, rows, len(posts), n_selected, top_n, args.n_boot, source, coverage), encoding="utf-8")
        (reports / f"clusters_{track}.md").write_text(render_clusters_md(track, tcfg.name, res, cluster_gaps, len(posts)),
                                                      encoding="utf-8")
        # --- sensitivity ---
        if not args.no_sensitivity:
            texts = db.load_track_posting_texts(conn, settings.snapshot_date, track, sorted(pids))
            e0 = E0Extractor(dictionary)
            e0_mentions = [{"posting_id": pid, "canonical": m.canonical, "requirement": m.requirement}
                           for pid, text in texts.items() for m in e0.extract(text) if m.canonical]
            report = run_variants(build_variants(metas, mentions, e0_mentions, dictionary, cfg), truth, top_n)
            (reports / f"sensitivity_{track}.md").write_text(render_sensitivity_md(track, tcfg.name, report), encoding="utf-8")
            robust = f"robust top-10: {len(report['robust'])}/10"
            sens_info = {"robust": report["robust"], "fragile": report["fragile"], "results": report["results"]}
        else:
            robust = "sensitivity skipped"
            sens_info = {}
        all_rows[track] = rows
        meta[track] = {"name": tcfg.name, "n_postings": len(posts), "n_selected": n_selected, "coverage": coverage,
                       "source": source, "n_healthcare": sum(1 for v in seg.values() if v == "healthcare"),
                       "clusters": {"k": res.k, "weak": res.weak, "silhouettes": {str(k): v for k, v in res.silhouettes.items()},
                                    "names": {c: cl.cluster_name(res, c) for c in res.sizes}, "sizes": res.sizes},
                       "sensitivity": sens_info}
        for m in mentions:
            if m["posting_id"] in pids and m["canonical"] in dictionary.entries:
                long_rows.append((m["posting_id"], track, m["canonical"], dictionary.category(m["canonical"]), "skill",
                                  m["requirement"], m.get("surface", ""), m.get("evidence_quote", ""), args.extractor))
        top = [r for r in rows if r.gap_pct > 0][:5]
        print(f"Track {track}: {len(posts)}/{n_selected} postings, k={res.k}"
              f"{' (weak structure)' if res.weak else ''}, {robust}")
        for r in top:
            stab = "n/a" if r.rank_stability is None else f"{r.rank_stability:.2f}"
            print(f"   #{r.rank:<2} {r.skill:24} gap {r.gap_pct:5.1f} ({r.gap_lo or 0:.1f}-{r.gap_hi or 0:.1f})  "
                  f"demand {r.demand_pct:5.1f}%  have {r.have:g}  stability {stab}")
    write_meta(exports / "gap_meta.json", meta)
    n_post = db.export_postings_parquet(conn, settings.snapshot_date, exports / "postings.parquet")
    n_long = db.export_skills_long_parquet(conn, long_rows, exports / "skills_long.parquet")
    print(f"exports/: gap_matrix_*.csv, postings.parquet ({n_post} rows), skills_long.parquet ({n_long} rows); reports/: "
          f"gap_matrix_*.md, clusters_*.md" + ("" if args.no_sensitivity else ", sensitivity_*.md"))
    print("next: python -m jobskill.cli rank-projects")
    return 0


def _load_matrices(settings: Settings) -> dict:
    from jobskill.analysis.matrix import read_matrix_csv

    out = {}
    for path in sorted((settings.data_dir.parent / "exports").glob("gap_matrix_*.csv")):
        out[path.stem.removeprefix("gap_matrix_")] = read_matrix_csv(path)
    return out


def cmd_rank_projects(args, settings: Settings) -> int:
    from jobskill.analysis.matrix import read_meta
    from jobskill.analysis.projects import (ProjectsError, decision_text, load_projects, modules_decision, rank_projects,
                                            render_projects_md, session_sensitivity)
    from jobskill.process.pipeline import load_pipeline_config

    matrices = _load_matrices(settings)
    if not matrices:
        print("no exports/gap_matrix_*.csv yet: run `final-gaps` first")
        return 1
    try:
        projects = load_projects(settings.config_dir / "projects.yaml", _dictionary(settings))
    except ProjectsError as exc:
        print(f"config/projects.yaml problems: {exc}")
        return 1
    names = {t: c.name for t, c in load_pipeline_config(settings.config_dir).tracks.items()}
    ranked = {t: rank_projects(projects, rows, args.top) for t, rows in matrices.items()}
    stability = {t: session_sensitivity(projects, rows) for t, rows in matrices.items()}
    meta = read_meta(settings.data_dir.parent / "exports" / "gap_meta.json")
    sizes = {t: m["n_postings"] for t, m in meta.items()}
    decision = modules_decision(matrices, args.module_top, sizes)
    out = settings.data_dir.parent / "reports" / "projects_ranked.md"
    out.write_text(render_projects_md(ranked, decision, names, args.module_top, stability), encoding="utf-8")
    for t, items in ranked.items():
        print(f"Track {t}: " + " > ".join(
            f"{r['key']} ({r['value']:.1f}, #1 in {stability[t][r['key']]['top1']:.0%} of session perturbations)" for r in items[:3]))
    for mod, d in decision.items():
        ranks = ", ".join(f"{t}: {('#' + str(r)) if r else '-'}" for t, r in d["ranks"].items())
        print(f"{mod} {d['label']}: {decision_text(d)}  ({d['skill']} gap rank {ranks})")
    print(f"wrote {out}")
    return 0


def cmd_real_hires(args, settings: Settings) -> int:
    from jobskill.analysis.hires import compare, profile_summary, read_hires, render_hires_md

    path = Path(args.hires) if args.hires else settings.data_dir / "manual" / "real_hires.csv"
    if not path.exists():
        print(f"no {path}. Copy the template (05_real_hire_profiles_template.csv) there, delete its example row, and add "
              f"15-25 anonymized profiles per track (no names or profile URLs).")
        return 1
    matrices = _load_matrices(settings)
    if not matrices:
        print("no exports/gap_matrix_*.csv yet: run `final-gaps` first")
        return 1
    summary = profile_summary(read_hires(path), _dictionary(settings))
    reports = settings.data_dir.parent / "reports"
    for track, summ in summary.items():
        if track not in matrices:
            print(f"Track {track}: no gap matrix, skipped")
            continue
        table = compare(summ, matrices[track])
        (reports / f"real_hires_{track}.md").write_text(render_hires_md(track, summ, table), encoding="utf-8")
        wish = [r["skill"] for r in table if r["flag"] == "wish-list"][:5]
        hidden = [r["skill"] for r in table if r["flag"] == "hidden signal"][:5]
        print(f"Track {track}: {summ['n']} profiles | wish-list: {', '.join(wish) or '-'} | hidden signals: {', '.join(hidden) or '-'}")
    return 0


def cmd_build_report(args, settings: Settings) -> int:
    import json
    from datetime import date

    import yaml

    from jobskill.analysis.matrix import read_meta
    from jobskill.dashboard import bundle as bd
    from jobskill.dashboard import core as dcore
    from jobskill.dashboard import docs as ddocs
    from jobskill.dashboard import figures as dfigs
    from jobskill.dashboard import summary as dsum
    from jobskill.eval.audit import read_audit
    from jobskill.process.pipeline import STAGES
    from jobskill.store import db

    root = settings.data_dir.parent
    exports, reports = root / "exports", root / "reports"
    gap_meta = read_meta(exports / "gap_meta.json")
    sources = {p.stem.removeprefix("gap_matrix_"): p for p in sorted(exports.glob("gap_matrix_*.csv"))}
    if not gap_meta or not sources:
        print("no exports/gap_matrix_*.csv or gap_meta.json yet: run `final-gaps` first")
        return 1
    conn = db.connect(settings.db_path)
    # ---- evaluation (optional pieces are skipped with a note) ----
    ev_dir = reports / "eval" / "test"
    metrics = json.loads((ev_dir / "eval_metrics.json").read_text(encoding="utf-8")) if (ev_dir / "eval_metrics.json").exists() else {}
    audit_path = ev_dir / "hallucination_audit_e2.csv"
    audit_rows = read_audit(audit_path) if audit_path.exists() else None
    kappa_path = reports / "gold_kappa.json"
    kappa = json.loads(kappa_path.read_text(encoding="utf-8")) if kappa_path.exists() else None
    if not metrics:
        print("note: no reports/eval/test/eval_metrics.json, so the Eval tab will be empty (run `eval-score --split test`)")
    eval_json = bd.eval_bundle(metrics, audit_rows, kappa)
    # ---- posting explorer: hand labels vs the E2 reader on the test postings ----
    explorer: dict = {}
    try:
        cfg, dictionary, sample, _labels, gold, texts = _eval_context(settings, "test")
        got = _eval_predictions(conn, "e2", sorted(gold), texts, dictionary, None, None) if gold else None
        if got:
            sets, meta_q = got[0], got[1]
            info = {r["posting_id"]: {"title": r["title"], "company": r["company_id"], "track": r["track"], "url": r["url"]}
                    for r in sample if r["split"] == "test"}
            verdicts = {(r["posting_id"], r["skill"]): r["verdict"] for r in (audit_rows or []) if r.get("verdict")}
            explorer = bd.explorer_bundle({p: info[p] for p in gold if p in info}, gold, sets, meta_q, verdicts)
    except ConfigError as exc:
        print(f"note: posting explorer skipped ({exc})")
    if not explorer:
        print("note: no explorer data (needs the gold labels and E2 extractions on this machine)")
    # ---- funnel, projects, meta ----
    corpus = db.corpus_counts(conn, settings.snapshot_date)
    funnel = bd.funnel_bundle(db.funnel_counts(conn, settings.snapshot_date), STAGES, corpus)
    raw_projects = (yaml.safe_load((settings.config_dir / "projects.yaml").read_text(encoding="utf-8")) or {}).get("projects", [])
    meta = {"generated": date.today().isoformat(), "snapshot_date": settings.snapshot_date,
            "source": next((m["source"] for m in gap_meta.values() if m.get("source")), ""), "tracks": gap_meta,
            "mapped_share": next((m["coverage"] for m in gap_meta.values() if m.get("coverage") is not None), None),
            "dictionary_skills": len(_dictionary(settings).entries), "corpus": corpus}
    # ---- write both bundles (the public one is safe to deploy), then the docs ----
    loaded = {}
    for name, private in (("dashboard_data", False), ("dashboard_data_private", True)):
        out = root / name
        bd.write_bundle_dir(out, meta, eval_json, explorer, bd.projects_bundle(raw_projects), funnel, sources, private)
        b = dcore.load_bundle(out)
        texts_out = {"summary.md": dsum.build_summary(b, image_prefix=None, public=not private),
                     "model_card.md": ddocs.model_card(b), "data_statement.md": ddocs.data_statement(b)}
        for fname, text in texts_out.items():
            (out / fname).write_text(text, encoding="utf-8")
        loaded[private] = dcore.load_bundle(out)
    docs_b = loaded[False] if args.public_docs else loaded[True]
    docs_dir = root / "docs"
    (docs_dir / "figures").mkdir(parents=True, exist_ok=True)
    figs = dfigs.figure_set(docs_b, public=args.public_docs)
    for old in (docs_dir / "figures").glob("*.svg"):
        old.unlink()
    for name, svg in figs.items():
        (docs_dir / "figures" / name).write_text(svg, encoding="utf-8")
    (docs_dir / "SUMMARY.md").write_text(dsum.build_summary(docs_b, image_prefix="figures/", public=args.public_docs), encoding="utf-8")
    (docs_dir / "MODEL_CARD.md").write_text(ddocs.model_card(docs_b), encoding="utf-8")
    (docs_dir / "DATA_STATEMENT.md").write_text(ddocs.data_statement(docs_b), encoding="utf-8")
    print("dashboard_data/ (PUBLIC, safe to deploy) and dashboard_data_private/ (my ratings; gitignored) written")
    print(f"docs/SUMMARY.md, docs/MODEL_CARD.md, docs/DATA_STATEMENT.md and {len(figs)} figures in docs/figures/ "
          f"({'public' if args.public_docs else 'author'} view)")
    print("run the dashboard:  streamlit run src/jobskill/dashboard/app.py")
    return 0


def cmd_build_space(args, settings: Settings) -> int:
    import shutil

    root = settings.data_dir.parent
    pub = root / "dashboard_data"
    if not (pub / "meta.json").exists():
        print("no dashboard_data/ yet: run `build-report` first")
        return 1
    import json

    if json.loads((pub / "meta.json").read_text(encoding="utf-8")).get("private"):
        print("dashboard_data/ is marked private; refusing to build a Space from it")
        return 1
    out = Path(args.out) if args.out else root / "space"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    src = Path(__file__).resolve().parent / "dashboard"
    for name in ("app.py", "core.py", "charts.py", "summary.py", "figures.py"):
        shutil.copy(src / name, out / name)
    shutil.copytree(pub, out / "dashboard_data")
    (out / "requirements.txt").write_text("streamlit>=1.30\n", encoding="utf-8")
    (out / "README.md").write_text(
        "---\ntitle: JobSkillEval\nemoji: 📊\ncolorFrom: blue\ncolorTo: green\nsdk: streamlit\napp_file: app.py\npinned: false\n---\n\n"
        "# JobSkillEval dashboard\n\nWhich skills do entry-level tech and health-data postings ask for, and what is missing from "
        "*your* skill set? Enter your own skills in the sidebar. Built from public job postings; see the project repository for the "
        "pipeline, the evaluation of the AI reader, and the decisions log.\n", encoding="utf-8")
    print(f"Space folder written to {out}")
    print("deploy: create a Streamlit Space on huggingface.co, then")
    print(f"  git clone https://huggingface.co/spaces/<you>/<space-name> ; copy the contents of {out} into it ; git add . ; git commit ; git push")
    return 0


def cmd_report(args, settings: Settings) -> int:
    from jobskill.store import db

    companies = _companies(settings)
    curated = [c for c in companies if not is_discovered(c)]
    summary = track_summary(curated)
    print(f"curated companies: {len(curated)}; discovered boards: {len(companies) - len(curated)}")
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
    r.add_argument("--mark-unresolved-manual", action="store_true",
                   help="after probing, mark companies with no board found as manual ingest")
    r.set_defaults(fn=cmd_resolve)
    sub.add_parser("review-list").set_defaults(fn=cmd_review_list)
    rs = sub.add_parser("review-set", help="accept or reject one review entry")
    rs.add_argument("company_id")
    rs.add_argument("ats", choices=list(ATS_NAMES))
    rs.add_argument("decision", choices=["accepted", "rejected"])
    rs.set_defaults(fn=cmd_review_set)
    f = sub.add_parser("fetch")
    f.add_argument("--track", choices=["A", "B", "C"])
    f.add_argument("--company", help="company_id slug, e.g. flatiron-health")
    f.add_argument("--limit-companies", type=int)
    f.add_argument("--include-review", action="store_true")
    f.add_argument("--full", action="store_true",
                   help="store full text/JSON for every posting (default: stubs for non-matching titles)")
    f.set_defaults(fn=cmd_fetch)
    sub.add_parser("report").set_defaults(fn=cmd_report)
    d = sub.add_parser("discover", help="add Greenhouse/Lever boards found in the seed lists")
    d.add_argument("--max-boards", type=int, default=400)
    d.set_defaults(fn=cmd_discover)
    sub.add_parser("build-dictionary", help="validate config/skills.yaml and load it into DuckDB").set_defaults(
        fn=cmd_build_dictionary)
    x = sub.add_parser("extract", help="run the keyword baseline (e0) or the LLM extractor (e2)")
    x.add_argument("--extractor", choices=["e0", "e2"], required=True)
    x.add_argument("--strata", default="main", help="comma list: main,stretch,internship (default main)")
    x.add_argument("--tracks", help="comma list, e.g. A,C (default all)")
    x.add_argument("--limit", type=int, help="only the first N postings (smoke test)")
    x.add_argument("--provider", choices=["groq", "ollama"], help="override llm.yaml provider")
    x.add_argument("--model", help="override the configured model for the provider")
    x.add_argument("--dry-run", action="store_true", help="estimate tokens and cost, send nothing")
    x.add_argument("--paid", action="store_true", help="paid Developer tier: faster pacing, no daily cap")
    x.set_defaults(fn=cmd_extract)
    for name, fn, helptext in (
            ("audit-evidence", cmd_audit_evidence, "why were quotes rejected? classify and show examples"),
            ("recheck-evidence", cmd_recheck_evidence, "re-score stored mentions with the current guard (no model)")):
        a = sub.add_parser(name, help=helptext)
        a.add_argument("--extractor", choices=["e0", "e2"], default="e2")
        a.add_argument("--model")
        a.add_argument("--prompt-version")
        if name == "audit-evidence":
            a.add_argument("--limit", type=int, default=40, help="rejections to classify and print")
            a.add_argument("--posting", help="only this posting_id")
        a.set_defaults(fn=fn)
    g = sub.add_parser("gaps", help="preliminary top-N gap lists per track from stored extractions")
    g.add_argument("--extractor", choices=["e0", "e2"], default="e2")
    g.add_argument("--model")
    g.add_argument("--prompt-version")
    g.set_defaults(fn=cmd_gaps)
    aa = sub.add_parser("apply-aliases", help="apply the reviewed unmatched_surfaces.csv to config/skills.yaml")
    aa.add_argument("--csv", help="default: reports/unmatched_surfaces.csv")
    aa.add_argument("--dry-run", action="store_true")
    aa.add_argument("--accept-suggestions", action="store_true",
                    help="where add_to_dictionary_as is blank, use the `suggested` column")
    aa.set_defaults(fn=cmd_apply_aliases)
    gs = sub.add_parser("gold-sample", help="draw the 60-posting gold sample once (seeded, stratified)")
    gs.add_argument("--force", action="store_true", help="redraw (only possible before any label exists)")
    gs.set_defaults(fn=cmd_gold_sample)
    sub.add_parser("gold-status", help="labeling progress and when the kappa re-label pass opens").set_defaults(
        fn=cmd_gold_status)
    sub.add_parser("gold-kappa", help="agreement between pass 1 and the blind re-label pass 2").set_defaults(
        fn=cmd_gold_kappa)
    e3p = sub.add_parser("eval-e3", help="run the few-shot extractor (E3) on the dev or test gold postings")
    e3p.add_argument("--split", choices=["dev", "test"], required=True)
    e3p.add_argument("--confirm-final", action="store_true", help="required for --split test (run once per final config)")
    e3p.add_argument("--provider", choices=["groq", "ollama"])
    e3p.add_argument("--model")
    e3p.add_argument("--paid", action="store_true")
    e3p.add_argument("--limit", type=int)
    e3p.set_defaults(fn=cmd_eval_e3)
    es = sub.add_parser("eval-score", help="score E0/E2/E3 against the gold labels (metrics, CIs, sensitivity, report)")
    es.add_argument("--split", choices=["dev", "test"], required=True)
    es.add_argument("--extractors", default="e0,e2,e3")
    es.add_argument("--e2-version", help="'model|prompt_version' (default: best coverage)")
    es.add_argument("--e3-version", help="'model|prompt_version' (default: best coverage)")
    es.set_defaults(fn=cmd_eval_score)
    ea = sub.add_parser("eval-audit-sample", help="sample false positives for the manual hallucination audit")
    ea.add_argument("--split", choices=["dev", "test"], default="test")
    ea.add_argument("--extractor", choices=["e0", "e2", "e3"], default="e2")
    ea.set_defaults(fn=cmd_eval_audit_sample)
    eas = sub.add_parser("eval-audit-summary", help="summarize the filled-in hallucination audit")
    eas.add_argument("--split", choices=["dev", "test"], default="test")
    eas.add_argument("--extractor", choices=["e0", "e2", "e3"], default="e2")
    eas.set_defaults(fn=cmd_eval_audit_summary)
    ip = sub.add_parser("inspect-posting", help="show a posting, your gold labels, and every stored extraction of it")
    ip.add_argument("--posting", required=True)
    ip.add_argument("--chars", type=int, default=700)
    ip.set_defaults(fn=cmd_inspect_posting)
    dd = sub.add_parser("dictionary-diff", help="list every alias/skill added to config/skills.yaml since the shipped seed")
    dd.add_argument("--against", help="seed yaml to compare with (default: tests/fixtures/skills_seed.yaml)")
    dd.set_defaults(fn=cmd_dictionary_diff)
    ra = sub.add_parser("remove-alias", help="undo a wrong alias in config/skills.yaml")
    ra.add_argument("alias")
    ra.add_argument("--dry-run", action="store_true")
    ra.set_defaults(fn=cmd_remove_alias)
    gl = sub.add_parser("gold-lint", help="flag placeholder or junk gold labels (e.g. 'none'); --fix removes them")
    gl.add_argument("--fix", action="store_true", help="remove placeholder/noise labels through the log (close the labeler first)")
    gl.add_argument("--include-sentences", action="store_true",
                    help="with --fix: also remove sentence-like labels (read the list first; a long skill name would be lost)")
    gl.set_defaults(fn=cmd_gold_lint)
    fg = sub.add_parser("final-gaps", help="final gap matrix per track: CIs, rank stability, clusters, sensitivity, exports")
    fg.add_argument("--extractor", choices=["e0", "e2"], default="e2")
    fg.add_argument("--model")
    fg.add_argument("--prompt-version")
    fg.add_argument("--n-boot", type=int, default=1000)
    fg.add_argument("--seed", type=int, default=20261130)
    fg.add_argument("--min-geo", type=int, default=15, help="smallest geography bucket to report separately")
    fg.add_argument("--no-sensitivity", action="store_true")
    fg.set_defaults(fn=cmd_final_gaps)
    rp = sub.add_parser("rank-projects", help="rank candidate projects by the gaps they close; decide modules M1/M2")
    rp.add_argument("--top", type=int, default=5)
    rp.add_argument("--module-top", type=int, default=15)
    rp.set_defaults(fn=cmd_rank_projects)
    rh = sub.add_parser("real-hires", help="compare hand-collected hire profiles with posting demand (optional)")
    rh.add_argument("--hires", help="default: data/manual/real_hires.csv")
    rh.set_defaults(fn=cmd_real_hires)
    br = sub.add_parser("build-report", help="build the dashboard bundles, figures, plain-English summary, model card and data statement")
    br.add_argument("--public-docs", action="store_true", help="make docs/ public too (no personal gap lists or project ranking)")
    br.set_defaults(fn=cmd_build_report)
    bs = sub.add_parser("build-space", help="copy the dashboard and the PUBLIC bundle into a Hugging Face Space folder")
    bs.add_argument("--out", help="default: space/")
    bs.set_defaults(fn=cmd_build_space)
    sub.add_parser("gold-load", help="load sample + completed labels into DuckDB").set_defaults(fn=cmd_gold_load)
    gns = sub.add_parser("gold-new-skills", help="gold skills missing from the dictionary, as an apply-aliases CSV")
    gns.add_argument("--split", choices=["dev", "test", "all"], default="dev",
                     help="default dev: test labels must not shape the dictionary")
    gns.set_defaults(fn=cmd_gold_new_skills)
    sub.add_parser("ingest-manual", help="load data/manual/*.md into the raw store").set_defaults(
        fn=cmd_ingest_manual)
    sub.add_parser("process", help="clean text, strip PII, apply filters 1-7, write funnels").set_defaults(
        fn=cmd_process)
    sub.add_parser("funnel", help="re-render funnel reports from stored results").set_defaults(fn=cmd_funnel)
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
