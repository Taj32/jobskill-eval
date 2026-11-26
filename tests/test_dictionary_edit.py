import csv

import pytest
import yaml

from jobskill.extract.dictionary_edit import apply_alias_csv
from jobskill.extract.normalize import Dictionary, DictionaryError, Entry

YAML = """# header line kept
# second header line
skills:
- {c: python, cat: language, a: [python3]}
- {c: aws, cat: cloud, a: [amazon web services]}
- {c: sagemaker, cat: cloud, p: aws}
"""


def write(tmp_path, rows):
    y = tmp_path / "skills.yaml"
    y.write_text(YAML, encoding="utf-8")
    c = tmp_path / "u.csv"
    with open(c, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["surface", "postings", "mentions", "llm_canonical_guess", "category", "example_quote", "add_to_dictionary_as"])
        for r in rows:
            w.writerow(r)
    return y, c


def test_adds_aliases_creates_skills_skips_blanks_and_keeps_the_header(tmp_path):
    y, c = write(tmp_path, [
        ["py", 5, 9, "py", "language", "", "python"],               # new alias of an existing skill
        ["cuda", 4, 6, "cuda", "tool", "", "cuda"],                 # new skill (surface == name: no alias)
        ["ray serve", 3, 3, "ray", "library", "", "ray"],           # new skill with an alias, given category
        ["noise", 1, 1, "noise", "tool", "", ""],                   # blank: ignored
        ["PYTHON3", 1, 1, "x", "tool", "", "Python"],               # case-insensitive target, alias already known
    ])
    res = apply_alias_csv(c, y)
    assert res["aliases_added"] == [("py", "python")] and res["created"] == ["cuda", "ray"]
    assert res["skipped_blank"] == 1 and res["total_skills"] == 5
    text = y.read_text(encoding="utf-8")
    assert text.startswith("# header line kept\n# second header line\n")
    d = Dictionary([Entry(r["c"], r["cat"], list(r.get("a") or []), r.get("p")) for r in yaml.safe_load(text)["skills"]])
    assert d.normalize("py") == "python" and d.normalize("ray serve") == "ray" and d.normalize("CUDA") == "cuda"


def test_conflict_writes_nothing_and_lists_the_problem(tmp_path):
    y, c = write(tmp_path, [["amazon web services", 3, 3, "x", "cloud", "", "sagemaker"]])  # alias owned by aws
    before = y.read_text(encoding="utf-8")
    with pytest.raises(DictionaryError) as exc:
        apply_alias_csv(c, y)
    assert "claimed by both" in str(exc.value)
    assert y.read_text(encoding="utf-8") == before


def test_dry_run_changes_nothing(tmp_path):
    y, c = write(tmp_path, [["py", 5, 9, "py", "language", "", "python"]])
    before = y.read_text(encoding="utf-8")
    res = apply_alias_csv(c, y, dry_run=True)
    assert res["aliases_added"] == [("py", "python")] and y.read_text(encoding="utf-8") == before


def test_invalid_category_falls_back_to_tool(tmp_path):
    y, c = write(tmp_path, [["frobnicator", 2, 2, "f", "nonsense", "", "frobnicator"]])
    apply_alias_csv(c, y)
    assert {r["c"]: r["cat"] for r in yaml.safe_load(y.read_text(encoding="utf-8"))["skills"]}["frobnicator"] == "tool"


def test_remove_alias_undoes_a_wrong_mapping_keeps_header_and_other_entries(tmp_path):
    from jobskill.extract.dictionary_edit import remove_alias
    y = tmp_path / "skills.yaml"
    y.write_text(YAML, encoding="utf-8")
    canon, alias = remove_alias(y, "Amazon-Web Services", dry_run=True)       # matched like the dictionary matches
    assert (canon, alias) == ("aws", "amazon web services")
    assert "amazon web services" in y.read_text(encoding="utf-8")             # dry run changes nothing
    assert remove_alias(y, "python3") == ("python", "python3")
    text = y.read_text(encoding="utf-8")
    assert text.startswith("# header line kept\n# second header line\n") and "python3" not in text
    d = Dictionary.load(y)
    assert d.normalize("python3") == "python"                  # still resolves via the version-suffix rule, not the alias
    assert d.normalize("python") == "python" and d.normalize("amazon web services") == "aws"
    remove_alias(y, "amazon web services")
    assert Dictionary.load(y).normalize("amazon web services") is None and Dictionary.load(y).normalize("aws") == "aws"
    with pytest.raises(KeyError):
        remove_alias(y, "python")                                              # the canonical name is not an alias
    with pytest.raises(KeyError):
        remove_alias(y, "never heard of it")


