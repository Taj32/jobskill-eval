from pathlib import Path

import pytest

from jobskill.config import ROOT
from jobskill.extract.e0 import E0Extractor
from jobskill.extract.evidence import check_evidence, normalize_for_match
from jobskill.extract.normalize import Dictionary, DictionaryError, Entry
from jobskill.extract.schema import EXTRACTION_SCHEMA, validate_payload

DICT = Dictionary.load(ROOT / "tests" / "fixtures" / "skills_seed.yaml")
FIX = Path(__file__).parent / "fixtures"


# ---------------- evidence guard ----------------
TEXT = "About us\n- Proficiency in Python and SQL.\n- Experience with \u201cPyTorch\u201d \u2013 a plus.\nWe offer  great   benefits."
TN = normalize_for_match(TEXT)


def test_evidence_accepts_verbatim_and_tolerates_quote_dash_case_whitespace_bullets():
    assert check_evidence("Proficiency in Python and SQL.", "Python", TN) == (True, None)
    assert check_evidence('Experience with "PyTorch" - a plus.', "pytorch", TN) == (True, None)  # straightened
    assert check_evidence("- Proficiency in Python and SQL.", "SQL", TN)[0]                      # bullet in quote
    assert check_evidence("We offer great benefits", "benefits", TN)[0]                          # whitespace


def test_evidence_rejections_have_reasons():
    assert check_evidence("Proficiency in Rust and Go", "Rust", TN) == (False, "quote_not_in_text")
    assert check_evidence("Proficiency in Python and SQL.", "Kubernetes", TN) == (False, "surface_not_in_quote")
    assert check_evidence("", "Python", TN) == (False, "empty_quote")
    assert check_evidence("   ", "Python", TN) == (False, "empty_quote")
    assert check_evidence("x" * 201, "x", TN) == (False, "quote_too_long")
    assert check_evidence("Proficiency in Python", "", TN) == (False, "surface_not_in_quote")


def test_evidence_tolerates_unicode_hyphens_soft_hyphens_and_boundary_punctuation():
    text = normalize_for_match("We need cross\u2011functional experience and fault\u00adtolerant systems. Skills: Python;")
    assert check_evidence("cross-functional experience", "cross-functional", text) == (True, None)   # U+2011 vs "-"
    # a soft hyphen is an invisible hyphenation hint inside a word: it is dropped on both sides
    assert check_evidence("faulttolerant systems", "faulttolerant", text)[0]
    assert check_evidence("fault\u00adtolerant systems", "fault\u00adtolerant", text)[0]
    assert check_evidence("Skills: Python", "Python", text)[0]
    assert check_evidence("(Skills: Python.)", "Python", text)[0]                                      # edge punctuation
    assert check_evidence("...Skills: Python;", "Python", text)[0]
    assert check_evidence(" - . ", "Python", text) == (False, "quote_not_in_text")                   # only punctuation
    hands = normalize_for_match("We want hands-on experience with image modalities (SAR, IR).")
    assert check_evidence("Hands on experience with image modalities (SAR, IR)", "SAR", hands)[0]  # hyphen vs space
    assert check_evidence("hands-on experience", "hands-on", hands)[0]
    assert normalize_for_match("2-4 years of C++") == normalize_for_match("2 4 years of c++")
    # still strict inside the quote: merged bullets / reworded text do not pass
    assert check_evidence("cross-functional, fault-tolerant", "cross-functional", text)[0] is False
    assert check_evidence("experience with fault tolerance", "fault", text)[0] is False


# ---------------- schema ----------------
def _all_objects(node):
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield node
        for v in node.values():
            yield from _all_objects(v)
    elif isinstance(node, list):
        for v in node:
            yield from _all_objects(v)


def test_schema_is_strict_mode_compatible():
    objs = list(_all_objects(EXTRACTION_SCHEMA))
    assert len(objs) == 2
    for o in objs:  # Groq strict mode: every property required, no extra properties
        assert o["additionalProperties"] is False
        assert sorted(o["required"]) == sorted(o["properties"])
    assert EXTRACTION_SCHEMA["properties"]["min_yoe"]["type"] == ["integer", "null"]


