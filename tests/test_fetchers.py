import json
from pathlib import Path

import pytest

from jobskill.fetch import ashby, greenhouse, lever
from jobskill.net_types import FetchError
from tests.fakes import FakeClient

FIX = Path(__file__).parent / "fixtures"


def read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


# ---- Greenhouse -------------------------------------------------------------------------
def test_greenhouse_parse_unescapes_content_and_keeps_ids():
    posts = greenhouse.parse_jobs("exampleco", json.loads(read("greenhouse_jobs.json")))
    assert [p.posting_id for p in posts] == [
        "greenhouse:exampleco:4000000001", "greenhouse:exampleco:4000000002"]
    first = posts[0]
    assert first.description_html.startswith("<p>Build models with <strong>Python</strong> & PyTorch")
    assert first.location == "Boston, MA"
    assert first.posted_at == "2026-11-01T09:00:00-05:00"
    assert first.extras["departments"] == ["Engineering"]
    assert posts[1].posted_at is None and posts[1].url.endswith("gh_jid=4000000002")
    assert json.loads(first.raw_json)["id"] == 4000000001


def test_greenhouse_fetch_not_found_and_validation():
    url = greenhouse.jobs_url("exampleco")
    assert len(greenhouse.fetch_board(FakeClient({url: [(200, read("greenhouse_jobs.json"))]}), "exampleco")) == 2
    assert greenhouse.fetch_board(FakeClient({}), "missing") is None
    with pytest.raises(FetchError):
        greenhouse.fetch_board(FakeClient({url: [(200, "<html>nope</html>")]}), "exampleco")


def test_greenhouse_eu_is_explicitly_unsupported():
    with pytest.raises(NotImplementedError):
        greenhouse.fetch_board(FakeClient({}), "x", region="eu")


def test_greenhouse_requests_content_param():
    client = FakeClient({greenhouse.jobs_url("exampleco"): [(200, read("greenhouse_jobs.json"))]})
    greenhouse.fetch_board(client, "exampleco")
    assert client.calls[0][1] == {"content": "true"}


# ---- Lever -----------------------------------------------------------------------------
def test_lever_parse_builds_description_and_iso_date():
    posts = lever.parse_postings("exampleco", json.loads(read("lever_postings.json")))
    assert len(posts) == 2
    first = posts[0]
    assert first.posting_id == "lever:exampleco:aaaaaaaa-0000-4000-8000-000000000001"
    assert "<h3>Requirements</h3>" in first.description_html and "<li>Java</li>" in first.description_html
    assert "equal opportunity" in first.description_html
    assert first.posted_at.startswith("2025-11-01T") and first.posted_at.endswith("+00:00")
    assert first.description_plain == "Build services in Java."
    assert posts[1].location == "Remote; Boston, MA"  # union of location + allLocations
    assert posts[1].description_html.startswith("<div>Opening.</div><div>Body.</div>")


def test_lever_paging_stops_on_short_page_and_uses_region_host():
    batch = json.loads(read("lever_postings.json"))
    url = lever.postings_url("exampleco")
    client = FakeClient({url: [(200, json.dumps(batch))]})
    posts = lever.fetch_site(client, "exampleco", limit=2)
    # a full page (== limit) triggers a second request; the fake repeats the same page,
    # which makes no progress, so the loop must stop instead of spinning
    assert len(posts) == 2 and len(client.calls) == 2
    assert client.calls[0][1] == {"mode": "json", "skip": 0, "limit": 2}
    assert lever.postings_url("x", "eu").startswith("https://api.eu.lever.co/")


def test_lever_html_response_fails_validation_and_404_is_none():
    url = lever.postings_url("exampleco")
    with pytest.raises(FetchError):
        lever.fetch_site(FakeClient({url: [(200, "<html>Lever is down</html>")]}), "exampleco")
    assert lever.fetch_site(FakeClient({}), "missing") is None
    assert lever.fetch_site(FakeClient({url: [(200, "[]")]}), "exampleco") == []


# ---- Ashby -----------------------------------------------------------------------------
def test_ashby_skips_unlisted_and_urlless_rows():
    posts, skipped = ashby.parse_jobs("exampleco", json.loads(read("ashby_board.json")))
    assert skipped == 1
    assert [p.title for p in posts] == ["AI Engineer"]
    p = posts[0]
    assert p.native_id == "3f2b9c1e-0000-4000-8000-00000000aaaa"  # uuid lower-cased from jobUrl
    assert p.extras["workplaceType"] == "Hybrid"
    assert p.description_plain == "Python and LLMs."


def test_ashby_include_unlisted_flag_and_fetch():
    posts, skipped = ashby.parse_jobs("e", json.loads(read("ashby_board.json")), include_unlisted=True)
    assert skipped == 0 and len(posts) == 2
    url = ashby.board_url("exampleco")
    client = FakeClient({url: [(200, read("ashby_board.json"))]})
    assert len(ashby.fetch_board(client, "exampleco")) == 1
    assert client.calls[0][1] == {"includeCompensation": "true"}
    assert ashby.fetch_board(FakeClient({}), "missing") is None


def test_ashby_native_id_fallbacks():
    assert ashby.native_id_from_url(None) is None
    a = ashby.native_id_from_url("https://jobs.ashbyhq.com/x/some-slug")
    assert a == ashby.native_id_from_url("https://jobs.ashbyhq.com/x/some-slug") and len(a) == 16


def test_greenhouse_location_includes_office_cities_when_location_is_just_hybrid():
    payload = {"jobs": [
        {"id": 1, "title": "Data Scientist", "location": {"name": "Hybrid"}, "content": "&lt;p&gt;x&lt;/p&gt;",
         "offices": [{"name": "New York", "location": "New York, NY"}, {"name": "Boston", "location": None}]},
        {"id": 2, "title": "Engineer", "location": {"name": "Remote"}, "offices": []},
        {"id": 3, "title": "Engineer", "location": {"name": "Boston, MA"},
         "offices": [{"name": "Boston", "location": "boston, ma"}]},
    ]}
    posts = greenhouse.parse_jobs("x", payload)
    assert posts[0].location == "Hybrid; New York, NY; Boston"
    assert posts[1].location == "Remote"
    assert posts[2].location == "Boston, MA"  # case-insensitive de-dupe


def test_join_locations_and_compact_posting():
    from jobskill.fetch.base import compact_posting, join_locations

    assert join_locations("A", None, "", "a", "B ") == "A; B"
    assert join_locations(None, "") is None
    posts = greenhouse.parse_jobs("exampleco", json.loads(read("greenhouse_jobs.json")))
    full, stub = posts[0], compact_posting(posts[0])
    assert full.description_html and full.raw_json != "{}"
    assert stub.description_html is None and stub.description_plain is None
    assert stub.raw_json == "{}" and stub.extras == {}
    assert (stub.posting_id, stub.title, stub.location, stub.posted_at, stub.url) == (
        full.posting_id, full.title, full.location, full.posted_at, full.url)
