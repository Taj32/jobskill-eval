import xml.etree.ElementTree as ET

from jobskill.dashboard import core, figures, summary
from tests.dashboard_fixtures import make_bundle

NS = "{http://www.w3.org/2000/svg}"


def test_private_summary_is_plain_english_with_the_numbers_from_the_data():
    t = summary.build_summary(make_bundle(True))
    for needle in ("# JobSkillEval in plain English", "I collected 27,475 public job postings from 190 companies", "kept 566 entry-level US postings",
                   "weak structure in A, B and C",
                   "Of the skills I labelled that my dictionary knows, **plain keyword search** found 93% but was right only 71%",
                   "**The language model** was right 93% of the time but found 66%", "F1) was 0.499 with examples versus 0.502 without",
                   "made no measurable difference", "**1 was a true invention**", "about 0.5% of everything it said (at most 2.3%",
                   "rejected 5.5% of the skills", "Only 61% of the skills the model found are in the dictionary",
                   "Role family B has under 60 postings", "## Glossary", "## What I would do next"):
        assert needle in t, needle


def test_a_gap_is_a_real_gap_and_zero_gap_skills_never_appear_as_gaps():
    t = summary.build_summary(make_bundle(True))
    gaps = t[t.index("### My biggest gaps"):t.index("### What to build next")]
    assert "| python |" not in gaps and "| 8 | python" not in gaps                  # python is fully covered (have 2): gap 0
    assert "| aws |" in gaps and "(8.3-16.9)" in gaps                               # the real aws interval is shown
    b = make_bundle(True)
    assert all(d["gap"] > 0 for d in summary.gap_rows(b, "A"))


def test_overlapping_top_two_gaps_and_small_tracks_are_called_out_honestly():
    t = summary.build_summary(make_bundle(True))
    assert "overlap within their margins of error: their order means nothing" in t
    assert "With only 36 postings the margins are wide" in t and "_Only 36 postings, so the ordering here is rough._" in t


def test_the_headline_cross_family_gap_is_the_most_widespread_then_the_largest():
    b = make_bundle(True)
    cross = summary.cross_track(b)
    first = next(iter(cross))
    assert len(cross[first]["tracks"]) == max(len(h["tracks"]) for h in cross.values())
    tied = [s for s, h in cross.items() if len(h["tracks"]) == len(cross[first]["tracks"])]
    assert first == max(tied, key=lambda s: cross[s]["total"])                      # ties broken by total size, not alphabet
    assert f"**{first}** is a top-10 gap in {len(cross[first]['tracks'])} of 3 role families, the most widespread gap I found" in summary.build_summary(b)


def test_projects_with_no_value_are_not_listed_and_robustness_is_reported():
    t = summary.build_summary(make_bundle(True))
    proj = t[t.index("### What to build next"):t.index("### How good")]
    assert "Deploy an existing project on AWS with CI/CD" in proj and "| 0.0 |" not in proj
    assert "if my estimates are off" in proj and "%" in proj
    assert "As a rule of thumb" in proj


def test_public_summary_has_no_personal_ratings_gaps_or_projects_but_has_demand():
    pub = make_bundle(False)
    t = summary.build_summary(pub, image_prefix=None)
    for banned in ("My biggest gaps", "What to build next", "I have |", "gaps_C.svg"):
        assert banned not in t, banned
    assert "The most requested skills are, by role family:" in t and "### What employers ask for" in t
    assert "![" not in t                                                            # no image links without a prefix
    with_images = summary.build_summary(pub, image_prefix="figures/")
    assert "![Most requested skills, role family A](figures/demand_A.svg)" in with_images and "gaps_C.svg" not in with_images
    assert "My biggest gaps" not in summary.build_summary(make_bundle(True), public=True)       # a private bundle can still publish the public view


def test_kappa_replaces_the_placeholder_when_available_and_next_steps_adapt():
    b = make_bundle(True)
    assert "have not yet re-labelled" in summary.build_summary(b) and "Re-label the 15 repeat postings" in summary.build_summary(b)
    b.eval["kappa"] = {"relabel_postings_done": 15, "headline": {"kappa_presence": 0.71, "kappa_requirement": 0.55}}
    t = summary.build_summary(b)
    assert "kappa) was 0.71 on which skills are present and 0.55 on how strongly" in t
    assert "have not yet re-labelled" not in t and "Re-label the 15 repeat postings" not in t


