"""Polite HTTP client: robots.txt, per-host throttle, retries with backoff, dated disk cache.

Behaviour contract (see tests/test_http.py):
- 200 responses that pass `validate` are cached; 404 is cached and returned (never retried).
- 429 / 5xx / transport errors / failed validation are retried with exponential backoff,
  honouring a numeric Retry-After. Bad bodies (e.g. Lever's occasional HTML) are never cached.
- Any other 4xx raises FetchError immediately.
"""
from __future__ import annotations

import random
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx

from jobskill.cache import ResponseCache
from jobskill.net_types import FetchError, FetchResult, RobotsDisallowed
from jobskill.politeness import HostThrottle, RobotsPolicy

Validator = Callable[[FetchResult], bool]
MAX_RETRY_AFTER_S = 120.0


class PoliteClient:
    def __init__(
        self,
        user_agent: str,
        cache_dir: Path,
        min_interval: float = 1.0,
        max_retries: int = 4,
        backoff_base: float = 2.0,
        timeout: float = 30.0,
        max_bytes: int = 15_000_000,
        respect_robots: bool = True,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.user_agent = user_agent
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.max_bytes = max_bytes
        self.respect_robots = respect_robots
        self.cache = ResponseCache(cache_dir)
        self.throttle = HostThrottle(min_interval, clock=clock, sleep=sleep)
        self._sleep = sleep
        self._rng = random.Random(0)  # jitter only; seeded for reproducible runs
        self._robots: dict[str, RobotsPolicy] = {}
        self._client = httpx.Client(
            transport=transport, timeout=timeout, follow_redirects=True
        )
        self.requests_made = 0  # network requests only (cache hits excluded)

    # ---- public API -------------------------------------------------------------------
    def get(
        self,
        url: str,
        params: dict | None = None,
        validate: Validator | None = None,
    ) -> FetchResult:
        full = url if not params else f"{url}{'&' if '?' in url else '?'}{urlencode(params)}"
        cached = self.cache.get(full)
        if cached is not None:
            return cached
        if self.respect_robots:
            self._check_robots(full)
        result = self._fetch(full, validate, accept="application/json")
        self.cache.put(result)
        return result

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> PoliteClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---- internals --------------------------------------------------------------------
    @staticmethod
    def _origin(url: str) -> str:
        p = urlsplit(url)
        return f"{p.scheme}://{p.netloc}"

    def _check_robots(self, url: str) -> None:
        origin = self._origin(url)
        policy = self._robots.get(origin)
        if policy is None:
            robots_url = f"{origin}/robots.txt"
            cached = self.cache.get(robots_url)
            try:
                res = cached or self._fetch(robots_url, None, accept="*/*")
                if cached is None:
                    self.cache.put(res)
                policy = RobotsPolicy.from_response(res.status, res.text)
            except FetchError:
                policy = RobotsPolicy.from_response(None)  # unreachable -> disallow all
            self._robots[origin] = policy
        if not policy.can_fetch(self.user_agent, url):
            raise RobotsDisallowed(f"robots.txt disallows {url}")

    def _delay_for(self, url: str) -> float | None:
        policy = self._robots.get(self._origin(url))
        return policy.crawl_delay(self.user_agent) if policy else None

    def _request(self, url: str, accept: str) -> tuple[int, dict, str, str]:
        headers = {"User-Agent": self.user_agent, "Accept": accept}
        self.requests_made += 1
        with self._client.stream("GET", url, headers=headers) as resp:
            total = 0
            chunks: list[bytes] = []
            for chunk in resp.iter_bytes():
                total += len(chunk)
                if total > self.max_bytes:
                    raise FetchError(f"response exceeds {self.max_bytes} bytes: {url}")
                chunks.append(chunk)
            text = b"".join(chunks).decode(resp.encoding or "utf-8", errors="replace")
            return resp.status_code, dict(resp.headers), text, resp.headers.get("content-type", "")

    @staticmethod
    def _retry_after(headers: dict) -> float | None:
        raw = {k.lower(): v for k, v in headers.items()}.get("retry-after")
        try:
            return min(float(raw), MAX_RETRY_AFTER_S) if raw is not None else None
        except ValueError:
            return None  # HTTP-date form: fall back to exponential backoff

    def _backoff(self, attempt: int, retry_after: float | None) -> None:
        if attempt >= self.max_retries:
            return
        if retry_after is not None:
            self._sleep(retry_after)
        else:
            self._sleep(self.backoff_base * (2**attempt) + self._rng.uniform(0, 0.25))

    def _fetch(self, url: str, validate: Validator | None, accept: str) -> FetchResult:
        host = urlsplit(url).netloc
        last_error = "unknown"
        for attempt in range(self.max_retries + 1):
            self.throttle.wait(host, self._delay_for(url))
            try:
                status, headers, text, ctype = self._request(url, accept)
            except httpx.TransportError as exc:
                self.throttle.mark(host)
                last_error = f"transport error: {exc!r}"
                self._backoff(attempt, None)
                continue
            self.throttle.mark(host)
            if status == 404:
                return FetchResult(url, 404, text, ctype)
            if status == 429 or status >= 500:
                last_error = f"HTTP {status}"
                self._backoff(attempt, self._retry_after(headers))
                continue
            if status != 200:
                raise FetchError(f"HTTP {status} for {url}")
            result = FetchResult(url, 200, text, ctype)
            if validate is not None and not validate(result):
                last_error = "response failed validation (not the expected JSON?)"
                self._backoff(attempt, None)
                continue
            return result
        raise FetchError(f"gave up on {url} after {self.max_retries + 1} attempts: {last_error}")
