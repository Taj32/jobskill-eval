from jobskill.config import ROOT
from jobskill.extract.normalize import Dictionary
from jobskill.extract.resolve import resolve_mentions

DICT = Dictionary.load(ROOT / "tests" / "fixtures" / "skills_seed.yaml")


def row(pid, surface, guess="", canonical=None, req="required", cat="tool", quote="q"):
    return {"posting_id": pid, "surface": surface, "canonical_guess": guess, "canonical": canonical,
            "requirement": req, "category": cat, "evidence_quote": quote}


def test_resolution_order_compounds_and_unmatched_ranking():
    rows = [
        row("p1", "Python 3"),                                   # direct
        row("p1", "C/C++"),                                      # compound -> two skills
        row("p2", "weird phrase", guess="pytorch"),              # surface unknown, guess resolves
        row("p2", "FooDB", guess="foodb", cat="data_infra", quote="uses FooDB daily"),
        row("p3", "FooDB", guess="foodb"),
        row("p3", "foodb", guess="foodb"),                       # same surface, other case: counted together
        row("p3", "BarTool", guess="bartool"),
    ]
    resolved, unmatched = resolve_mentions(rows, DICT)
    assert sorted((r["posting_id"], r["canonical"]) for r in resolved) == [
        ("p1", "c"), ("p1", "c++"), ("p1", "python"), ("p2", "pytorch")]
    assert [u.surface for u in unmatched] == ["foodb", "bartool"]          # ranked by distinct postings
    foo = unmatched[0]
    assert (len(foo.postings), foo.mentions, foo.category, foo.example) == (2, 3, "data_infra", "uses FooDB daily")


def test_editing_the_dictionary_changes_resolution_without_any_stored_canonical():
    from jobskill.extract.normalize import Entry
    rows = [row("p1", "FooDB", guess="foodb", canonical="foodb")]       # stale stored canonical is ignored for e2
    assert resolve_mentions(rows, DICT)[0] == []
    bigger = Dictionary([Entry("foodb", "data_infra", ["foodb"])])
    assert [r["canonical"] for r in resolve_mentions(rows, bigger)[0]] == ["foodb"]


def test_e0_falls_back_to_its_stored_canonical_but_e2_does_not():
    rows = [row("p1", "zzz alias", canonical="python")]
    assert [r["canonical"] for r in resolve_mentions(rows, DICT, "e0")[0]] == ["python"]
    assert resolve_mentions(rows, DICT, "e2")[0] == []
