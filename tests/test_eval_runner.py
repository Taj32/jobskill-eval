import pytest

from jobskill.config import ROOT
from jobskill.eval.audit import (VERDICTS, audit_rows, read_audit, sample_false_positives, summarize_audit,
                                 write_audit)
from jobskill.eval.report import f3, render_summary, with_ci
from jobskill.eval.runner import build_result, cost_latency
from jobskill.extract.normalize import Dictionary
from jobskill.extract.run import PostingInput, run_e2
from jobskill.llm.client import LlmResult

PRICE = {"input": 1.0, "output": 2.0, "cached_input_discount": 0.5}
CAT = lambda s: "language" if s in ("python", "sql") else "unmapped"  # noqa: E731


# ---------------- cost / latency ----------------
def test_cost_latency_from_usage_uses_cached_discount_and_per_1000_scaling():
    usage = {"n": 10, "prompt_tokens": 20000, "cached_tokens": 8000, "completion_tokens": 5000, "latency_s": 100.0}
    cl = cost_latency(usage, PRICE)
    assert cl["latency_s_per_1000"] == pytest.approx(10000.0)                      # 10 s each -> 10,000 s per 1,000
    # (12000 uncached * 1 + 8000 cached * 0.5 + 5000 out * 2) / 1e6 = 0.026 for 10 postings -> 2.6 per 1,000
    assert cl["hosted_equivalent_usd_per_1000"] == pytest.approx(2.6)
    assert cl["tokens_in_per_posting"] == 2000 and cl["tokens_out_per_posting"] == 500


def test_cost_latency_for_the_keyword_baseline_and_when_nothing_is_known():
    e0 = cost_latency(None, PRICE, runtime_s=0.5, n=40)
    assert e0["latency_s_per_1000"] == pytest.approx(12.5) and e0["hosted_equivalent_usd_per_1000"] == 0.0
    assert cost_latency(None, PRICE)["latency_s_per_1000"] is None


def test_build_result_shape():
    gold = {"p1": {"python": "required", "sql": "required"}, "p2": {"python": "required"}}
    pred = {"p1": {"python": "required", "docker": "required"}, "p2": {"python": "required"}}
    r = build_result("e2", "m / v", gold, pred, CAT, (3, 40), {"n": 2, "prompt_tokens": 100, "cached_tokens": 0,
                     "completion_tokens": 50, "latency_s": 4.0}, PRICE, {"n": 50, "seed": 1})
    assert r["metrics"]["tp"] == 2 and r["metrics"]["fp"] == 1 and r["metrics"]["fn"] == 1
    assert r["evidence"] == {"failed": 3, "total": 40, "rate": 0.075} and r["version"] == "m / v"
    assert r["errors"]["most_missed"] == [("sql", 1)] and r["cost_latency"]["n"] == 2
    assert build_result("e0", "k", gold, pred, CAT, None, None, PRICE, {"n": 0, "seed": 1}, runtime_s=1.0)["evidence"] is None


# ---------------- report ----------------
def test_formatters():
    assert f3(None) == "n/a" and f3(0.51234) == "0.512"
    assert with_ci(0.5, (0.4, 0.6)) == "0.500 (0.40-0.60)" and with_ci(0.5, None) == "0.500" and with_ci(None, (0, 1)) == "n/a"


def test_render_summary_contains_the_sections_numbers_and_the_test_usage_record():
    gold = {"p1": {"python": "required", "sql": "required"}, "p2": {"python": "required"}}
    res = {"e0": build_result("e0", "keyword", gold, {"p1": {"python": "required"}}, CAT, None, None, PRICE, {"n": 30, "seed": 1}, 0.2),
           "e2": build_result("e2", "m / v", gold, gold, CAT, (1, 20), {"n": 2, "prompt_tokens": 10, "cached_tokens": 0,
                              "completion_tokens": 5, "latency_s": 1.0}, PRICE, {"n": 30, "seed": 1})}
    sens = {"e2": {"spearman": 0.9, "spearman_ci95": (0.7, 1.0), "jaccard_top_n": 0.8, "jaccard_ci95": (0.6, 0.9),
                   "entering": ["rust"], "exiting": []}}
    md = render_summary("test", 2, 3, 0.9, res, sens, [("e3", "m", "v1", 1, "2026-12-01"), ("e3", "m", "v2", 1, "2026-12-02")],
                        None, ["small n"])
    for needle in ("# Evaluation summary: test split", "| E0 |", "| E2 |", "n/a (by construction)", "0.050",
                   "F1 by category", "most missed: sql (1)", "Spearman rho", "rust", "not done yet",
                   "2 configuration(s) evaluated on test", "used for selection", "- small n"):
        assert needle in md, needle
    dev = render_summary("dev", 2, 3, None, res, {}, [], {"judged": 4, "sampled": 5, "counts": {"truly_absent": 2, "gold_miss": 2},
                         "estimated_true_hallucination_rate_of_fp": 0.5, "estimated_adjusted_precision": 0.9}, [])
    assert "dev split (used for tuning" in dev and "4 of 5 sampled false positives judged" in dev and "not computed" in dev


