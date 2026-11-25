"""Runs the parsers on REAL (truncated) responses saved by scripts/s1_sanity.py --save-fixtures.
Skipped until those files exist."""
import json
from pathlib import Path

import pytest

from jobskill.fetch import greenhouse, lever

REAL = Path(__file__).parent / "fixtures" / "real"


def test_real_greenhouse_and_lever_fixtures_parse():
    files = sorted(REAL.glob("*.json")) if REAL.exists() else []
    if not files:
        pytest.skip("no real fixtures yet: run python scripts/s1_sanity.py --save-fixtures")
    for f in files:
        kind, token = f.stem.split("_", 1)
        data = json.loads(f.read_text(encoding="utf-8"))
        posts = greenhouse.parse_jobs(token, data) if kind == "greenhouse" else lever.parse_postings(token, data)
        assert posts, f.name
        for p in posts:
            assert p.title and p.posting_id.startswith(f"{kind}:{token}:"), f.name
            assert p.description_html, f.name
            assert "&lt;p&gt;" not in p.description_html, f"{f.name}: still entity-escaped"
