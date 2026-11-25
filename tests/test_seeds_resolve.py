import json
from pathlib import Path

from jobskill.models import Company, SeedEntry
from jobskill.seeds.markdown_tables import parse_markdown_tables
from jobskill.seeds.resolve import guess_slugs, probe_company, resolve_from_seeds
from jobskill.seeds.simplify import parse_listings_json
from tests.fakes import FakeClient

FIX = Path(__file__).parent / "fixtures"


def rows():
    return parse_markdown_tables((FIX / "speedyapply_sample.md").read_text(encoding="utf-8"), "fx")


def test_markdown_tables_basic_rows_and_url_cleaning():
    r = rows()
    assert [e.company for e in r] == ["ExampleCorp", "Acme AI", "Acme AI", "Foo Labs", "Bar Systems", "Baz Inc."]
    by = {(e.company, e.title): e for e in r}
    acme = by[("Acme AI", "AI Engineer")]
    assert acme.apply_url == "https://jobs.ashbyhq.com/acmeai/3f2b9c1e-0000-4000-8000-000000000000"
    assert acme.company_url == "https://acme.ai"
    assert by[("ExampleCorp", "ML Engineer New Grad")].apply_url.startswith("https://examplecorp.wd5.myworkdayjobs.com")


def test_markdown_tables_continuation_closed_and_markdown_links():
    by = {(e.company, e.title): e for e in rows()}
    assert by[("Acme AI", "AI Engineer, Infra")].company_url == "https://acme.ai"  # '↳' row inherits
    bar = by[("Bar Systems", "Software Engineer 1")]
    assert bar.active is False and bar.apply_url is None
    assert bar.company_url == "https://simplify.jobs/c/Bar-Systems"
    baz = by[("Baz Inc.", "Data Scientist")]
    assert baz.apply_url == "https://boards.greenhouse.io/embed/job_board?for=bazinc&token=1"
    assert by[("Foo Labs", "Software Engineer")].active is True  # emoji prefix stripped from name


def test_markdown_tables_ignores_prose_and_headerless_rows():
    assert parse_markdown_tables("| a | b |\n| 1 | 2 |\nsome text", "x") == []


def test_simplify_listings_json():
    out = parse_listings_json(json.loads((FIX / "simplify_listings.json").read_text(encoding="utf-8")), "s")
    assert [e.company for e in out] == ["Foo Labs", "Closed Co"]
    assert out[0].apply_url == "https://job-boards.greenhouse.io/foolabs/jobs/4000000001"
    assert out[0].location == "San Francisco, CA, New York, NY"
    assert out[1].active is False


def co(name, **kw):
    return Company(company_id=name.lower().replace(" ", "-"), name=name, tracks=["A"], **kw)


def test_resolve_from_seeds_matches_by_normalized_name():
    companies = [co("Foo Labs"), co("Acme AI"), co("Baz"), co("ExampleCorp"), co("Nobody")]
    res = resolve_from_seeds(companies, rows())
    got = {(r.company_id, r.ats, r.token): r for r in res}
    assert ("foo-labs", "greenhouse", "foolabs") in got
    assert ("baz", "greenhouse", "bazinc") in got  # 'Baz Inc.' matches 'Baz'
    assert got[("foo-labs", "greenhouse", "foolabs")].status == "accepted"
    # Acme AI has two boards (ashby + lever): flagged for review, not silently picked
    acme = [r for r in res if r.company_id == "acme-ai"]
    assert {(r.ats, r.status) for r in acme} == {("ashby", "review"), ("lever", "review")}
    # workday-only and unknown companies produce nothing
    assert not [r for r in res if r.company_id in {"examplecorp", "nobody"}]


def test_resolve_from_seeds_eu_greenhouse_becomes_manual():
    seeds = [SeedEntry(company="Eu Corp", apply_url="https://job-boards.eu.greenhouse.io/eucorp/jobs/1", source="t")]
    res = resolve_from_seeds([co("Eu Corp")], seeds)
    assert [(r.ats, r.token) for r in res] == [("manual", None)]


def test_guess_slugs():
    assert guess_slugs("Komodo Health") == ["komodohealth", "komodo-health"]
    assert guess_slugs("PathAI") == ["pathai"]
    assert guess_slugs("Johnson & Johnson") == ["johnsonandjohnson", "johnson-and-johnson"]


def test_probe_company_greenhouse_name_match_and_review_for_others():
    from jobskill.seeds import resolve as r

    gh = r.greenhouse.board_url("pathai")
    lv = r.lever.postings_url("pathai")
    client = FakeClient({gh: [(200, json.dumps({"name": "PathAI", "content": ""}))],
                         lv: [(200, "[]")]})
    hits = probe_company(client, co("PathAI"))
    by_ats = {h.ats: h for h in hits}
    assert by_ats["greenhouse"].status == "accepted" and by_ats["greenhouse"].token == "pathai"
    assert by_ats["lever"].status == "review"
    assert "ashby" not in by_ats  # 404 -> no hit


def test_probe_company_greenhouse_name_mismatch_needs_review():
    from jobskill.seeds import resolve as r

    gh = r.greenhouse.board_url("ro")
    hits = probe_company(FakeClient({gh: [(200, json.dumps({"name": "Rodeo Drive Lending"}))]}), co("Ro"))
    assert hits[0].status == "review"


def test_probe_skips_disabled_ats_without_requesting_it():
    from jobskill.seeds import resolve as r

    client = FakeClient({})
    probe_company(client, co("PathAI"), skip_ats={"ashby", "lever"})
    urls = [u for u, _ in client.calls]
    assert urls == [r.greenhouse.board_url("pathai")]  # no lever / ashby requests at all
