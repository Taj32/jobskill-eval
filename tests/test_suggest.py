import csv

from jobskill.config import ROOT
from jobskill.extract.dictionary_edit import apply_alias_csv
from jobskill.extract.normalize import Dictionary
from jobskill.extract.suggest import suggest_canonical

DICT = Dictionary.load(ROOT / "config" / "skills.yaml")


def test_generic_filler_words_around_a_known_skill_are_suggested():
    for surface, canon in {"python programming": "python", "SQL server knowledge": "sql server",
                           "experience with kubernetes": "kubernetes", "react framework": "react",
                           "aws cloud services": "aws", "docker tooling": "docker"}.items():
        assert suggest_canonical(surface, DICT) == canon, surface


def test_non_generic_remainders_and_ambiguous_phrases_get_no_suggestion():
    for surface in ["kubernetes clusters at scale", "tensorflow lite", "go to market", "c suite relationships",
                    "Frobnicator", "", "   "]:
        assert suggest_canonical(surface, DICT) == "", surface


def test_near_typos_are_suggested_but_distant_strings_are_not():
    assert suggest_canonical("postgress", DICT) == "postgresql"
    assert suggest_canonical("kubernets", DICT) == "kubernetes"
    assert suggest_canonical("quantum lattice", DICT) == ""


def test_apply_alias_csv_accept_suggestions_fills_only_blank_rows(tmp_path):
    y = tmp_path / "skills.yaml"
    y.write_text("skills:\n- {c: python, cat: language}\n- {c: sql, cat: language}\n", encoding="utf-8")
    c = tmp_path / "u.csv"
    with open(c, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["surface", "postings", "mentions", "llm_canonical_guess", "category", "example_quote", "suggested", "add_to_dictionary_as"])
        w.writerow(["python programming", 5, 9, "", "language", "", "python", ""])       # suggestion accepted
        w.writerow(["sql dialects", 3, 3, "", "language", "", "python", "sql"])           # explicit choice wins
        w.writerow(["noise", 1, 1, "", "tool", "", "", ""])                               # nothing: skipped
    off = apply_alias_csv(c, y, dry_run=True)
    assert off["aliases_added"] == [("sql dialects", "sql")] and off["from_suggestions"] == 0
    on = apply_alias_csv(c, y, accept_suggestions=True)
    assert sorted(on["aliases_added"]) == [("python programming", "python"), ("sql dialects", "sql")]
    assert on["from_suggestions"] == 1 and on["skipped_blank"] == 1
