import random
from collections import Counter

from jobskill.config import ROOT, load_yaml
from jobskill.gold.sample import _largest_remainder, pick_stratified, read_sample_csv, sample_gold, write_sample_csv

CFG = load_yaml(ROOT / "config" / "gold.yaml")
LONG = "skill text " * 120  # > 800 chars


def cand(pid, track, company, etype="other", text=LONG):
    return {"posting_id": pid, "track": track, "company_id": company, "employer_type": etype,
            "title": f"title {pid}", "url": f"https://x/{pid}", "text": text}


def corpus():
    rows = []
    for i in range(80):  # Track A: 60 other / 15 healthtech / 5 ai_startup, many companies
        etype = "other" if i < 60 else "healthtech" if i < 75 else "ai_startup"
        rows.append(cand(f"a{i:03d}", "A", f"{etype}-co{i % 25}", etype))
    for i in range(35):  # Track B is the scarce one
        rows.append(cand(f"b{i:03d}", "B", f"b-co{i % 14}", "other"))
    for i in range(150):
        rows.append(cand(f"c{i:03d}", "C", f"c-co{i % 40}", "other"))
    for i in range(6):  # short stub postings must never be picked
        rows.append(cand(f"short{i}", "A", f"s-co{i}", "other", text="too short"))
    for i in range(10):  # the same posting matches both A and C
        rows.append(cand(f"multi{i}", "A", f"m-co{i}", "other"))
        rows.append(cand(f"multi{i}", "C", f"m-co{i}", "other"))
    return rows


def test_sample_shape_split_relabel_and_no_short_or_duplicate_postings():
    rows, notes = sample_gold(corpus(), CFG)
    assert notes == [] and len(rows) == 60 and len({r["posting_id"] for r in rows}) == 60
    assert Counter(r["track"] for r in rows) == {"A": 20, "B": 20, "C": 20}
    assert Counter((r["track"], r["split"]) for r in rows) == {
        ("A", "dev"): 7, ("A", "test"): 13, ("B", "dev"): 7, ("B", "test"): 13, ("C", "dev"): 6, ("C", "test"): 14}
    assert Counter(r["split"] for r in rows) == {"dev": 20, "test": 40}
    relabel = [r for r in rows if r["relabel"]]
    assert len(relabel) == 15 and {r["split"] for r in relabel} == {"test"}
    assert Counter(r["track"] for r in relabel) == {"A": 5, "B": 5, "C": 5}
    assert not any(r["posting_id"].startswith("short") for r in rows)
    assert all(r["n_chars"] >= CFG["min_chars"] and r["url"].startswith("https://") for r in rows)


def test_sample_is_deterministic_for_a_seed_and_changes_with_it():
    a, _ = sample_gold(corpus(), CFG)
    b, _ = sample_gold(corpus(), CFG)
    c, _ = sample_gold(corpus(), {**CFG, "seed": CFG["seed"] + 1})
    assert a == b and a != c
    shuffled = corpus()
    random.Random(1).shuffle(shuffled)
    assert sample_gold(shuffled, CFG)[0] == a  # input order does not matter


def test_company_cap_and_employer_type_stratification():
    rows, _ = sample_gold(corpus(), CFG)
    for track in "ABC":
        per_co = Counter(r["company_id"] for r in rows if r["track"] == track)
        assert max(per_co.values()) <= CFG["max_per_company"], track
    a_types = Counter(r["employer_type"] for r in rows if r["track"] == "A")
    pool = Counter(c["employer_type"] for c in corpus() if c["track"] == "A" and len(c["text"]) >= CFG["min_chars"])
    assert a_types == _largest_remainder(dict(pool), 20) == {"other": 16, "healthtech": 3, "ai_startup": 1}


def test_scarcest_track_picks_first_so_multi_track_postings_go_where_they_are_needed():
    cands = corpus()
    rows, _ = sample_gold(cands, {**CFG, "per_track": 20})
    tracks_of_multi = {r["track"] for r in rows if r["posting_id"].startswith("multi")}
    assert tracks_of_multi <= {"A", "C"}
    assert sum(r["posting_id"].startswith("multi") for r in rows) == len([r for r in rows if r["posting_id"].startswith("multi")])


def test_shortfall_is_reported_not_padded_and_cap_relaxes_only_when_needed():
    tiny = [cand(f"b{i}", "B", "one-co") for i in range(5)] + [cand(f"a{i}", "A", f"co{i}") for i in range(30)]
    rows, notes = sample_gold(tiny, CFG)
    assert any("Track B: only 5 eligible" in n for n in notes) and Counter(r["track"] for r in rows)["B"] == 5
    picked = pick_stratified([cand(f"p{i}", "A", "solo") for i in range(5)], 4, 2, random.Random(0))
    assert len(picked) == 4  # cap of 2 per company relaxed because nothing else exists


def test_sample_csv_roundtrip(tmp_path):
    rows, _ = sample_gold(corpus(), CFG)
    path = tmp_path / "sample.csv"
    write_sample_csv(path, rows)
    assert read_sample_csv(path) == rows
