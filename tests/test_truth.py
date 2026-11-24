from pathlib import Path

import pytest

from jobskill.truth import TruthFileError, load_truth, validate_truth

FIX = Path(__file__).parent / "fixtures"


def test_valid_truth_file_loads_and_lowercases():
    entries = load_truth(FIX / "truth_ok.json")
    assert [e.canonical for e in entries] == ["python", "fhir", "aws"]
    assert [e.have for e in entries] == [2.0, 0.5, 0.0]


def test_bad_truth_file_reports_every_problem_at_once():
    with pytest.raises(TruthFileError) as exc:
        load_truth(FIX / "truth_bad.json")
    msg = "\n".join(exc.value.problems)
    assert "'azure': have=15" in msg                       # out-of-scale typo
    assert "'sas': have=0.5 but evidence is 'none'" in msg  # score without evidence
    assert "'python': not verified" in msg
    assert "duplicate" in msg                               # python / Python
    assert "'dbt': have='1'" in msg                         # string, not number
    assert "missing 'canonical'" in msg


def test_unverified_allowed_when_requested():
    data = {"skills": [{"canonical": "x", "have": 1, "evidence": "e", "verified": False}]}
    entries, problems = validate_truth(data, require_verified=False)
    assert problems == [] and len(entries) == 1


def test_structure_errors():
    assert validate_truth([], True)[1]
    assert validate_truth({"skills": "no"}, True)[1]
    assert validate_truth({"skills": [{"canonical": "x", "have": True, "evidence": "e", "verified": True}]}, True)[1]


def test_zero_with_none_evidence_is_fine():
    data = {"skills": [{"canonical": "aws", "have": 0, "evidence": "none", "verified": True}]}
    assert validate_truth(data, True)[1] == []
