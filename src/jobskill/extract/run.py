"""Run an extractor over postings: resumable, logged, store-agnostic (DuckDB in prod, memory in tests)."""
from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from jobskill.extract.e0 import E0Extractor, Mention
from jobskill.extract.e2 import E2Outcome, extract_posting
from jobskill.extract.normalize import Dictionary
from jobskill.llm.client import BudgetExhausted, LlmClient, estimate_tokens


@dataclass
class PostingInput:
    posting_id: str
    title: str
    text: str
    tracks: list[str] = field(default_factory=list)


@dataclass
class RunSummary:
    run_id: str
    extractor: str
    model: str
    prompt_version: str
    n_selected: int = 0
    n_already_done: int = 0
    n_ok: int = 0
    n_failed: int = 0
    skills_total: int = 0
    skills_evidence_failed: int = 0
    skills_unmatched: int = 0
    n_truncated: int = 0
    tokens_in: int = 0
    tokens_cached: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    stopped_early: str | None = None
    split: str = "corpus:main"

    @property
    def evidence_fail_rate(self) -> float | None:
        return self.skills_evidence_failed / self.skills_total if self.skills_total else None

    def metrics(self) -> dict:
        return {**self.__dict__, "evidence_fail_rate": self.evidence_fail_rate}


class ExtractionStore(Protocol):
    def done_ids(self, extractor: str, model: str, prompt_version: str) -> set[str]: ...
    def save(self, run_id: str, extractor: str, model: str, prompt_version: str,
             row: dict, mentions: list[Mention]) -> None: ...
    def tokens_today(self, model: str) -> int: ...
    def observed_tokens(self, model: str, prompt_version: str) -> tuple[int, float, float] | None: ...
    def save_run(self, summary: RunSummary, config: dict) -> None: ...


def new_run_id(extractor: str) -> str:
    return f"{extractor}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"


def run_e0(store: ExtractionStore, dictionary: Dictionary, postings: list[PostingInput],
           run_id: str | None = None, progress: Callable[[str], None] = print) -> RunSummary:
    version = f"e0_{dictionary.digest}"  # a new dictionary is a new baseline version
    summary = RunSummary(run_id or new_run_id("e0"), "e0", "keyword", version, n_selected=len(postings))
    done = store.done_ids("e0", "keyword", version)
    extractor = E0Extractor(dictionary)
    for p in postings:
        if p.posting_id in done:
            summary.n_already_done += 1
            continue
        mentions = extractor.extract(p.text)
        store.save(summary.run_id, "e0", "keyword", version,
                   {"posting_id": p.posting_id, "status": "ok", "problems": None}, mentions)
        summary.n_ok += 1
        summary.skills_total += len(mentions)
    progress(f"E0 done: {summary.n_ok} postings, {summary.skills_total} skill mentions")
    store.save_run(summary, {"dictionary": dictionary.digest})
    return summary


