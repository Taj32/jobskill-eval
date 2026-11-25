import pytest

from jobskill.manual import ManualFileError, load_manual_dir, parse_manual_text, to_raw_posting

BODY = "Responsibilities include building dashboards and reporting. " * 6
GOOD = f"""---
company: Mass General Brigham
title: Data Analyst I
location: Boston, MA
url: https://careers.example.org/job/1
date_seen: 2026-11-20
employer_type: health_system
track: B
---
{BODY}
"""


def test_good_file_parses_and_builds_stable_raw_posting():
    fm, body, problems = parse_manual_text(GOOD)
    assert problems == [] and fm["track"] == "B" and body.startswith("Responsibilities")
    p1, p2 = to_raw_posting(fm, body), to_raw_posting(fm, body)
    assert p1.posting_id == p2.posting_id and p1.posting_id.startswith("manual:mass-general-brigham:")
    assert p1.posted_at == "2026-11-20" and p1.description_plain == body and p1.description_html is None
    assert p1.ats == "manual" and p1.extras["track"] == "B"


def test_html_format_goes_to_description_html():
    fm, body, probs = parse_manual_text(GOOD.replace("track: B", "track: B\nformat: html"))
    assert probs == [] and to_raw_posting(fm, body).description_html == body


def test_every_problem_is_reported():
    bad = "---\ncompany: X\ntitle: T\nemployer_type: nope\ntrack: Z\ndate_seen: yesterday\n---\nshort"
    _, _, problems = parse_manual_text(bad)
    joined = "; ".join(problems)
    for needle in ("missing 'location'", "missing 'url'", "employer_type 'nope'", "track must be",
                   "date_seen 'yesterday'", "only 5 chars"):
        assert needle in joined, needle


def test_structure_errors():
    assert parse_manual_text("no front matter here")[2]
    assert parse_manual_text("---\ncompany: X\nno closing")[2]
    assert parse_manual_text("---\n: : :\n---\nbody")[2]
    assert parse_manual_text("---\n- a list\n---\nbody")[2]


def test_load_dir_skips_template_flags_all_bad_files_and_duplicate_urls(tmp_path):
    (tmp_path / "_TEMPLATE.md").write_text("garbage", encoding="utf-8")
    (tmp_path / "a.md").write_text(GOOD, encoding="utf-8")
    items = load_manual_dir(tmp_path)
    assert len(items) == 1
    (tmp_path / "b.md").write_text(GOOD, encoding="utf-8")  # same url
    (tmp_path / "c.md").write_text("nope", encoding="utf-8")
    with pytest.raises(ManualFileError) as exc:
        load_manual_dir(tmp_path)
    assert "b.md" in exc.value.problems and "c.md" in exc.value.problems
    assert "duplicate url" in exc.value.problems["b.md"][0]
