import re

from jobskill.config import ROOT, load_yaml
from jobskill.process.pipeline import load_pipeline_config

CFG = load_pipeline_config(ROOT / "config")


def matches(track, title):
    return any(p.search(title) for p in CFG.tracks[track].include)


def test_track_titles_positive_and_negative():
    yes = {
        "A": ["Machine Learning Engineer I", "ML Engineer", "AI Engineer, New Grad", "Associate Data Scientist",
              "Applied Scientist", "NLP Engineer", "Forward Deployed AI Engineer", "AI Evaluation Engineer",
              "Responsible AI Analyst", "Clinical AI Engineer", "Research Engineer, Alignment",
              "AI/ML Engineer", "ML/AI Engineer", "AI Software Engineer", "Data Science Analyst"],
        "B": ["Data Analyst I", "Clinical Data Analyst", "Health Informatics Analyst", "Population Health Analyst",
              "Research Data Analyst", "Quality Analyst", "Outcomes Analyst", "Associate Application Analyst (Epic)",
              "Feasibility Analyst", "Healthcare Economics Analyst"],
        "C": ["Software Engineer, New Grad", "Software Engineer I", "Backend Engineer", "Data Engineer I",
              "Analytics Engineer", "SDET", "Software Development Engineer", "Technology Development Program",
              "Full Stack Engineer", "Android Engineer, Social", "iOS Engineer", "Frontend Engineer",
              "Backend / API Engineer, Radar", "Web Developer"],
    }
    no = {
        "A": ["Software Engineer", "Account Executive", "Data Analyst", "Recruiter, AI Team", "AI Enablement Engineer",
              "AI Policy Lead"],
        "B": ["Software Engineer", "Machine Learning Engineer", "Financial Analyst", "Account Executive"],
        "C": ["Data Analyst", "Machine Learning Engineer", "Sales Engineer", "Product Designer", "Compiler Engineer",
              "Cybersecurity Engineer", "IT Support Engineer", "ASIC Engineer", "Data Center Engineer",
              "Data Security Engineer", "Developer Advocate"],
    }
    for track, titles in yes.items():
        for t in titles:
            assert matches(track, t), (track, t)
    for track, titles in no.items():
        for t in titles:
            assert not matches(track, t), (track, t)


def test_exclude_regex_matches_spec_terms():
    for t in ["Senior Engineer", "Sr. Engineer", "Staff Engineer", "Principal Scientist", "Lead Data Scientist",
              "Engineering Manager", "Director of Data", "Head of AI", "Solutions Architect", "VP Engineering"]:
        assert CFG.exclude.search(t), t
    for t in ["Software Engineer I", "Associate Data Scientist", "Leader Program Coordinator"]:
        assert not CFG.exclude.search(t), t
    assert CFG.roman.search("Engineer II") and CFG.roman.search("Engineer III") and not CFG.roman.search("Engineer I")


def test_every_configured_pattern_compiles():
    def flat(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, list):
            for i in x:
                yield from flat(i)
        elif isinstance(x, dict):
            for v in x.values():
                yield from flat(v)
    for name in ("tracks.yaml", "filters.yaml"):
        for s in flat(load_yaml(ROOT / "config" / name)):
            re.compile(s)
