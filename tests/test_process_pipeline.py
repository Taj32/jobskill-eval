import json

from dataclasses import replace

from jobskill.config import ROOT
from jobskill.process.pipeline import RawRow, load_pipeline_config, normalize_title, parse_dt, run_pipeline

CFG = load_pipeline_config(ROOT / "config")
SNAP = "2026-11-24"
FRESH = "2026-11-10T09:00:00-05:00"


def desc(body: str) -> str:
    return f"<p>About the team and the mission of the company.</p><p>{body}</p><ul><li>Collaborate</li></ul>"


def row(pid, title, location="Boston, MA", body="Requires 1+ years of experience.", posted=FRESH,
        updated=None, etype="other", company="c1", source="greenhouse", forced=None, html=True):
    return RawRow(posting_id=pid, company_id=company, company_name=company, employer_type=etype,
                  source=source, title=title, location=location, posted_at=posted, updated_at=updated,
                  description_html=desc(body) if html else None,
                  description_plain=None if html else body, forced_track=forced)


def get(results, pid, track):
    return next(r for r in results if r.posting_id == pid and r.track == track)


def test_happy_path_main_stratum_and_text_cleaned():
    res = run_pipeline([row("p1", "Machine Learning Engineer I", body="1+ years of experience with Python.")], CFG, SNAP)
    r = get(res, "p1", "A")
    assert r.stage_dropped is None and r.stratum == "main" and r.min_yoe == 1
    assert r.geo_bucket == "boston" and "<" not in r.text_clean and "- Collaborate" in r.text_clean
    # the same posting is evaluated for B and C and dropped at title-include there
    assert get(res, "p1", "B").stage_dropped == "title_include"
    assert get(res, "p1", "C").stage_dropped == "title_include"


def test_date_stage_old_missing_and_updated_rescues():
    rows = [row("old", "Data Scientist", posted="2026-06-01T00:00:00Z", updated="2026-06-02T00:00:00Z"),
            row("none", "Data Scientist", posted=None, updated=None),
            row("rescued", "Data Scientist", posted="2026-06-01T00:00:00Z", updated="2026-11-20T00:00:00Z")]
    res = run_pipeline(rows, CFG, SNAP)
    assert (get(res, "old", "A").stage_dropped, get(res, "old", "A").drop_reason) == ("date", "older_than_90d")
    assert get(res, "none", "A").drop_reason == "no_date"
    assert get(res, "rescued", "A").stage_dropped is None


def test_date_window_boundary_is_inclusive_at_exactly_90_days():
    ok = row("edge_ok", "Data Scientist", posted="2026-08-26T00:00:00Z")    # exactly 90 days before 11-24
    bad = row("edge_bad", "Data Scientist", posted="2026-08-25T23:59:00Z")  # a minute older
    res = run_pipeline([ok, bad], CFG, SNAP)
    assert get(res, "edge_ok", "A").stage_dropped is None
    assert get(res, "edge_bad", "A").stage_dropped == "date"


def test_geo_stage_keeps_the_whole_us_and_drops_non_us():
    # distinct companies so dedupe does not merge these identical-text rows
    rows = [row("sf", "Data Scientist", location="San Francisco, CA", company="c-sf"),
            row("chi", "Data Scientist", company="c-chi", location="Chicago"),
            row("rem", "Data Scientist", company="c-rem", location="Remote - US"),
            row("rem_ca", "Data Scientist", company="c-rem_ca", location="Remote - Canada"),
            row("ldn", "Data Scientist", company="c-ldn", location="London"),
            row("blr", "Data Scientist", company="c-blr", location="Bengaluru, India"),
            row("noloc", "Data Scientist", company="c-noloc", location="")]
    res = run_pipeline(rows, CFG, SNAP)
    for pid, bucket in (("sf", "us_other"), ("chi", "us_other"), ("rem", "us_remote")):
        r = get(res, pid, "A")
        assert r.stage_dropped is None and r.geo_bucket == bucket, pid
    for pid, reason in (("rem_ca", "non_us"), ("ldn", "non_us"), ("blr", "non_us"), ("noloc", "no_location")):
        r = get(res, pid, "A")
        assert (r.stage_dropped, r.drop_reason) == ("geo", reason), pid


