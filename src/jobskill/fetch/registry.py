"""Map ATS name -> fetch function (client, token, region) -> list[RawPosting] | None."""
from __future__ import annotations

from jobskill.fetch import ashby, greenhouse, lever

FETCHERS = {
    "greenhouse": greenhouse.fetch_board,
    "lever": lever.fetch_site,
    "ashby": ashby.fetch_board,
}