def test_the_summary_degrades_gracefully_with_missing_pieces():
    empty = core.Bundle(path=None, meta={"private": True})
    t = summary.build_summary(empty)
    assert "# JobSkillEval in plain English" in t and "## Glossary" in t
    b = make_bundle(True)
    b.eval, b.projects, b.funnel = {}, {}, {}
    t = summary.build_summary(b)
    assert "How good is the AI" not in t and "What to build next" not in t and "My biggest gaps" in t


def test_figure_set_contents_depend_on_privacy_and_every_figure_is_valid_svg():
    priv = figures.figure_set(make_bundle(True))
    assert {"demand_A.svg", "gaps_A.svg", "projects_C.svg", "heatmap_demand.svg", "extractors_closed.svg", "extractors_open.svg",
            "audit.svg", "funnel.svg"} <= set(priv)
    pub = figures.figure_set(make_bundle(False))
    assert not any(n.startswith(("gaps_", "projects_")) for n in pub) and "demand_A.svg" in pub and "audit.svg" in pub
    assert not any(n.startswith(("gaps_", "projects_")) for n in figures.figure_set(make_bundle(True), public=True))
    for name, svg in priv.items():
        root = ET.fromstring(svg)                                                    # every figure parses as XML
        assert root.tag == NS + "svg" and root.find(NS + "title") is not None, name
    assert figures.figure_set(core.Bundle(path=None)) == {}


def test_figures_show_the_right_numbers():
    b = make_bundle(True)
    texts = lambda svg: [e.text for e in ET.fromstring(svg).iter(NS + "text")]  # noqa: E731
    gaps = texts(figures.gap_chart(b, "C"))
    assert "c++" in gaps and "21.8   have 0.5" in gaps and "python" not in gaps and "have 0" not in gaps
    heat = texts(figures.demand_heatmap(b))
    assert {"aws", "c++", "excel", "Role family A", "Role family C"} <= set(heat)
    closed = texts(figures.extractor_chart(b, "closed"))
    assert {"E0 keyword search", "E2 language model", "0.93", "0.66", "0.81"} <= set(closed)
    assert any("37%" in s for s in texts(figures.extractor_chart(b, "open")))
    audit = texts(figures.audit_chart(b))
    assert any("1 of 30 was a fabrication" in s for s in audit)
    assert "Role family B" in texts(figures.funnel_chart(b)) and "36" in texts(figures.funnel_chart(b))
    proj = texts(figures.projects_chart(b, "B"))
    assert not any("0.0" in s for s in proj if s and s[0].isdigit())                 # zero-value projects are not charted


def test_model_card_and_data_statement_carry_the_real_numbers_and_the_safety_statements():
    from jobskill.dashboard import docs
    b = make_bundle(True)
    mc = docs.model_card(b)
    for needle in ("# Model card: the skill extractors", "Not intended for:** screening, ranking or rejecting applicants",
                   "| E2 language model (zero-shot)", "0.931 (0.89-0.97)", "I judged 30 of the 59 false positives",
                   "**Not in the posting at all**: 1 (3%", "Fabrications are about 0.5% of all predictions (at most 2.3%",
                   "has not been measured yet", "no fairness evaluation across demographic groups"):
        assert needle in mc, needle
    ds = docs.data_statement(b)
    for needle in ("27,475 postings from 190 companies", "LinkedIn, Indeed and Glassdoor are never used", "Ashby", "one request per second",
                   "| A | 5,307 | 181 | 69 | 57 |", "Role family B is small", "(36 postings)", "Dictionary coverage 61%"):
        assert needle in ds, needle
    assert "kappa 0.71" in docs.model_card(_with_kappa(b))
    bare = core.Bundle(path=None)
    assert "# Model card" in docs.model_card(bare) and "# Data statement" in docs.data_statement(bare)


def _with_kappa(b):
    b.eval["kappa"] = {"relabel_postings_done": 15, "headline": {"kappa_presence": 0.71}}
    return b