# ---------------- audit ----------------
def test_audit_sampling_rows_roundtrip_and_summary(tmp_path):
    fps = [(f"p{i}", "python") for i in range(50)]
    a, b = sample_false_positives(fps, 30, 11), sample_false_positives(fps, 30, 11)
    assert a == b and len(a) == 30 and a == sorted(a) and sample_false_positives(fps[:5], 30, 1) == sorted(fps[:5])
    pred = {"p1": {"python": "required", "new:zorb": "preferred"}}
    meta = {"p1": {"python": {"surface": "Python", "quote": "We use Python daily."}}}
    rows = audit_rows([("p1", "python"), ("p1", "new:zorb")], pred, meta, {"p1": "We use Python daily.\nNo other tools."}, {"p1": "A"})
    assert rows[0]["closest_in_posting"] == "We use Python daily." and rows[0]["track"] == "A"
    assert rows[1]["closest_in_posting"] == "(not found)" and rows[1]["verdict"] == ""
    path = tmp_path / "audit.csv"
    write_audit(path, rows)
    assert read_audit(path) == rows
    summ = summarize_audit(rows, 10, 5)
    assert summ["sampled"] == 2 and summ["judged"] == 0 and summ["unjudged"] == 2 and "shares" not in summ
    rows[0]["verdict"], rows[1]["verdict"] = "gold_miss", "truly_absent"
    full = summarize_audit(rows, 10, 5)
    assert full["counts"] == {"gold_miss": 1, "truly_absent": 1} and full["judged"] == 2
    assert full["estimated_adjusted_precision"] == pytest.approx((10 + 5 * 0.5) / 15)
    assert full["estimated_hallucination_rate_of_all_predictions"] == pytest.approx(5 * 0.5 / 15)
    rows[0]["verdict"] = "nonsense"
    assert summarize_audit(rows, 10, 5)["invalid_verdicts"] == ["nonsense"] and set(VERDICTS) == {
        "truly_absent", "gold_miss", "normalization_error", "not_a_skill"}


# ---------------- E3 through the generic run loop ----------------
DICT = Dictionary.load(ROOT / "tests" / "fixtures" / "skills_seed.yaml")
TEXT = "Requirements\n- Proficiency in Python and SQL.\n"
ANSWER = ('{"title_normalized": "x", "seniority": "entry", "min_yoe": null, "max_yoe": null, "degree_req": "none", '
          '"sponsorship_note": null, "skills": [{"surface": "Python", "canonical_guess": "python", "category": "language", '
          '"requirement": "required", "evidence_quote": "Proficiency in Python and SQL."}]}')


class FewShotLlm:
    model = "fake"

    def __init__(self):
        self.calls = []

    def complete_json(self, system, user, schema, schema_name, examples=None):
        self.calls.append(examples)
        return LlmResult(ANSWER, 10, 5, "fake", 0.1, True)


class Mem:
    def __init__(self):
        self.rows, self.runs = {}, []

    def done_ids(self, extractor, model, pv):
        return {k[0] for k, r in self.rows.items() if k[1:] == (extractor, model, pv) and r["status"] == "ok"}

    def save(self, run_id, extractor, model, pv, row, mentions):
        self.rows[(row["posting_id"], extractor, model, pv)] = row

    def tokens_today(self, model):
        return 0

    def observed_tokens(self, model, pv):
        return None

    def save_run(self, summary, config):
        self.runs.append(summary)


def test_run_e2_as_e3_passes_per_posting_examples_stores_under_e3_and_records_the_split():
    store, llm = Mem(), FewShotLlm()
    seen = []

    def examples_fn(p):
        seen.append(p.posting_id)
        return [(f"user for {p.posting_id}", "assistant answer")]

    posts = [PostingInput("p1", "T", TEXT), PostingInput("p2", "T", TEXT)]
    s = run_e2(store, llm, DICT, posts, "PROMPT", "e2_v2+e3_v1+k3+tfidf", extractor="e3", examples_fn=examples_fn,
               split="test", progress=lambda m: None)
    assert (s.extractor, s.split, s.n_ok) == ("e3", "test", 2) and seen == ["p1", "p2"]
    assert llm.calls == [[("user for p1", "assistant answer")], [("user for p2", "assistant answer")]]
    assert set(k[1] for k in store.rows) == {"e3"} and store.done_ids("e3", "fake", "e2_v2+e3_v1+k3+tfidf") == {"p1", "p2"}
    assert store.done_ids("e2", "fake", "e2_v2+e3_v1+k3+tfidf") == set()               # E2 and E3 never collide
    again = run_e2(store, llm, DICT, posts, "PROMPT", "e2_v2+e3_v1+k3+tfidf", extractor="e3", progress=lambda m: None)
    assert again.n_already_done == 2 and len(llm.calls) == 2                            # resumable


