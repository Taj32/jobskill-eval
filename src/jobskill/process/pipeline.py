"""Comparability filters 1-7 (spec s4), applied per (posting, track) in spec order.

Tracks are defined by TITLE, so one posting can land in several tracks. Every (posting, track)
row is kept with the stage that dropped it, which is what the funnel report counts.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cached_property
from pathlib import Path

from pydantic import BaseModel

from jobskill.config import load_yaml
from jobskill.process.geo import GeoRules, classify_location
from jobskill.process.pii import strip_pii
from jobskill.process.text import html_to_text
from jobskill.process.yoe import YoeResult, extract_yoe

STAGES = ["date", "geo", "title_include", "title_exclude", "yoe", "healthcare", "dedupe"]


class RawRow(BaseModel):
    posting_id: str
    company_id: str
    company_name: str = ""
    employer_type: str = "other"
    source: str
    title: str
    location: str | None = None
    url: str | None = None
    posted_at: str | None = None
    updated_at: str | None = None
    description_html: str | None = None
    description_plain: str | None = None
    forced_track: str | None = None  # manual postings may pin a track


class ProcessedPosting(BaseModel):
    posting_id: str
    track: str
    snapshot_date: str
    company_id: str
    source: str
    title: str
    title_norm: str
    location: str | None = None
    geo_bucket: str | None = None
    url: str | None = None
    posted_at: datetime | None = None
    updated_at: datetime | None = None
    text_clean: str | None = None
    min_yoe: int | None = None
    yoe_max_mention: int | None = None
    early_career_signal: bool | None = None
    stratum: str | None = None  # main | stretch | internship
    healthcare_flag: bool | None = None
    n_locations: int = 1
    locations_all: str | None = None  # JSON list
    stage_dropped: str | None = None
    drop_reason: str | None = None
    pii_stripped: str | None = None  # JSON counts


@dataclass
class TrackCfg:
    name: str
    include: list[re.Pattern]
    hints: list[re.Pattern]


@dataclass
class PipelineConfig:
    window_days: int
    tracks: dict[str, TrackCfg]
    geo: GeoRules
    exclude: re.Pattern
    roman: re.Pattern
    intern: re.Pattern
    early: list[re.Pattern]
    stretch_min: int
    yoe_window: int
    hc_types: set[str]
    hc_required_tracks: set[str]
    hc_sensitive: list[re.Pattern]
    hc_insensitive: list[re.Pattern]
    dedupe_similarity: float
    shingle_words: int


def load_pipeline_config(config_dir: Path) -> PipelineConfig:
    f = load_yaml(config_dir / "filters.yaml")
    t = load_yaml(config_dir / "tracks.yaml")["tracks"]
    ci = re.IGNORECASE
    return PipelineConfig(
        window_days=int(f["window_days"]),
        tracks={
            k: TrackCfg(v["name"], [re.compile(p, ci) for p in v["title_include"]],
                        [re.compile(p, ci) for p in v.get("diagnostic_hints", [])])
            for k, v in t.items()
        },
        geo=GeoRules.from_config(f["geo"]),
        exclude=re.compile(f["title_exclude"], ci),
        roman=re.compile(f["roman_levels"]),  # case-sensitive on purpose
        intern=re.compile(f["intern_title"], ci),
        early=[re.compile(p, ci) for p in f["early_career_signals"]],
        stretch_min=int(f["yoe"]["stretch_min"]),
        yoe_window=int(f["yoe"]["window_chars"]),
        hc_types=set(f["healthcare"]["employer_types"]),
        hc_required_tracks=set(f["healthcare"].get("required_for_tracks") or []),
        hc_sensitive=[re.compile(p) for p in f["healthcare"]["keywords_case_sensitive"]],
        hc_insensitive=[re.compile(p, ci) for p in f["healthcare"]["keywords"]],
        dedupe_similarity=float(f["dedupe"]["similarity"]),
        shingle_words=int(f["dedupe"]["shingle_words"]),
    )


def parse_dt(value: str | datetime | None) -> datetime | None:
    """ISO-ish string -> naive UTC datetime (None if unparsable)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).strip())
        except ValueError:
            return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt


def normalize_title(title: str) -> str:
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", title.lower())
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", t)).strip()


class _Ctx:
    """Per-posting values shared by all tracks, computed lazily (text cleaning is the slow part)."""

    def __init__(self, row: RawRow, cfg: PipelineConfig) -> None:
        self.row, self.cfg = row, cfg

    @cached_property
    def posted(self) -> datetime | None:
        return parse_dt(self.row.posted_at)

    @cached_property
    def updated(self) -> datetime | None:
        return parse_dt(self.row.updated_at)

    @cached_property
    def geo(self) -> tuple[str | None, int]:
        return classify_location(self.row.location, self.cfg.geo)

    @cached_property
    def cleaned(self) -> tuple[str, dict[str, int]]:
        raw = self.row.description_html or self.row.description_plain or ""
        is_html = bool(self.row.description_html)
        return strip_pii(html_to_text(raw, is_html=is_html))

    @cached_property
    def yoe(self) -> YoeResult:
        return extract_yoe(self.cleaned[0], self.cfg.yoe_window)

    @cached_property
    def early(self) -> bool:
        blob = f"{self.row.title}\n{self.cleaned[0][:4000]}"
        return any(p.search(blob) for p in self.cfg.early)

    @cached_property
    def healthcare(self) -> bool:
        if self.row.employer_type in self.cfg.hc_types:
            return True
        text = self.cleaned[0]
        return (any(p.search(text) for p in self.cfg.hc_sensitive)
                or any(p.search(text) for p in self.cfg.hc_insensitive))


