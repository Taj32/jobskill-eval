"""PoliteClient behaviour via httpx.MockTransport. Needs httpx (installed by `pip install -e .[dev]`)."""
import httpx
import pytest

from jobskill.fetch.base import json_validator
from jobskill.http import PoliteClient
from jobskill.net_types import FetchError, RobotsDisallowed

UA = "JobSkillEval/0.1 (portfolio research project; contact: a@b.c)"
ROBOTS_OK = "User-agent: *\nDisallow: /embed/\n"


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, s):
        self.sleeps.append(s)
        self.now += s


def make(handler, tmp_path, **kw):
    c = Clock()
    client = PoliteClient(UA, tmp_path, transport=httpx.MockTransport(handler),
                          clock=c.clock, sleep=c.sleep, **kw)
    return client, c


def routed(routes, hits):
    def handler(request: httpx.Request) -> httpx.Response:
        hits.append(request)
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_OK)
        resp = routes[path]
        return resp.pop(0) if isinstance(resp, list) and len(resp) > 1 else (resp[0] if isinstance(resp, list) else resp)
    return handler


def test_sends_user_agent_and_caches_second_call(tmp_path):
    hits = []
    client, _ = make(routed({"/data": httpx.Response(200, json={"a": 1})}, hits), tmp_path)
    r1 = client.get("https://api.test/data", validate=json_validator(dict))
    r2 = client.get("https://api.test/data", validate=json_validator(dict))
    assert r1.json() == {"a": 1} and not r1.from_cache and r2.from_cache
    assert all(h.headers["user-agent"] == UA for h in hits)
    assert [h.url.path for h in hits].count("/data") == 1


def test_robots_disallow_raises_without_requesting_page(tmp_path):
    hits = []
    client, _ = make(routed({}, hits), tmp_path)
    with pytest.raises(RobotsDisallowed):
        client.get("https://api.test/embed/x")
    assert [h.url.path for h in hits] == ["/robots.txt"]


def test_robots_unreachable_means_disallow(tmp_path):
    def handler(request):
        return httpx.Response(503)
    client, _ = make(handler, tmp_path, max_retries=1)
    with pytest.raises(RobotsDisallowed):
        client.get("https://api.test/data")


def test_retries_5xx_then_succeeds_with_backoff(tmp_path):
    hits = []
    routes = {"/data": [httpx.Response(503), httpx.Response(503), httpx.Response(200, json={"ok": 1})]}
    client, clock = make(routed(routes, hits), tmp_path)
    assert client.get("https://api.test/data").json() == {"ok": 1}
    assert len([s for s in clock.sleeps if s >= 2.0]) >= 2  # exponential backoff slept


def test_429_honours_retry_after(tmp_path):
    hits = []
    routes = {"/data": [httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(200, json={})]}
    client, clock = make(routed(routes, hits), tmp_path)
    client.get("https://api.test/data")
    assert 7.0 in clock.sleeps


def test_404_is_returned_cached_and_not_retried(tmp_path):
    hits = []
    client, _ = make(routed({"/nope": httpx.Response(404, text="{}")}, hits), tmp_path)
    assert client.get("https://api.test/nope").status == 404
    assert client.get("https://api.test/nope").from_cache
    assert [h.url.path for h in hits].count("/nope") == 1


def test_html_instead_of_json_is_retried_and_never_cached(tmp_path):
    hits = []
    routes = {"/data": [httpx.Response(200, text="<html>oops</html>"), httpx.Response(200, json=[1])]}
    client, _ = make(routed(routes, hits), tmp_path)
    assert client.get("https://api.test/data", validate=json_validator(list)).json() == [1]
    assert [h.url.path for h in hits].count("/data") == 2


def test_persistent_bad_body_raises_and_is_not_cached(tmp_path):
    hits = []
    client, _ = make(routed({"/data": httpx.Response(200, text="<html/>")}, hits), tmp_path, max_retries=2)
    with pytest.raises(FetchError):
        client.get("https://api.test/data", validate=json_validator(list))
    assert client.cache.get("https://api.test/data") is None


def test_other_4xx_raises_immediately(tmp_path):
    hits = []
    client, _ = make(routed({"/data": httpx.Response(403)}, hits), tmp_path)
    with pytest.raises(FetchError):
        client.get("https://api.test/data")
    assert [h.url.path for h in hits].count("/data") == 1


def test_oversized_response_rejected(tmp_path):
    hits = []
    client, _ = make(routed({"/big": httpx.Response(200, text="x" * 5000)}, hits), tmp_path, max_bytes=1000)
    with pytest.raises(FetchError):
        client.get("https://api.test/big")


def test_requests_to_same_host_are_spaced(tmp_path):
    hits = []
    routes = {"/a": httpx.Response(200, json={}), "/b": httpx.Response(200, json={})}
    client, clock = make(routed(routes, hits), tmp_path)
    client.get("https://api.test/a")
    client.get("https://api.test/b")
    assert sum(clock.sleeps) >= 1.0  # at least one 1s gap between the page requests
