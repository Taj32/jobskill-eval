"""Shared fetcher helpers."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from jobskill.net_types import FetchResult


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
