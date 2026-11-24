from jobskill.fetch.ats import AtsRef, detect_ats, strip_tracking
from jobskill.util import normalize_name, slugify, unescape_stable


def test_slugify_and_normalize():
    assert slugify("Johnson & Johnson") == "johnson-and-johnson"
    assert slugify("St. Luke's University Health Network") == "st-luke-s-university-health-network"
    assert normalize_name("Baz Inc.") == "baz"
    assert normalize_name("Dana-Farber Cancer Institute") == "dana farber cancer institute"


def test_unescape_stable_handles_double_escaping():
    assert unescape_stable("&lt;p&gt;a &amp;amp; b&lt;/p&gt;") == "<p>a & b</p>"
    assert unescape_stable("plain") == "plain"


def test_detect_greenhouse_variants():
    assert detect_ats("https://boards.greenhouse.io/exampleco/jobs/123") == AtsRef("greenhouse", "exampleco")
    assert detect_ats("https://job-boards.greenhouse.io/FooLabs/jobs/1?utm_source=x") == AtsRef("greenhouse", "FooLabs")
    assert detect_ats("https://boards.greenhouse.io/embed/job_board?for=bazinc&token=1") == AtsRef("greenhouse", "bazinc")
    assert detect_ats("https://job-boards.eu.greenhouse.io/eucorp/jobs/1") == AtsRef("greenhouse", "eucorp", "eu")
    assert detect_ats("https://boards.greenhouse.io/") is None


def test_detect_lever_ashby_keep_token_case():
    assert detect_ats("https://jobs.lever.co/AcmeAI/abc-123") == AtsRef("lever", "AcmeAI")
    assert detect_ats("https://jobs.eu.lever.co/eusite/abc") == AtsRef("lever", "eusite", "eu")
    assert detect_ats("https://jobs.ashbyhq.com/Ashby/3f2b9c1e-0000-4000-8000-000000000000") == AtsRef("ashby", "Ashby")
    assert detect_ats("https://www.jobs.ashbyhq.com/acme/embed") == AtsRef("ashby", "acme")


def test_detect_manual_and_unknown():
    assert detect_ats("https://examplecorp.wd5.myworkdayjobs.com/en-US/ext/job/x").ats == "manual"
    assert detect_ats("https://careers-foo.icims.com/jobs/1").ats == "manual"
    assert detect_ats("https://www.company.com/careers?gh_jid=99").ats == "manual"
    assert detect_ats("https://www.company.com/careers/1") is None
    assert detect_ats("not a url") is None


def test_strip_tracking_keeps_real_params():
    url = "https://jobs.lever.co/x/1?utm_source=Simplify&ref=Simplify&lever-source=a&team=eng"
    assert strip_tracking(url) == "https://jobs.lever.co/x/1?team=eng"
    assert strip_tracking("https://a.com/p") == "https://a.com/p"
