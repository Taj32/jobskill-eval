from jobskill.companies import is_discovered, load_discovered, save_discovered
from jobskill.models import Company, SeedEntry
from jobskill.seeds.discover import discover_boards


def seed(company, url, active=True):
    return SeedEntry(company=company, apply_url=url, source="t", active=active)


SEEDS = [
    seed("Big Co", "https://boards.greenhouse.io/bigco/jobs/1"),
    seed("Big Co", "https://job-boards.greenhouse.io/bigco/jobs/2"),
    seed("Big Co", "https://boards.greenhouse.io/bigco/jobs/3"),
    seed("Mid Co", "https://jobs.lever.co/MidCo/abc"),
    seed("Mid Co", "https://jobs.lever.co/MidCo/def"),
    seed("Small Co", "https://boards.greenhouse.io/smallco/jobs/9"),
    seed("Known Co", "https://boards.greenhouse.io/knownco/jobs/1"),
    seed("Closed Co", "https://boards.greenhouse.io/closedco/jobs/1", active=False),
    seed("Eu Co", "https://job-boards.eu.greenhouse.io/euco/jobs/1"),
    seed("Ash Co", "https://jobs.ashbyhq.com/ashco/abc"),
    seed("Work Co", "https://workco.wd5.myworkdayjobs.com/x/job/1"),
    seed("Custom Co", "https://careers.customco.com/jobs/1"),
    seed("No Url", None),
]


def test_discover_ranks_by_active_listings_and_skips_unusable_boards():
    out, stats = discover_boards(SEEDS, {("greenhouse", "KnownCo")}, set(), max_boards=10)
    assert [(c.name, c.ats, c.token) for c in out] == [
        ("Big Co", "greenhouse", "bigco"), ("Mid Co", "lever", "MidCo"), ("Small Co", "greenhouse", "smallco")]
    assert stats["already_known"] == 1 and stats["selected"] == 3 and stats["candidate_boards"] == 4
    c = out[0]
    assert c.tracks == ["A", "B", "C"] and not c.is_target and is_discovered(c) and "3 active" in c.notes


def test_discover_max_boards_and_id_collision():
    out, stats = discover_boards(SEEDS, set(), {"big-co"}, max_boards=1)
    assert len(out) == 1 and out[0].company_id == "big-co-bigco" and stats["not_selected"] == 3


def test_load_discovered_drops_collisions_with_curated(tmp_path):
    curated = [Company(company_id="alpha", name="Alpha", tracks=["A"], ats="greenhouse", token="AlphaTok")]
    disc = [
        Company(company_id="alpha", name="Alpha", tracks=["A", "B", "C"], ats="lever", token="x"),      # id clash
        Company(company_id="beta", name="Beta", tracks=["A", "B", "C"], ats="greenhouse", token="alphatok"),  # board clash
        Company(company_id="gamma", name="Gamma", tracks=["A", "B", "C"], ats="greenhouse", token="gamma"),
    ]
    path = tmp_path / "d.yaml"
    save_discovered(path, disc)
    assert [c.company_id for c in load_discovered(path, curated)] == ["gamma"]
    assert load_discovered(tmp_path / "missing.yaml", curated) == []