def run_e2(
    store: ExtractionStore, client: LlmClient, dictionary: Dictionary, postings: list[PostingInput],
    prompt: str, prompt_version: str, max_chars: int = 12000,
    price: dict | None = None, run_id: str | None = None,
    progress: Callable[[str], None] = print, extractor: str = "e2",
    examples_fn: Callable[[PostingInput], list[tuple[str, str]] | None] | None = None,
    split: str = "corpus:main",
) -> RunSummary:
    """Run the LLM extractor over postings. extractor="e3" with `examples_fn` gives few-shot per posting."""
    price = price or {"input": 0.0, "output": 0.0}
    summary = RunSummary(run_id or new_run_id(extractor), extractor, client.model, prompt_version,
                         n_selected=len(postings), split=split)
    done = store.done_ids(extractor, client.model, prompt_version)
    todo = [p for p in postings if p.posting_id not in done]
    summary.n_already_done = len(postings) - len(todo)
    for i, p in enumerate(todo, 1):
        try:
            out: E2Outcome = extract_posting(client, p.posting_id, p.title, p.text, prompt,
                                             dictionary, max_chars,
                                             examples=examples_fn(p) if examples_fn else None)
        except BudgetExhausted as exc:
            summary.stopped_early = str(exc)
            progress(f"STOPPED: {exc}. Re-run the same command later: finished postings are skipped.")
            break
        summary.tokens_in += out.prompt_tokens
        summary.tokens_cached += out.cached_tokens
        summary.tokens_out += out.completion_tokens
        summary.latency_s += out.latency_s
        summary.n_truncated += int(out.truncated)
        if out.status != "ok":
            summary.n_failed += 1
            store.save(summary.run_id, extractor, client.model, prompt_version, _row(out), [])
            progress(f"[{i}/{len(todo)}] {p.posting_id}: {out.status.upper()} {'; '.join(out.problems)[:120]}")
            continue
        summary.n_ok += 1
        summary.skills_total += len(out.mentions)
        summary.skills_evidence_failed += sum(1 for m in out.mentions if not m.evidence_ok)
        summary.skills_unmatched += sum(1 for m in out.mentions if m.evidence_ok and not m.canonical)
        store.save(summary.run_id, extractor, client.model, prompt_version, _row(out), out.mentions)
        progress(f"[{i}/{len(todo)}] {p.posting_id}: {len(out.mentions)} skills, "
                 f"{sum(1 for m in out.mentions if not m.evidence_ok)} rejected, "
                 f"{out.prompt_tokens + out.completion_tokens} tokens")
    disc = price.get("cached_input_discount", 0.5)
    uncached = summary.tokens_in - summary.tokens_cached
    summary.cost_usd = (uncached * price["input"] + summary.tokens_cached * price["input"] * disc
                        + summary.tokens_out * price["output"]) / 1e6
    store.save_run(summary, {"prompt_version": prompt_version, "max_chars": max_chars, "price": price})
    return summary


def _row(out: E2Outcome) -> dict:
    r = out.result
    return {
        "posting_id": out.posting_id, "status": out.status,
        "title_normalized": r.title_normalized if r else None, "seniority": r.seniority if r else None,
        "min_yoe": r.min_yoe if r else None, "max_yoe": r.max_yoe if r else None,
        "degree_req": r.degree_req if r else None,
        "sponsorship_note": r.sponsorship_note if r else None,
        "prompt_tokens": out.prompt_tokens, "completion_tokens": out.completion_tokens,
        "cached_tokens": out.cached_tokens, "latency_s": out.latency_s, "strict_used": out.strict_used, "truncated": out.truncated,
        "problems": json.dumps(out.problems) if out.problems else None,
        "raw_response": out.raw_response,
    }


def estimate_run(postings: list[PostingInput], prompt: str, max_chars: int, daily_budget: int | None,
                 price: dict, observed: tuple[int, float, float] | None = None,
                 completion_estimate: int = 1300) -> dict:
    """Token and cost estimate before spending anything.

    With `observed` (n, avg tokens counted against limits per input, avg output) from earlier real
    runs of the same model + prompt, the estimate uses those; otherwise a heuristic (~3.5 chars per
    token, output ~1,300 tokens for a posting with ~18 skills, system prompt assumed cached).
    Tokens that count against rate limits exclude cached prompt tokens.
    """
    n = len(postings)
    prompt_tok = estimate_tokens(len(prompt))
    if observed and observed[0] >= 3:
        counted_in, avg_out, basis = observed[1] * n, observed[2] * n, f"observed on {observed[0]} real postings"
    else:
        counted_in = sum(estimate_tokens(len(p.title) + min(len(p.text), max_chars) + 40) for p in postings)
        avg_out, basis = completion_estimate * n, "heuristic (run --limit 5 for a real number)"
    disc = price.get("cached_input_discount", 0.5)
    cost = (counted_in * price["input"] + n * prompt_tok * price["input"] * disc + avg_out * price["output"]) / 1e6
    total = counted_in + avg_out
    return {
        "postings": n, "tokens_in": int(counted_in), "tokens_out": int(avg_out), "tokens_total": int(total),
        "paid_cost_usd": cost, "basis": basis,
        "free_tier_days": math.ceil(total / daily_budget) if daily_budget and total else None,
    }