def test_report_shows_closed_vocabulary_confusion_and_empty_postings():
    from jobskill.eval.data import closed_view
    from jobskill.eval.metrics import evaluate, requirement_confusion
    gold = {"p1": {"python": "required", "sql": "required", "new:zorb": "required"}, "p2": {"python": "preferred"}}
    pred = {"p1": {"python": "preferred"}, "p2": {}}
    r = build_result("e3", "m / v", gold, pred, CAT, (0, 5), None, PRICE, {"n": 20, "seed": 1})
    r["closed"] = evaluate(closed_view(gold), closed_view(pred), CAT, 20, 1)
    r["empty_postings"] = ["p2"]
    r["req_confusion"] = requirement_confusion(gold, pred)
    md = render_summary("dev", 2, 4, 0.75, {"e3": r}, {}, [], None, [])
    for needle in ("## Closed vocabulary", "| E3 | 3 |", "excludes `unmapped`", "## Requirement confusion",
                   "gold required -> preferred 1", "ZERO predicted skills", "E3: p2"):
        assert needle in md, needle
    without = render_summary("dev", 2, 4, 0.75, {"e3": build_result("e3", "v", gold, pred, CAT, None, None, PRICE, {"n": 0, "seed": 1})},
                             {}, [], None, [])
    assert "## Closed vocabulary" not in without and "ZERO predicted skills" not in without


# ---------------- version picking ----------------
VERSIONS = [("m", "e2_v2+e3_v2+k3+ollama", 20), ("m", "e2_v2+e3_v1+k3+ollama", 20), ("m", "old", 12)]


def test_pick_version_prefers_the_configured_label_over_newer_experiments_and_honours_overrides():
    from jobskill.eval.runner import pick_version
    assert pick_version(VERSIONS) == VERSIONS[0]                                      # default: best coverage, newest first
    assert pick_version(VERSIONS, prefer="+e3_v1+") == ("m", "e2_v2+e3_v1+k3+ollama", 20)
    assert pick_version(VERSIONS, prefer="+e3_v9+") == VERSIONS[0]                    # no match: falls back
    assert pick_version(VERSIONS, override="m|old", prefer="+e3_v1+") == ("m", "old", 12)
    assert pick_version(VERSIONS, override="m|nope") is None and pick_version([]) is None


# ---------------- prompt wording is tied to its label ----------------
def test_fewshot_note_v1_is_exactly_the_original_wording_and_unknown_labels_fail_loudly():
    import pytest
    from jobskill.eval.fewshot import FEWSHOT_NOTES, fewshot_note
    assert fewshot_note("e3_v1") == ("\n\nWorked examples follow as earlier conversation turns; a human labeled them. "
                                     "Apply the same labeling conventions to the final posting.")
    assert fewshot_note("e3_v2").startswith(fewshot_note("e3_v1")) and fewshot_note("e3_v2") != fewshot_note("e3_v1")
    assert set(FEWSHOT_NOTES) == {"e3_v1", "e3_v2"}
    with pytest.raises(KeyError):
        fewshot_note("e3_v9")


def test_shipped_eval_config_selects_a_known_prompt_label():
    import yaml
    from jobskill.eval.fewshot import FEWSHOT_NOTES
    cfg = yaml.safe_load((ROOT / "config" / "eval.yaml").read_text(encoding="utf-8"))
    assert cfg["e3"]["prompt_label"] in FEWSHOT_NOTES


def test_refresh_keeps_typed_verdicts_and_the_summary_counts_all_four_kinds():
    from jobskill.eval.audit import merge_existing
    old = [{"posting_id": "p1", "skill": "python", "verdict": "gold_miss", "notes": "named in the quote"},
           {"posting_id": "p1", "skill": "sql", "verdict": "", "notes": ""}]
    fresh = [{"posting_id": "p1", "skill": "python", "evidence_quote": "NEW", "verdict": "", "notes": ""},
             {"posting_id": "p1", "skill": "sql", "evidence_quote": "NEW", "verdict": "", "notes": ""},
             {"posting_id": "p2", "skill": "aws", "evidence_quote": "NEW", "verdict": "", "notes": ""}]
    rows, kept = merge_existing(fresh, old)
    assert kept == 1 and rows[0]["verdict"] == "gold_miss" and rows[0]["evidence_quote"] == "NEW"
    assert rows[1]["verdict"] == "" and rows[2]["verdict"] == ""
    four = [{"verdict": v} for v in ["gold_miss"] * 6 + ["normalization_error"] * 2 + ["not_a_skill"] * 1 + ["truly_absent"] * 1]
    res = summarize_audit(four, 90, 10)
    assert res["counts"] == {"gold_miss": 6, "normalization_error": 2, "not_a_skill": 1, "truly_absent": 1}
    assert res["estimated_true_hallucination_rate_of_fp"] == 0.1
    assert res["estimated_adjusted_precision"] == pytest.approx((90 + 10 * 0.8) / 100)    # gold + wording misses are supported
    assert res["estimated_hallucination_rate_of_all_predictions"] == pytest.approx(10 * 0.1 / 100)