def test_title_exclude_levels_and_data_analyst_ii_exception():
    hc = "Works with EHR data."
    rows = [row("sr", "Senior Machine Learning Engineer"),
            row("staff", "Staff Software Engineer"),
            row("iii", "Software Engineer III"),
            row("ii_c", "Software Engineer II"),
            row("da_ii_ok", "Data Analyst II", body=f"2+ years of experience. {hc}", etype="health_system"),
            row("da_ii_bad", "Data Analyst II", body=f"4+ years of experience. {hc}", etype="health_system"),
            row("da_ii_unknown", "Data Analyst II", body=hc, etype="health_system"),
            row("da_i", "Data Analyst I", body=f"1+ years of experience. {hc}", etype="health_system")]
    res = run_pipeline(rows, CFG, SNAP)
    assert get(res, "sr", "A").drop_reason == "excluded:senior"
    assert get(res, "staff", "C").drop_reason == "excluded:staff"
    assert get(res, "iii", "C").drop_reason == "excluded:III"
    assert get(res, "ii_c", "C").drop_reason == "excluded:II"        # II only allowed for Track B analysts
    assert get(res, "da_ii_ok", "B").stage_dropped is None
    assert get(res, "da_ii_bad", "B").drop_reason == "excluded:II"
    assert get(res, "da_ii_unknown", "B").drop_reason == "excluded:II"  # unknown YOE: be conservative
    assert get(res, "da_i", "B").stage_dropped is None


def test_strata_main_stretch_early_signal_and_internship():
    rows = [row("main2", "Software Engineer", body="Requires 2+ years of experience."),
            row("stretch", "Software Engineer", body="Requires 5+ years of experience."),
            row("early", "Software Engineer, New Grad", body="3+ years of experience preferred."),
            row("unknown", "Software Engineer", body="We build things."),
            row("intern", "Software Engineering Intern", body="Requires 5+ years of experience (typo)."),
            row("coop", "Software Developer Co-op")]
    res = run_pipeline(rows, CFG, SNAP)
    assert get(res, "main2", "C").stratum == "main"
    s = get(res, "stretch", "C")
    assert s.stratum == "stretch" and s.min_yoe == 5 and s.stage_dropped is None  # stored, not deleted
    assert get(res, "early", "C").stratum == "main" and get(res, "early", "C").early_career_signal is True
    assert get(res, "unknown", "C").stratum == "main" and get(res, "unknown", "C").min_yoe is None
    assert get(res, "intern", "C").stratum == "internship" and get(res, "intern", "C").min_yoe is None
    assert get(res, "coop", "C").stratum == "internship"


def test_healthcare_is_a_tag_not_a_filter_by_default():
    rows = [row("tech", "Data Analyst", etype="other", body="We use SQL and Tableau. 1+ years of experience."),
            row("ehr", "Data Analyst", etype="other", body="Analyze EHR and Epic Clarity data. 1+ years of experience."),
            row("hs", "Data Analyst", etype="health_system", body="Dashboards. 1+ years of experience."),
            row("a_flag", "Data Scientist", etype="healthtech")]
    res = run_pipeline(rows, CFG, SNAP)
    assert CFG.hc_required_tracks == set()
    t = get(res, "tech", "B")
    assert t.stage_dropped is None and t.healthcare_flag is False and t.stratum == "main"  # kept, untagged
    assert get(res, "ehr", "B").healthcare_flag is True and get(res, "hs", "B").healthcare_flag is True
    assert get(res, "a_flag", "A").healthcare_flag is True


def test_healthcare_requirement_can_be_switched_back_on_per_track():
    strict = replace(CFG, hc_required_tracks={"B"})
    rows = [row("tech", "Data Analyst", etype="other", body="SQL and Tableau. 1+ years of experience."),
            row("ehr", "Data Analyst", etype="other", body="Analyze EHR data. 1+ years of experience."),
            row("a_other", "Data Scientist", etype="other")]
    res = run_pipeline(rows, strict, SNAP)
    t = get(res, "tech", "B")
    assert (t.stage_dropped, t.drop_reason) == ("healthcare", "no_healthcare_signal")
    assert get(res, "ehr", "B").stage_dropped is None
    assert get(res, "a_other", "A").stage_dropped is None  # only the listed tracks are affected


