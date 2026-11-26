"""Assemble one extractor's evaluation result (metrics + errors + evidence + cost/latency)."""
from __future__ import annotations

from collections.abc import Callable

from jobskill.eval.metrics import error_tables, evaluate


def cost_latency(usage: dict | None, price: dict, runtime_s: float | None = None, n: int | None = None) -> dict:
    """Per-1,000-posting latency and hosted-equivalent cost. Local models cost $0 to run; the hosted-equivalent
    figure prices the same tokens at the paid Groq rate so cost-quality can still be compared (spec s11)."""
    if usage and usage["n"]:
        n = usage["n"]
        disc = price.get("cached_input_discount", 0.5)
        uncached = usage["prompt_tokens"] - usage["cached_tokens"]
        cost = (uncached * price["input"] + usage["cached_tokens"] * price["input"] * disc
                + usage["completion_tokens"] * price["output"]) / 1e6
        return {"n": n, "latency_s_per_1000": usage["latency_s"] / n * 1000,
                "hosted_equivalent_usd_per_1000": cost / n * 1000,
                "tokens_in_per_posting": usage["prompt_tokens"] / n, "tokens_out_per_posting": usage["completion_tokens"] / n}
    if runtime_s is not None and n:
        return {"n": n, "latency_s_per_1000": runtime_s / n * 1000, "hosted_equivalent_usd_per_1000": 0.0,
                "tokens_in_per_posting": 0.0, "tokens_out_per_posting": 0.0}
    return {"n": 0, "latency_s_per_1000": None, "hosted_equivalent_usd_per_1000": None,
            "tokens_in_per_posting": None, "tokens_out_per_posting": None}


def build_result(name: str, version: str, gold: dict, pred: dict, cat_of: Callable[[str], str],
                 evidence: tuple[int, int] | None, usage: dict | None, price: dict, boot: dict,
                 runtime_s: float | None = None) -> dict:
    ev = None
    if evidence is not None:
        ev = {"failed": evidence[0], "total": evidence[1], "rate": evidence[0] / evidence[1] if evidence[1] else None}
    return {
        "extractor": name, "version": version,
        "metrics": evaluate(gold, pred, cat_of, boot["n"], boot["seed"]),
        "errors": error_tables(gold, pred, 20),
        "evidence": ev,
        "cost_latency": cost_latency(usage, price, runtime_s, len(gold)),
    }


def pick_version(versions: list[tuple], override: str | None = None, prefer: str | None = None) -> tuple | None:
    """Choose one (model, prompt_version, n_covered) from versions ordered best-coverage-first.

    `override` = "model|prompt_version" wins outright. Otherwise versions whose prompt_version contains `prefer`
    (e.g. "+e3_v1+", the configured label) are chosen over any other, so a newer experimental version cannot be
    scored by accident; with no match the best-covered version is used.
    """
    if override:
        model, pv = override.split("|", 1)
        versions = [v for v in versions if v[0] == model and v[1] == pv]
    elif prefer:
        versions = [v for v in versions if prefer in v[1]] or versions
    return versions[0] if versions else None
