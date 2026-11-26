import json

import pytest

from jobskill.config import ROOT
from jobskill.extract.e2 import build_prompt, extract_posting, parse_json
from jobskill.extract.normalize import Dictionary
from jobskill.extract.run import PostingInput, estimate_run, run_e0, run_e2
from jobskill.llm.client import BudgetExhausted, LlmError, LlmResult

DICT = Dictionary.load(ROOT / "tests" / "fixtures" / "skills_seed.yaml")
TEXT = ("Requirements\n- Proficiency in Python 3 and SQL.\n- Experience with PyTorch.\n"
        "Preferred\n- Familiarity with FooBarDB.\n")


def payload(skills, **over):
    p = {"title_normalized": "data scientist", "seniority": "entry", "min_yoe": 1, "max_yoe": None,
         "degree_req": "bachelors", "sponsorship_note": None, "skills": skills}
    p.update(over)
    return json.dumps(p)


def skill(surface, quote, guess=None, req="required", cat="language"):
    return {"surface": surface, "canonical_guess": guess or surface.lower(), "category": cat,
            "requirement": req, "evidence_quote": quote}


class FakeLlm:
    model = "fake-model"

    def __init__(self, script, tokens=(100, 50), cached=0):
        self.script, self.calls, self.tokens, self.cached = list(script), [], tokens, cached

    def complete_json(self, system, user, schema, schema_name):
        self.calls.append(user)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return LlmResult(item, self.tokens[0], self.tokens[1], self.model, 0.5, True, self.cached)


def go(client, text=TEXT, max_chars=12000):
    return extract_posting(client, "p1", "Data Scientist", text, "PROMPT", DICT, max_chars)


def test_guard_accepts_real_quotes_rejects_fabricated_and_normalizes_skills():
    good = payload([
        skill("Python 3", "Proficiency in Python 3 and SQL."),
        skill("SQL", "Proficiency in Python 3 and SQL."),
        skill("Rust", "Strong Rust skills preferred"),                       # fabricated quote
        skill("PyTorch", "Experience with something else entirely"),         # quote not in text
        skill("Kubernetes", "Proficiency in Python 3 and SQL."),             # surface not in quote
        skill("FooBarDB", "Familiarity with FooBarDB.", req="preferred", cat="tool"),  # real but unknown
    ])
    out = go(FakeLlm([good]))
    assert out.status == "ok" and out.prompt_tokens == 100 and out.completion_tokens == 50
    by = {m.surface: m for m in out.mentions}
    assert by["Python 3"].evidence_ok and by["Python 3"].canonical == "python"
    assert by["SQL"].canonical == "sql"
    assert (by["Rust"].evidence_ok, by["Rust"].reject_reason) == (False, "quote_not_in_text")
    assert by["PyTorch"].reject_reason == "quote_not_in_text"
    assert by["Kubernetes"].reject_reason == "surface_not_in_quote"
    assert by["FooBarDB"].evidence_ok and by["FooBarDB"].canonical is None  # goes to unmatched_surfaces
    assert by["FooBarDB"].requirement == "preferred"


def test_repair_retry_once_then_success_and_tokens_are_summed():
    llm = FakeLlm(["this is not json", payload([skill("SQL", "Proficiency in Python 3 and SQL.")])])
    out = go(llm)
    assert out.status == "ok" and len(llm.calls) == 2 and out.prompt_tokens == 200
    assert "rejected" in llm.calls[1] and "invalid JSON" in llm.calls[1]


def test_invalid_twice_is_a_failed_posting_not_an_exception():
    out = go(FakeLlm(["nope", json.dumps({"skills": []})]))
    assert out.status == "invalid" and out.problems and not out.mentions


def test_code_fenced_json_is_accepted():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    out = go(FakeLlm(["```json\n" + payload([skill("SQL", "Proficiency in Python 3 and SQL.")]) + "\n```"]))
    assert out.status == "ok"


def test_provider_error_is_a_failed_posting_but_budget_exhaustion_propagates():
    assert go(FakeLlm([LlmError("boom")])).status == "error"
    with pytest.raises(BudgetExhausted):
        go(FakeLlm([BudgetExhausted("daily")]))


def test_truncation_is_flagged_and_evidence_is_checked_against_what_was_sent():
    text = "Requirements\n- Python.\n" + "filler " * 50 + "\n- Experience with Docker."
    out = go(FakeLlm([payload([skill("Docker", "Experience with Docker.", cat="tool")])]), text=text, max_chars=60)
    assert out.truncated and out.mentions[0].reject_reason == "quote_not_in_text"


# ---------------- run orchestration with an in-memory store ----------------
class MemoryStore:
    def __init__(self):
        self.rows, self.mentions, self.runs = {}, [], []

    def done_ids(self, extractor, model, prompt_version):
        return {pid for (pid, e, m, v), r in self.rows.items()
                if (e, m, v) == (extractor, model, prompt_version) and r["status"] == "ok"}

    def save(self, run_id, extractor, model, prompt_version, row, mentions):
        self.rows[(row["posting_id"], extractor, model, prompt_version)] = row
        self.mentions += [(row["posting_id"], extractor, m) for m in mentions]

    def tokens_today(self, model):
        return 0

    def observed_tokens(self, model, prompt_version):
        return None

    def save_run(self, summary, config):
        self.runs.append((summary, config))