def test_apply_alias_csv_refuses_junk_aliases_made_only_of_generic_words(tmp_path):
    y, c = write(tmp_path, [["programming language", 5, 5, "", "", "", "python"],
                            ["software tools", 3, 3, "", "", "", "newskill"],
                            ["python programming", 9, 9, "", "", "", "python"]])
    res = apply_alias_csv(c, y)
    assert res["aliases_added"] == [("python programming", "python")] and res["created"] == []
    assert res["rejected_junk"] == [("programming language", "python"), ("software tools", "newskill")]
    assert "programming language" not in y.read_text(encoding="utf-8")


def test_junk_aliases_and_dictionary_diff_find_what_a_bad_run_added(tmp_path):
    from jobskill.extract.dictionary_edit import diff_dictionaries, junk_aliases
    seed = tmp_path / "seed.yaml"
    seed.write_text("skills:\n- {c: go, cat: language, cs: true, a: [Golang, Go programming language]}\n"
                    "- {c: aws, cat: cloud, a: [amazon web services]}\n- {c: sql, cat: language}\n", encoding="utf-8")
    live = tmp_path / "live.yaml"
    live.write_text("skills:\n- {c: go, cat: language, cs: true, a: [Golang, Go programming language, programming language]}\n"
                    "- {c: aws, cat: cloud, a: [amazon web services, aws cloud platform, software tools]}\n"
                    "- {c: sql, cat: language, a: [structured query language]}\n- {c: dbt, cat: tool}\n", encoding="utf-8")
    assert junk_aliases(Dictionary.load(live)) == [("programming language", "go"), ("software tools", "aws")]
    d = diff_dictionaries(seed, live)
    assert d["aliases_added"] == [("aws", "aws cloud platform"), ("aws", "software tools"), ("go", "programming language"),
                                  ("sql", "structured query language")]
    assert d["skills_added"] == ["dbt"] and d["skills_removed"] == [] and d["aliases_removed"] == []
    assert d["suspicious"] == {("go", "programming language"): "only generic words",
                               ("aws", "software tools"): "only generic words"}
    # a legitimate alias that merely shares words with a sibling is not flagged as a sub-phrase unless it is contiguous
    assert ("sql", "structured query language") not in d["suspicious"]
    reverse = diff_dictionaries(live, seed)
    assert ("go", "programming language") in reverse["aliases_removed"] and reverse["skills_removed"] == ["dbt"]


def test_diff_flags_a_non_generic_sub_phrase_of_a_sibling_alias(tmp_path):
    from jobskill.extract.dictionary_edit import diff_dictionaries
    a, b = tmp_path / "a.yaml", tmp_path / "b.yaml"
    a.write_text("skills:\n- {c: sagemaker, cat: cloud, a: [amazon sagemaker studio]}\n", encoding="utf-8")
    b.write_text("skills:\n- {c: sagemaker, cat: cloud, a: [amazon sagemaker studio, sagemaker studio]}\n", encoding="utf-8")
    assert diff_dictionaries(a, b)["suspicious"] == {("sagemaker", "sagemaker studio"): "a sub-phrase of another alias of the same skill"}


def test_the_live_dictionary_has_no_junk_aliases():
    """Reads the live, user-edited file: fails (and says what to remove) if a generic-word alias crept in."""
    from jobskill.config import ROOT
    from jobskill.extract.dictionary_edit import junk_aliases
    junk = junk_aliases(Dictionary.load(ROOT / "config" / "skills.yaml"))
    assert not junk, f'generic-word aliases in config/skills.yaml (run `remove-alias "<alias>"` for each): {junk}'