def _evaluate(ctx: _Ctx, track: str, snapshot_date: str, cutoff: datetime) -> ProcessedPosting:
    row, cfg = ctx.row, ctx.cfg
    bucket, n_loc = ctx.geo
    out = ProcessedPosting(
        posting_id=row.posting_id, track=track, snapshot_date=snapshot_date,
        company_id=row.company_id, source=row.source, title=row.title,
        title_norm=normalize_title(row.title), location=row.location, geo_bucket=bucket,
        url=row.url, posted_at=ctx.posted, updated_at=ctx.updated, n_locations=max(n_loc, 1),
    )

    def drop(stage: str, reason: str) -> ProcessedPosting:
        out.stage_dropped, out.drop_reason = stage, reason
        return out

    # 1. date
    dates = [d for d in (ctx.posted, ctx.updated) if d]
    if not dates:
        return drop("date", "no_date")
    if max(dates) < cutoff:
        return drop("date", f"older_than_{cfg.window_days}d")
    # 2. geography: United States only (non-US evidence or no location at all is dropped)
    if bucket is None:
        return drop("geo", "no_location" if not (row.location or "").strip() else "non_us")
    # 3. title include
    if not any(p.search(row.title) for p in cfg.tracks[track].include):
        return drop("title_include", "no_title_match")
    # 4. title exclude (+ Track B "Data Analyst II" exception)
    m = cfg.exclude.search(row.title)
    if m:
        return drop("title_exclude", f"excluded:{m.group(0).lower()}")
    r = cfg.roman.search(row.title)
    if r:
        ok_ii = (r.group(0) == "II" and track == "B" and re.search(r"data analyst", row.title, re.I)
                 and ctx.yoe.min_yoe is not None and ctx.yoe.min_yoe <= cfg.stretch_min - 1)
        if not ok_ii:
            return drop("title_exclude", f"excluded:{r.group(0)}")
    is_intern = bool(cfg.intern.search(row.title))
    # 5. years of experience -> stratum (nothing is dropped here)
    if is_intern:
        out.stratum = "internship"
    else:
        out.min_yoe, out.yoe_max_mention = ctx.yoe.min_yoe, ctx.yoe.max_mention
        out.early_career_signal = ctx.early
        stretch = out.min_yoe is not None and out.min_yoe >= cfg.stretch_min and not ctx.early
        out.stratum = "stretch" if stretch else "main"
    # 6. healthcare flag: a stratum for analysis; only a filter for tracks listed in
    #    healthcare.required_for_tracks (empty since the 2026-11-24 "horizontal search" decision)
    out.healthcare_flag = ctx.healthcare
    if track in cfg.hc_required_tracks and not ctx.healthcare:
        return drop("healthcare", "no_healthcare_signal")
    out.text_clean = ctx.cleaned[0]
    out.pii_stripped = json.dumps(ctx.cleaned[1]) if ctx.cleaned[1] else None
    return out


def _shingles(text: str, k: int) -> set[str]:
    words = re.findall(r"\w+", text.lower())
    if len(words) <= k:
        return {" ".join(words)}
    return {" ".join(words[i:i + k]) for i in range(len(words) - k + 1)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def _dedupe(rows: list[ProcessedPosting], cfg: PipelineConfig) -> None:
    """Collapse same company + title_norm + track clones with text similarity >= threshold."""
    groups: dict[tuple[str, str, str], list[ProcessedPosting]] = {}
    for p in rows:
        if p.stage_dropped is None:
            groups.setdefault((p.company_id, p.track, p.title_norm), []).append(p)
    for members in groups.values():
        members.sort(key=lambda p: p.posting_id)
        clusters: list[tuple[ProcessedPosting, set[str], list[ProcessedPosting]]] = []
        for p in members:
            sh = _shingles(p.text_clean or "", cfg.shingle_words)
            for rep, rep_sh, items in clusters:
                if jaccard(sh, rep_sh) >= cfg.dedupe_similarity:
                    items.append(p)
                    p.stage_dropped, p.drop_reason = "dedupe", f"duplicate_of:{rep.posting_id}"
                    p.text_clean = None
                    break
            else:
                clusters.append((p, sh, [p]))
        for rep, _, items in clusters:
            rep.n_locations = len(items)
            rep.locations_all = json.dumps(sorted({i.location or "" for i in items}))


def run_pipeline(rows: list[RawRow], cfg: PipelineConfig, snapshot_date: str) -> list[ProcessedPosting]:
    """Evaluate every raw row against every track. Deterministic for a given input."""
    # "within N days of the snapshot": a posting exactly N days before the snapshot date is kept
    cutoff = datetime.fromisoformat(snapshot_date) - timedelta(days=cfg.window_days)
    out: list[ProcessedPosting] = []
    for row in sorted(rows, key=lambda r: r.posting_id):
        ctx = _Ctx(row, cfg)
        for track in cfg.tracks:
            if row.forced_track and row.forced_track != track:
                continue
            out.append(_evaluate(ctx, track, snapshot_date, cutoff))
    _dedupe(out, cfg)
    return out
