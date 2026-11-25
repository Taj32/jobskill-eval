from jobskill.extract.audit import classify, closest_span, diagnose, summarize
from jobskill.extract.evidence import normalize_for_match

TEXT = ("Requirements\n- 3+ years of experience building backend services in Python and Go.\n"
        "- Familiarity with Kubernetes and Terraform is a plus.\nWe offer great benefits and snacks.")
TN = normalize_for_match(TEXT)


def test_closest_span_exact_near_and_unrelated():
    sim, span = closest_span(normalize_for_match("backend services in Python and Go"), TN)
    assert sim == 1.0
    near, span2 = closest_span(normalize_for_match("backend service in Python & Go"), TN)  # tiny edits
    assert 0.85 <= near < 1.0 and "backend services" in span2
    far, _ = closest_span(normalize_for_match("quantum chromodynamics lattice simulation"), TN)
    assert far < 0.6
    assert closest_span("", TN) == (0.0, "") and closest_span("x", "") == (0.0, "")


def test_classify_thresholds_and_other_reasons():
    assert classify("quote_not_in_text", 0.95) == "near_miss"
    assert classify("quote_not_in_text", 0.80) == "paraphrase"
    assert classify("quote_not_in_text", 0.40) == "fabricated"
    assert classify("surface_not_in_quote", None) == "surface_missing"
    assert classify("quote_too_long", None) == "too_long" and classify("empty_quote", None) == "empty"


def test_diagnose_end_to_end_and_summary():
    rej = [
        {"posting_id": "p1", "surface": "Python", "evidence_quote": "building backend service in Python and Go",
         "reject_reason": "quote_not_in_text"},
        {"posting_id": "p1", "surface": "Rust", "evidence_quote": "Strong Rust and WebAssembly skills", "reject_reason": "quote_not_in_text"},
        {"posting_id": "p1", "surface": "Go", "evidence_quote": "Python and Go", "reject_reason": "surface_not_in_quote"},
        {"posting_id": "missing", "surface": "X", "evidence_quote": "text of a posting we do not have", "reject_reason": "quote_not_in_text"},
    ]
    d = diagnose(rej, {"p1": TEXT})
    assert [x.category for x in d] == ["near_miss", "fabricated", "surface_missing", "fabricated"]
    assert d[0].similarity >= 0.9 and "python" in d[0].closest and d[2].similarity is None
    assert summarize(d) == {"near_miss": 1, "fabricated": 2, "surface_missing": 1}