def good_payload(**over):
    p = {"title_normalized": "data scientist", "seniority": "entry", "min_yoe": 1, "max_yoe": None,
         "degree_req": "bachelors", "sponsorship_note": None,
         "skills": [{"surface": "Python", "canonical_guess": "python", "category": "language",
                     "requirement": "required", "evidence_quote": "Proficiency in Python."}]}
    p.update(over)
    return p


def test_validate_payload_accepts_good_and_rejects_every_kind_of_bad():
    res, probs = validate_payload(good_payload())
    assert probs == [] and res.skills[0].surface == "Python" and res.min_yoe == 1 and res.max_yoe is None
    bad = {
        "not a dict": [],
        "missing key": {k: v for k, v in good_payload().items() if k != "skills"},
        "bad seniority": good_payload(seniority="junior"),
        "bad degree": good_payload(degree_req="mba"),
        "yoe as string": good_payload(min_yoe="3"),
        "yoe as bool": good_payload(min_yoe=True),
        "skills not list": good_payload(skills="python"),
        "skill missing field": good_payload(skills=[{"surface": "x"}]),
        "skill bad category": good_payload(skills=[dict(good_payload()["skills"][0], category="vibes")]),
        "skill bad requirement": good_payload(skills=[dict(good_payload()["skills"][0], requirement="must")]),
        "skill non-string": good_payload(skills=[dict(good_payload()["skills"][0], surface=3)]),
    }
    for name, payload in bad.items():
        r, p = validate_payload(payload)
        assert r is None and p, name


# ---------------- dictionary ----------------
def test_shipped_dictionary_is_valid_and_covers_every_truth_file_skill():
    """The ONLY test that reads the live, user-edited dictionary (the rest use a frozen seed copy)."""
    live = Dictionary.load(ROOT / "config" / "skills.yaml")
    names = (FIX / "truth_canonicals.txt").read_text(encoding="utf-8").split()
    truth = [ln for ln in (FIX / "truth_canonicals.txt").read_text(encoding="utf-8").splitlines() if ln]
    assert len(truth) == 66 and names
    missing = [t for t in truth if t not in live.entries]
    assert not missing, f"truth skills missing from config/skills.yaml (their `have` would never apply): {missing}"


def test_normalize_cases():
    cases = {"Python 3.11": "python", "python3": "python", "PyTorch": "pytorch", "k8s": "kubernetes",
             "Postgres": "postgresql", "scikit learn": "scikit-learn", "CI/CD": "ci/cd",
             "Node.js": "node.js", "HuggingFace": "hugging face transformers", "Amazon S3": "s3",
             "Databases": "databases", "Docker Compose": "docker", "GCP": "google cloud", "": None,
             "totally unknown skill": None}
    for surface, expected in cases.items():
        assert DICT.normalize(surface) == expected, surface


def test_hyphens_count_as_spaces_and_new_aliases_resolve():
    for surface, canon in {"event-driven architectures": "message queues", "Event Driven Architecture": "message queues",
                           "scikit learn": "scikit-learn", "fine tuning": "fine-tuning", "ci/cd pipelines": "ci/cd",
                           "APIs": "rest apis", "Claude Code": "ai coding assistants", "ROS 2": "ros",
                           "dsp algorithms": "signal processing", "agentic AI systems": "ai agents",
                           "telemetry": "observability", "I2C": "i2c", "Ethernet": "networking"}.items():
        assert DICT.normalize(surface) == canon, surface


def test_compound_surfaces_split_only_when_every_part_resolves():
    assert DICT.normalize_all("C/C++") == ["c", "c++"]
    assert DICT.normalize_all("javascript/typescript") == ["javascript", "typescript"]
    assert DICT.normalize_all("TypeScript/JavaScript") == ["typescript", "javascript"]
    assert DICT.normalize_all("sql and nosql databases") == ["sql", "nosql"]
    assert DICT.normalize_all("ci/cd") == ["ci/cd"] and DICT.normalize_all("html/css") == ["html/css"]  # direct match wins
    assert DICT.normalize_all("R&D") == []                    # "r" resolves but "d" does not: do not guess
    assert DICT.normalize_all("python/foo") == []
    assert DICT.normalize_all("python, python") == ["python"] and DICT.normalize_all("") == []


