
from jobskill.config import ROOT, load_yaml
from jobskill.process.geo import GeoRules, classify_location, split_locations
from jobskill.process.yoe import extract_yoe

RULES = GeoRules.from_config(load_yaml(ROOT / "config" / "filters.yaml")["geo"])


def bucket(loc):
    return classify_location(loc, RULES)[0]


def test_preferred_metros_are_still_tagged():
    cases = {
        "Boston, MA": "boston", "Cambridge, MA": "boston", "Cambridge, Massachusetts": "boston",
        "Waltham, MA": "boston", "New York, NY": "nyc", "New York": "nyc", "NYC": "nyc",
        "Brooklyn, NY": "nyc", "Jersey City, NJ": "nyc", "Princeton, NJ": "nyc",
        "Philadelphia, PA": "philadelphia", "Allentown, PA": "philadelphia",
        "Bethlehem, PA": "philadelphia", "Wilmington, DE": "philadelphia",
        "Washington, DC": "dc", "Arlington, VA": "dc", "McLean, VA": "dc", "Bethesda, MD": "dc",
    }
    for loc, expected in cases.items():
        assert bucket(loc) == expected, loc


def test_any_us_location_is_kept_with_a_us_bucket():
    cases = {
        "Chicago": "us_other", "Austin, TX": "us_other", "Seattle, WA": "us_other",
        "San Francisco, California": "us_other", "Bay Area, CA, United States of America": "us_other",
        "Portland, OR": "us_other", "Atlanta, GA": "us_other", "Denver, Colorado": "us_other",
        "Washington State": "us_other", "New Mexico": "us_other", "Pittsburgh, PA": "us_other",
        "Dallas, Texas, United States": "us_other", "United States": "us_other",
        "Remote - US": "us_remote", "Remote, United States": "us_remote",
        "Remote - Canada; Remote - US": "us_remote", "Remote; New York, NY": "nyc",
        "San Francisco, CA; Boston, MA; Seattle, WA": "boston",  # preferred metro wins the label
    }
    for loc, expected in cases.items():
        assert bucket(loc) == expected, loc


def test_non_us_locations_are_dropped():
    for loc in ["Bengaluru, India", "Singapore", "Dublin", "London", "Tokyo, Japan", "Dublin, Ireland",
                "Remote Canada", "Remote - Canada", "London, United Kingdom", "Toronto, ON", "Berlin, DE",
                "Tel Aviv, IL", "Cambridge, UK", "Cambridge, United Kingdom", "Remote (EMEA)",
                "Remote - India", "Vienna, Austria", "Sao Paulo, Brazil", "Mexico City"]:
        assert bucket(loc) is None, loc


def test_no_location_is_dropped_and_unplaced_follows_the_policy():
    assert bucket("") is None and bucket(None) is None and bucket("   ") is None
    assert bucket("Hybrid") == "unplaced" and bucket("Remote") == "us_remote"
    assert bucket("Distributed") == "us_remote" and bucket("Remote (Americas)") == "us_remote"
    strict = dict(load_yaml(ROOT / "config" / "filters.yaml")["geo"], unplaced="drop")
    sr = GeoRules.from_config(strict)
    assert classify_location("Hybrid", sr)[0] is None and classify_location("Remote", sr)[0] is None
    assert classify_location("Austin, TX", sr)[0] == "us_other"  # evidence still wins


def test_state_code_is_weak_evidence_and_loses_to_non_us_evidence():
    assert bucket("Springfield, IL") == "us_other"       # code alone: US
    assert bucket("Tel Aviv, IL") is None                # code + non-US city: not US
    assert bucket("Bangalore, IN") is None
    assert bucket("Berlin, DE") is None                  # DE is deliberately not a state code
    assert bucket("Remote, CA") == "us_remote"           # known ambiguity (California vs Canada)


def test_multi_location_counts():
    assert classify_location("Remote; New York, NY", RULES) == ("nyc", 2)
    assert classify_location("San Francisco, CA; Boston, MA; Seattle, WA", RULES) == ("boston", 3)
    assert split_locations("A | B ; C") == ["A", "B", "C"]


def test_yoe_patterns():
    cases = [
        ("Requires 3+ years of experience in Python.", 3, 3),
        ("2-4 years of relevant experience", 2, 2),
        ("2 to 4 years experience preferred", 2, 2),
        ("Minimum of 1 year of experience", 1, 1),
        ("at least three years of professional experience", 3, 3),
        ("0-2 years of experience", 0, 0),
        ("5 or more years of experience", 5, 5),
        ("2+ years of Python experience and 5+ years of leadership experience", 2, 5),
        ("BS plus 5 years experience, or MS plus 3 years experience", 3, 5),
    ]
    for text, lo, hi in cases:
        r = extract_yoe(text)
        assert (r.min_yoe, r.max_mention) == (lo, hi), text


def test_yoe_ignores_years_not_about_experience_and_absurd_values():
    for text in ["Founded 15 years ago, we are growing fast.", "We have operated for 25 years.",
                 "No experience required.", "Join our 5 year plan", ""]:
        assert extract_yoe(text).min_yoe is None, text
    assert extract_yoe("30 years of experience").min_yoe is None
