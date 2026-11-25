from jobskill.process.funnel import TARGET_MAIN, remaining_after, render_markdown, summarize


def r(stage=None, source="greenhouse", stratum=None, **kw):
    base = dict(track="A", source=source, stage_dropped=stage, drop_reason=None, stratum=stratum,
                geo_bucket=None, healthcare_flag=False, location="Boston, MA", title="T")
    base.update(kw)
    return base


ROWS = (
    [r("date")] * 3 + [r("geo", location="San Francisco, CA")] * 2 + [r("geo", location="United States")] * 5
    + [r("title_include", title="Data Science Lead")] + [r("title_include", title="Barista")]
    + [r("title_exclude", drop_reason="excluded:senior")] * 2
    + [r("healthcare")] + [r("dedupe", source="lever")]
    + [r(None, stratum="main", geo_bucket="boston")] * 4 + [r(None, source="manual", stratum="main", geo_bucket="nyc", healthcare_flag=True)]
    + [r(None, stratum="stretch")] + [r(None, stratum="internship")]
)


def test_remaining_counts_are_monotonic_and_drops_sum_to_raw_minus_final():
    s = summarize(ROWS)
    rem = [st["remaining"] for st in s["stages"]]
    assert rem == sorted(rem, reverse=True)
    assert s["raw"] == len(ROWS) == 23
    assert sum(st["dropped"] for st in s["stages"]) == s["raw"] - s["final"] == 23 - 7
    assert [st["remaining"] for st in s["stages"]][:2] == [20, 13]  # after date (23-3), after geo (20-7)
    assert len(remaining_after(ROWS, "dedupe")) == s["final"] == 7


def test_strata_sources_and_breakdowns():
    s = summarize(ROWS)
    assert s["strata"] == {"main": 5, "stretch": 1, "internship": 1}
    assert s["main_source"] == {"greenhouse": 4, "manual": 1}
    assert s["main_geo"] == {"boston": 4, "nyc": 1}
    assert s["main_healthcare"] == {False: 4, True: 1}
    assert s["collapsed"] == 1
    assert s["sources"] == ["greenhouse", "lever", "manual"]


def test_diagnostics_top_locations_and_hinted_titles():
    s = summarize(ROWS, ["lead", "scien"])
    assert s["geo_dropped_locations"][0] == ("United States", 5)
    assert s["dropped_title_candidates"] == ["Data Science Lead"]  # Barista has no hint word
    assert s["exclude_reasons"] == [("excluded:senior", 2)]


def test_markdown_reports_shortfall_and_meets():
    short = render_markdown("A", "MLE / DS / AI Engineer", "2026-11-24", summarize(ROWS))
    assert f"Main-stratum postings: 5 (target {TARGET_MAIN}): SHORT by {TARGET_MAIN - 5}" in short
    assert "| Raw (fetched + manual) | 23 |" in short and "United States: 5" in short
    big = [r(None, stratum="main") for _ in range(TARGET_MAIN)]
    assert "MEETS" in render_markdown("C", "SWE", "2026-11-24", summarize(big))


def test_empty_track_does_not_crash():
    assert "Main-stratum postings: 0" in render_markdown("B", "x", "2026-11-24", summarize([]))


def test_composition_diagnostics_concentration_yoe_and_titles():
    main = (
        [r(None, stratum="main", company_id="big", title="Software Engineer", min_yoe=2, early_career_signal=True)] * 6
        + [r(None, stratum="main", company_id="small", title="Data Engineer", min_yoe=None, early_career_signal=False)] * 2
        + [r(None, stratum="stretch", company_id="big", title="Software Engineer", min_yoe=5)]  # not counted
    )
    c = summarize(main)["composition"]
    assert c["n_main"] == 8 and c["companies"] == 2
    assert c["top_companies"][0] == ("big", 6, 0.75)
    assert (c["yoe_stated"], c["early_signal"]) == (6, 6)
    assert c["top_titles"][0] == ("Software Engineer", 6)
    md = render_markdown("C", "SWE", "2026-11-24", summarize(main))
    assert "big: 6 (75%)" in md and "not stated: 2 (25%)" in md and "Evenly spaced sample" in md


def test_composition_works_for_rows_without_the_new_keys_and_for_empty():
    assert summarize(ROWS)["composition"]["n_main"] == 5  # old-shaped dict rows still work
    assert "No main-stratum postings." in render_markdown("B", "x", "2026-11-24", summarize([]))


def test_title_sample_is_evenly_spaced_and_capped_at_25():
    rows = [r(None, stratum="main", title=f"Title {i:03d}") for i in range(100)]
    sample = summarize(rows)["composition"]["title_sample"]
    assert len(sample) == 25 and sample[0] == "Title 000" and sample[1] == "Title 004"
