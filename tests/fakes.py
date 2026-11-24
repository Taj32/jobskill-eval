"""A stand-in for PoliteClient so fetcher/resolver tests never touch the network."""
from __future__ import annotations

from jobskill.net_types import FetchError, FetchResult


class FakeClient:
    """responses: {url_without_query: [FetchResult-like (status, text), ...]} popped in order.
    Mimics PoliteClient: a body failing `validate` raises FetchError (client retries exhausted)."""

    def __init__(self, responses: dict[str, list[tuple[int, str]]]) -> None:
        self.responses = {k: list(v) for k, v in responses.items()}
        self.calls: list[tuple[str, dict | None]] = []

    def get(self, url, params=None, validate=None):
        self.calls.append((url, params))
        key = url if url in self.responses else None
        if key is None or not self.responses[key]:
            return FetchResult(url, 404, "{}", "application/json")
        status, text = self.responses[key].pop(0) if len(self.responses[key]) > 1 else self.responses[key][0]
        res = FetchResult(url, status, text, "application/json")
        if status == 200 and validate is not None and not validate(res):
            raise FetchError("response failed validation")
        return res
