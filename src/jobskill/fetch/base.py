"""Shared fetcher helpers."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from jobskill.models import RawPosting
    from jobskill.net_types import FetchResult


def join_locations(*parts: object) -> str | None:
    """Join distinct non-empty location strings with '; ' (case-insensitive de-dupe)."""
    seen: set[str] = set()
    out: list[str] = []
    for part in parts:
        text = str(part).strip() if part else ""
        if text and text.lower() not in seen:
            seen.add(text.lower())
            out.append(text)
    return "; ".join(out) or None


def compact_posting(posting: RawPosting) -> RawPosting:
    """Keep what the date/geo/title filters need; drop the heavy text and raw JSON.

    Used for postings whose title matches no track: they can never reach text cleaning, so the
    funnel stays exact while the database stays small. The full response remains in the cache.
    """
    data = posting.model_dump()
    data.update(description_html=None, description_plain=None, raw_json="{}", extras={})
    return type(posting)(**data)


def json_validator(expect: type, required_key: str | None = None) -> Callable[[FetchResult], bool]:
    """Validator for PoliteClient.get: body must parse as JSON of the expected shape.

    Catches Lever's occasional HTML-instead-of-JSON response (never cached, retried).
    """

    def _validate(res: FetchResult) -> bool:
        if not res.text.lstrip().startswith(("[", "{")):
            return False
        try:
            data = json.loads(res.text)
        except ValueError:
            return False
        if not isinstance(data, expect):
            return False
        return required_key is None or required_key in data

    return _validate
