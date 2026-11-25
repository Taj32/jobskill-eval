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