def postings(n):
    return [PostingInput(f"p{i}", "Data Scientist", TEXT, ["A"]) for i in range(n)]


OK = payload([skill("SQL", "Proficiency in Python 3 and SQL."), skill("Rust", "made up quote")])


def test_run_e2_summary_cost_with_cached_tokens_and_resume_skips_finished_postings():
    store, llm = MemoryStore(), FakeLlm([OK] * 3, tokens=(1000, 500), cached=800)
    price = {"input": 1.0, "output": 2.0, "cached_input_discount": 0.5}
    s = run_e2(store, llm, DICT, postings(3), "P", "e2_v1", price=price, progress=lambda m: None)
    assert (s.n_ok, s.n_failed, s.skills_total, s.skills_evidence_failed) == (3, 0, 6, 3)
    assert s.evidence_fail_rate == 0.5 and s.tokens_in == 3000 and s.tokens_out == 1500 and s.tokens_cached == 2400
    # uncached 600 @ $1 + cached 2400 @ $0.50 + output 1500 @ $2, per million
    assert s.cost_usd == pytest.approx((600 * 1.0 + 2400 * 0.5 + 1500 * 2.0) / 1e6)
    assert store.runs and store.runs[0][0] is s
    again = run_e2(store, FakeLlm([]), DICT, postings(3), "P", "e2_v1", progress=lambda m: None)
    assert again.n_already_done == 3 and again.n_ok == 0  # nothing re-sent


def test_failures_are_retried_next_run_and_budget_stop_is_clean():
    store = MemoryStore()
    s1 = run_e2(store, FakeLlm(["bad", "bad", OK]), DICT, postings(2), "P", "v", progress=lambda m: None)
    assert (s1.n_ok, s1.n_failed) == (1, 1)
    s2 = run_e2(store, FakeLlm([OK]), DICT, postings(2), "P", "v", progress=lambda m: None)
    assert s2.n_already_done == 1 and s2.n_ok == 1  # the failed one was retried, the good one skipped
    store3 = MemoryStore()
    s3 = run_e2(store3, FakeLlm([OK, BudgetExhausted("daily token budget 190000 reached")]), DICT, postings(4),
                "P", "v", progress=lambda m: None)
    assert s3.n_ok == 1 and s3.stopped_early and "190000" in s3.stopped_early
    assert len(store3.done_ids("e2", "fake-model", "v")) == 1  # progress is kept


def test_run_e0_is_versioned_by_dictionary_and_resumable():
    store = MemoryStore()
    s = run_e0(store, DICT, postings(2), progress=lambda m: None)
    assert s.n_ok == 2 and s.skills_total > 0 and s.prompt_version == f"e0_{DICT.digest}"
    assert run_e0(store, DICT, postings(2), progress=lambda m: None).n_already_done == 2


def test_estimate_run_heuristic_observed_and_free_tier_days():
    price = {"input": 0.075, "output": 0.30, "cached_input_discount": 0.5}
    est = estimate_run(postings(100), "x" * 3500, 12000, 190000, price)
    assert est["postings"] == 100 and est["tokens_out"] == 130000 and "heuristic" in est["basis"]
    assert est["tokens_total"] == est["tokens_in"] + est["tokens_out"]
    assert est["free_tier_days"] == -(-est["tokens_total"] // 190000)
    obs = estimate_run(postings(100), "x" * 3500, 12000, 190000, price, observed=(40, 2500.0, 1000.0))
    assert obs["tokens_in"] == 250000 and obs["tokens_out"] == 100000 and "observed on 40" in obs["basis"]
    assert obs["free_tier_days"] == 2
    few = estimate_run(postings(10), "p", 10, None, price, observed=(2, 9.0, 9.0))  # too few samples
    assert "heuristic" in few["basis"] and few["free_tier_days"] is None


def test_build_prompt_soft_skill_switch_changes_the_version_label(tmp_path):
    f = tmp_path / "e2_v9.txt"
    f.write_text("Intro\n{{SOFT_SKILLS_RULE}}Outro\n", encoding="utf-8")
    off, v_off = build_prompt(f, False)
    on, v_on = build_prompt(f, True)
    assert "Do NOT extract soft skills" in off and "{{" not in off and v_off == "e2_v9"
    assert "Also extract soft skills" in on and v_on == "e2_v9+soft" and v_off != v_on  # separate cache keys


def test_shipped_prompt_has_the_placeholder_and_the_short_quote_rule():
    from pathlib import Path
    text = (Path(__file__).parent.parent / "prompts" / "e2_v2.txt").read_text(encoding="utf-8")
    assert text.count("{{SOFT_SKILLS_RULE}}") == 1 and "never more than 120 characters" in text
    prompt, version = build_prompt(Path(__file__).parent.parent / "prompts" / "e2_v2.txt", False)
    assert version == "e2_v2" and "{{" not in prompt
