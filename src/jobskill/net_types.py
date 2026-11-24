"""Plain types shared by the HTTP client and the fetchers (stdlib only)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


class FetchError(Exception):
    """A request failed in a way that retrying will not fix (or retries were exhausted)."""


class RobotsDisallowed(FetchError):
    """robots.txt forbids fetching this URL for our user agent."""


@dataclass
class FetchResult:
    """One HTTP response. 404 is returned (not raised) so callers can treat it as 'not found'."""

    url: str
    status: int
    text: str
    content_type: str = ""
    from_cache: bool = False

    def json(self) -> Any:
        return json.loads(self.text)