def test_cms_keyword_does_not_fire_on_content_management_system():
    r = run_pipeline([row("cms", "Software Engineer", body="Maintain our CMS and web stack. 1+ years of experience.")], CFG, SNAP)
    assert get(r, "cms", "C").healthcare_flag is False


def test_one_posting_can_land_in_several_tracks_and_forced_track_pins_one():
    rows = [row("both", "ML Engineer / Data Engineer", body="1+ years of experience."),
            row("pinned", "Data Analyst", forced="B", source="manual", etype="health_system", html=False,
                body="Report on quality measures. 1+ years of experience.")]
    res = run_pipeline(rows, CFG, SNAP)
    assert get(res, "both", "A").stage_dropped is None and get(res, "both", "C").stage_dropped is None
    assert [r.track for r in res if r.posting_id == "pinned"] == ["B"]


def test_dedupe_collapses_multi_location_clones_and_records_n_locations():
    same = "Join our platform team. Requires 1+ years of experience building services in Python and Go."
    rows = [row("d1", "Software Engineer", location="New York, NY", body=same),
            row("d2", "Software Engineer", location="Boston, MA", body=same),
            row("d3", "Software Engineer", location="Remote - US", body=same),
            row("d4", "Software Engineer", location="Boston, MA",
                body="Completely different role: mobile apps in Swift. Requires 1+ years of experience."),
            row("d5", "Software Engineer", location="Boston, MA", body=same, company="other-co")]
    res = run_pipeline(rows, CFG, SNAP)
    kept = [r for r in res if r.track == "C" and r.stage_dropped is None]
    assert sorted(r.posting_id for r in kept) == ["d1", "d4", "d5"]
    d1 = get(res, "d1", "C")
    assert d1.n_locations == 3 and json.loads(d1.locations_all) == ["Boston, MA", "New York, NY", "Remote - US"]
    d2 = get(res, "d2", "C")
    assert (d2.stage_dropped, d2.drop_reason, d2.text_clean) == ("dedupe", "duplicate_of:d1", None)
    assert get(res, "d4", "C").n_locations == 1


def test_pii_is_stripped_from_stored_text_and_counted():
    body = "Requires 1+ years of experience.\nRecruiter: Jane Doe, jane@corp.com, 610-555-0199"
    r = get(run_pipeline([row("pii", "Data Scientist", body=body)], CFG, SNAP), "pii", "A")
    assert "Jane" not in r.text_clean and "@" not in r.text_clean and "0199" not in r.text_clean
    assert json.loads(r.pii_stripped)["name"] == 1


def test_plain_text_manual_style_rows_work_and_run_is_deterministic():
    rows = [row("m1", "Data Analyst", html=False, source="manual", etype="payer",
                body="Analyze claims data and quality measures. 1+ years of experience.")]
    a, b = run_pipeline(rows, CFG, SNAP), run_pipeline(rows, CFG, SNAP)
    assert [x.model_dump() for x in a] == [x.model_dump() for x in b]
    assert get(a, "m1", "B").stage_dropped is None and "claims data" in get(a, "m1", "B").text_clean


def test_helpers():
    assert normalize_title("Software Engineer, New Grad (NYC) - 2027") == "software engineer new grad 2027"
    assert parse_dt("2026-11-05T10:00:00.000+00:00").year == 2026
    assert parse_dt("2026-11-05T10:00:00-05:00").hour == 15  # converted to UTC
    assert parse_dt("not a date") is None and parse_dt(None) is None


def test_unplaced_locations_are_kept_by_default_and_dropped_when_strict():
    rows = [row("h1", "Data Scientist", location="Hybrid", company="c-h1"),
            row("h2", "Data Scientist", location="Hybrid; New York, NY", company="c-h2")]
    res = run_pipeline(rows, CFG, SNAP)
    assert get(res, "h1", "A").stage_dropped is None and get(res, "h1", "A").geo_bucket == "unplaced"
    assert get(res, "h2", "A").geo_bucket == "nyc"
    strict = replace(CFG, geo=replace(CFG.geo, unplaced="drop"))
    res2 = run_pipeline(rows, strict, SNAP)
    assert get(res2, "h1", "A").stage_dropped == "geo" and get(res2, "h2", "A").stage_dropped is None
