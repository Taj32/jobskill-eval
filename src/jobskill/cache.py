"""On-disk response cache, one directory per snapshot date (so a new day re-fetches)."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from jobskill.net_types import FetchResult


class ResponseCache:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _path(self, url: str) -> Path:
        host = urlsplit(url).netloc.replace(":", "_") or "unknown"
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]
        return self.root / host / f"{key}.json"

    def get(self, url: str) -> FetchResult | None:
        path = self._path(url)
        if not path.exists():
            return None
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            return FetchResult(
                url=d["url"],
                status=int(d["status"]),
                text=d["text"],
                content_type=d.get("content_type", ""),
                from_cache=True,
            )
        except (ValueError, KeyError):
            return None  # corrupt entry: treat as a miss and re-fetch

    def put(self, result: FetchResult) -> None:
        path = self._path(result.url)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "url": result.url,
            "status": result.status,
            "content_type": result.content_type,
            "text": result.text,
            "fetched_at": datetime.now(UTC).isoformat(),
        }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, path)
