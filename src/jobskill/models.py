"""Pydantic records shared across modules."""
from __future__ import annotations

from pydantic import BaseModel

ATS_NAMES = ("greenhouse", "lever", "ashby")


class Company(BaseModel):
    company_id: str
    name: str
    tracks: list[str] = []
    employer_type: str = "other"
    is_target: bool = False
    ats: str = "unresolved"  # greenhouse | lever | ashby | manual | unresolved
    token: str | None = None
    region: str | None = None
    notes: str = ""


class RawPosting(BaseModel):
    """One posting as fetched, before cleaning (S2 turns the description into text_clean)."""

    posting_id: str  # "{ats}:{token}:{native_id}"
    ats: str
    token: str
    native_id: str
    title: str
    location: str | None = None
    url: str | None = None
    posted_at: str | None = None
    updated_at: str | None = None
    description_html: str | None = None
    description_plain: str | None = None
    extras: dict = {}
    raw_json: str


class SeedEntry(BaseModel):
    company: str
    title: str = ""
    location: str = ""
    apply_url: str | None = None
    company_url: str | None = None
    source: str
    active: bool | None = None


class Resolution(BaseModel):
    company_id: str
    ats: str
    token: str | None = None
    region: str | None = None
    source: str  # seed | probe | manual
    status: str  # accepted | review
    evidence: str = ""


class TruthEntry(BaseModel):
    canonical: str
    have: float
    evidence: str
    verified: bool
    note: str | None = None