def test_ancestors_and_hierarchy():
    assert DICT.ancestors("sagemaker") == ["aws"]
    assert DICT.ancestors("clarity") == ["epic"]
    assert DICT.ancestors("pyspark") == ["spark"]
    assert DICT.ancestors("langgraph") == ["langchain"]
    assert DICT.ancestors("keras") == ["tensorflow", "python"] and DICT.ancestors("python") == []
    assert DICT.category("aws") == "cloud" and DICT.category("communication") == "soft"


def test_dictionary_validation_reports_every_problem():
    entries = [
        Entry("a", "language", ["x"]), Entry("b", "language", ["x"]),               # alias clash
        Entry("c", "nonsense"), Entry("d", "tool", parent="ghost"),                 # bad category / parent
        Entry("e", "tool", parent="f"), Entry("f", "tool", parent="e"),             # cycle
        Entry("a", "tool"),                                                         # duplicate canonical
    ]
    with pytest.raises(DictionaryError) as exc:
        Dictionary(entries)
    msg = "\n".join(exc.value.problems)
    for needle in ("duplicate canonical 'a'", "claimed by both", "bad category", "unknown parent 'ghost'", "cycle"):
        assert needle in msg, needle


# ---------------- E0 ----------------
JD = """About the role
We build ML systems. You will excel in a fast-paced team; R&D heavy, go to market early.

Requirements
- 2+ years of experience with Python, SQL and C++.
- Experience with Node.js or React.
- Familiarity with Kubernetes (k8s).
- Strong command of Excel and Apache Spark.

Preferred qualifications
- PyTorch and AWS SageMaker experience
- Tableau
"""


def e0():
    return {m.canonical: m for m in E0Extractor(DICT).extract(JD)}


def test_e0_finds_skills_with_section_based_requirement():
    got = e0()
    for canon in ("python", "sql", "c++", "node.js", "react", "excel", "spark"):
        assert got[canon].requirement == "required", canon
    for canon in ("pytorch", "sagemaker", "aws", "tableau", "kubernetes"):  # kubernetes: "Familiarity" cue
        assert got[canon].requirement == "preferred", canon
    assert got["python"].evidence_quote.startswith("- 2+ years") and got["python"].evidence_ok


def test_e0_does_not_fire_on_ordinary_words_or_single_letters():
    got = e0()
    for bad in ("r", "c", "go", "swift", "julia"):
        assert bad not in got, bad
    texts = ["We excel in teams and spark curiosity. Go to market.", "R&D and C-suite", "pythonic style"]
    for t in texts:
        assert not E0Extractor(DICT).extract(t), t


def test_e0_phrases_for_ambiguous_languages_and_longest_alias_wins():
    ex = E0Extractor(DICT)
    got = {m.canonical for m in ex.extract("Use R programming and the C programming language; Golang services; PySpark jobs.")}
    assert {"r", "c", "go", "pyspark"} <= got and "spark" not in got  # PySpark is not Spark
    assert {m.canonical for m in ex.extract("Experience with SAS and Oracle and HEDIS.")} == {"sas", "oracle", "hedis"}


def test_e0_keeps_the_strongest_requirement_per_skill():
    text = "Requirements\n- Python\nPreferred\n- Python and Docker"
    got = {m.canonical: m.requirement for m in E0Extractor(DICT).extract(text)}
    assert got == {"python": "required", "docker": "preferred"}


def test_guard_matches_the_surface_as_whole_words_not_inside_longer_words():
    from jobskill.extract.evidence import check_evidence, normalize_for_match
    quote = "Experience performing exploratory data analysis on structured and unstructured data"
    text = normalize_for_match(quote)
    assert check_evidence(quote, "unstructured data", text) == (True, None)
    assert check_evidence(quote, "structured data", text) == (False, "surface_not_in_quote")   # only inside "unstructured"
    assert check_evidence(quote, "structured", text) == (True, None)                           # a real whole word
    for q, surface in [("We use C++ and Node.js daily", "C++"), ("We use C++ and Node.js daily", "Node.js"),
                       ("Skills: .NET, C#, and SQL Server", ".NET"), ("Skills: .NET, C#, and SQL Server", "C#"),
                       ("Hands-on experience with CI/CD pipelines", "CI/CD"), ("Experience with APIs", "APIs")]:
        assert check_evidence(q, surface, normalize_for_match(q)) == (True, None), (q, surface)
    assert check_evidence("Experience with Pythonic style", "Python", normalize_for_match("Experience with Pythonic style"))[0] is False
