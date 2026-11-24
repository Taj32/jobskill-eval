from jobskill.cache import ResponseCache
from jobskill.net_types import FetchResult
from jobskill.politeness import HostThrottle, RobotsPolicy

UA = "JobSkillEval/0.1 (portfolio research project; contact: a@b.c)"


class FakeTime:
    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, s):
        self.sleeps.append(s)
        self.now += s


def test_throttle_spaces_requests_per_host():
    t = FakeTime()
    th = HostThrottle(1.0, clock=t.clock, sleep=t.sleep)
    th.wait("a.com")  # first request: no wait
    th.mark("a.com")
    th.wait("a.com")
    assert t.sleeps == [1.0]
    th.mark("a.com")
    th.wait("b.com")  # other host unaffected
    assert t.sleeps == [1.0]


def test_throttle_crawl_delay_raises_interval_never_lowers():
    t = FakeTime()
    th = HostThrottle(1.0, clock=t.clock, sleep=t.sleep)
    th.mark("a.com")
    th.wait("a.com", crawl_delay=5)
    assert t.sleeps == [5.0]
    th.mark("a.com")
    th.wait("a.com", crawl_delay=0.1)
    assert t.sleeps[-1] == 1.0


def test_robots_parse_allows_and_disallows():
    policy = RobotsPolicy.from_response(200, "User-agent: *\nDisallow: /embed/\nCrawl-delay: 1\n")
    assert policy.can_fetch(UA, "https://boards-api.greenhouse.io/v1/boards/x/jobs")
    assert not policy.can_fetch(UA, "https://boards-api.greenhouse.io/embed/foo")
    assert policy.crawl_delay(UA) == 1.0


def test_robots_empty_file_allows_everything():
    # guards against can_fetch() returning False for everything on an empty/parsed robots.txt
    assert RobotsPolicy.from_response(200, "").can_fetch(UA, "https://x.com/anything")


def test_robots_status_handling():
    assert RobotsPolicy.from_response(404).can_fetch(UA, "https://x.com/a")
    assert not RobotsPolicy.from_response(503).can_fetch(UA, "https://x.com/a")
    assert not RobotsPolicy.from_response(None).can_fetch(UA, "https://x.com/a")


def test_cache_roundtrip_and_miss(tmp_path):
    cache = ResponseCache(tmp_path)
    assert cache.get("https://a.com/x?y=1") is None
    cache.put(FetchResult("https://a.com/x?y=1", 200, '{"ok": true}', "application/json"))
    got = cache.get("https://a.com/x?y=1")
    assert got.status == 200 and got.text == '{"ok": true}' and got.from_cache
    assert cache.get("https://a.com/x?y=2") is None


def test_cache_corrupt_entry_is_a_miss(tmp_path):
    cache = ResponseCache(tmp_path)
    cache.put(FetchResult("https://a.com/x", 200, "{}"))
    next(tmp_path.rglob("*.json")).write_text("{not json", encoding="utf-8")
    assert cache.get("https://a.com/x") is None
