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
    if args.dry_run:
        for surface, target in res["aliases_added"][:40]:
            print(f"   {surface!r} -> {target}")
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
    rows = new_skill_rows(gold_rows(labels, done, {r["posting_id"]: r for r in sample}, dictionary, {},
                                    only_done=False), dictionary)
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
    sub.add_parser("gold-load", help="load sample + completed labels into DuckDB").set_defaults(fn=cmd_gold_load)
    sub.add_parser("gold-new-skills", help="gold skills missing from the dictionary, as an apply-aliases CSV").set_defaults(
        fn=cmd_gold_new_skills)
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
