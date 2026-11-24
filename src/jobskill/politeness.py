"""Rate limiting and robots.txt policy. Stdlib only so it is easy to test with a fake clock."""
from __future__ import annotations

import time
from collections.abc import Callable
from urllib.robotparser import RobotFileParser


class HostThrottle:
    """Enforce a minimum gap between requests to the same host."""

    def __init__(
        self,
        min_interval: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.min_interval = min_interval
        self._clock = clock
        self._sleep = sleep
        self._last: dict[str, float] = {}

    def wait(self, host: str, crawl_delay: float | None = None) -> None:
        interval = max(self.min_interval, crawl_delay or 0.0)
        last = self._last.get(host)
        if last is not None:
            remaining = last + interval - self._clock()
            if remaining > 0:
                self._sleep(remaining)

    def mark(self, host: str) -> None:
        self._last[host] = self._clock()


class RobotsPolicy:
    """Decision from one host's robots.txt (RFC 9309 status handling).

    4xx on robots.txt -> allow all. 5xx or unreachable -> disallow all (be conservative).
    """

    def __init__(self, parser: RobotFileParser | None = None, disallow_all: bool = False) -> None:
        self._parser = parser
        self._disallow_all = disallow_all

    @classmethod
    def from_response(cls, status: int | None, text: str = "") -> RobotsPolicy:
        if status is None or status >= 500:
            return cls(disallow_all=True)
        if 400 <= status < 500:
            return cls()
        parser = RobotFileParser()
        parser.parse(text.splitlines())
        # can_fetch() returns False until last_checked is set. Python 3.12's parse() sets it;
        # older versions may not, so call modified() (idempotent) to be safe on 3.11.
        parser.modified()
        return cls(parser=parser)

    def can_fetch(self, user_agent: str, url: str) -> bool:
        if self._disallow_all:
            return False
        if self._parser is None:
            return True
        return self._parser.can_fetch(user_agent, url)

    def crawl_delay(self, user_agent: str) -> float | None:
        if self._parser is None:
            return None
        delay = self._parser.crawl_delay(user_agent)
        return float(delay) if delay is not None else None
