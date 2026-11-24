"""Detect which ATS (and board token) an apply URL belongs to. Stdlib only."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit, urlunsplit

_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_GH_HOSTS = {
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "boards.eu.greenhouse.io",
    "job-boards.eu.greenhouse.io",
}
_LEVER_HOSTS = {"jobs.lever.co": None, "jobs.eu.lever.co": "eu"}
# Hosts whose postings we cannot fetch via a public JSON API -> manual ingest.
MANUAL_HOSTS = (
    "myworkdayjobs.com",
    "icims.com",
    "taleo.net",
    "oraclecloud.com",
    "successfactors.com",
    "successfactors.eu",
    "smartrecruiters.com",
    "apply.workable.com",
    "metacareers.com",
    "lifeattiktok.com",
    "careers.microsoft.com",
)
_TRACKING_PARAMS = {"ref", "gh_src", "source", "lever-source", "lever-origin"}


@dataclass(frozen=True)
class AtsRef:
    ats: str  # greenhouse | lever | ashby | manual
    token: str | None = None
    region: str | None = None


def _valid(token: str | None) -> str | None:
    return token if token and _TOKEN_RE.match(token) else None


def detect_ats(url: str) -> AtsRef | None:
    """Return the ATS for an apply URL, or None if it is a custom/unknown domain.

    Tokens keep their original case (Lever/Ashby board names may be case-sensitive).
    """
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    segs = [s for s in parts.path.split("/") if s]
    query = parse_qs(parts.query)

    if host in _GH_HOSTS:
        region = "eu" if ".eu." in host else None
        token = (query.get("for") or [None])[0] if segs[:1] == ["embed"] else (segs[0] if segs else None)
        token = _valid(token)
        return AtsRef("greenhouse", token, region) if token else None
    if host in _LEVER_HOSTS:
        token = _valid(segs[0] if segs else None)
        return AtsRef("lever", token, _LEVER_HOSTS[host]) if token else None
    if host == "jobs.ashbyhq.com":
        token = _valid(segs[0] if segs else None)
        return AtsRef("ashby", token) if token else None
    for suffix in MANUAL_HOSTS:
        if host == suffix or host.endswith("." + suffix):
            return AtsRef("manual")
    if "gh_jid" in query:  # Greenhouse board on a custom domain: token unknown
        return AtsRef("manual")
    return None


def strip_tracking(url: str) -> str:
    """Drop utm_* / ref / source style tracking parameters; keep everything else."""
    parts = urlsplit(url)
    kept = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
    ]
    return urlunsplit(parts._replace(query=urlencode(kept)))
