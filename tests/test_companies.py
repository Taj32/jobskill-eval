import pytest

from jobskill.companies import load_companies, save_resolutions, track_summary
from jobskill.config import ROOT, ConfigError
from jobskill.models import Resolution

REAL = ROOT / "config" / "companies.yaml"


def write(tmp_path, text):
    p = tmp_path / "companies.yaml"
    p.write_text(text, encoding="utf-8")
    return p


YAML = """
manual_types: [health_system]
companies:
  - {name: Alpha Health, tracks: [A, B], employer_type: healthtech}
  - {name: Beta Hospital, tracks: [B], employer_type: health_system}
  - {name: Gamma, tracks: [C], employer_type: other, ats: manual}
  - {name: Delta, tracks: [C], employer_type: other}
"""


def test_defaults_and_precedence(tmp_path):
    tokens = tmp_path / "tokens.yaml"
    save_resolutions(tokens, [
        Resolution(company_id="alpha-health", ats="greenhouse", token="alpha", source="seed", status="accepted"),
        Resolution(company_id="beta-hospital", ats="lever", token="beta", source="probe", status="review"),
        Resolution(company_id="gamma", ats="ashby", token="gamma", source="probe", status="accepted"),
    ])
    cs = {c.company_id: c for c in load_companies(write(tmp_path, YAML), tokens)}
    assert (cs["alpha-health"].ats, cs["alpha-health"].token) == ("greenhouse", "alpha")
    assert cs["beta-hospital"].ats == "manual"            # review ignored, type default applies
    assert cs["gamma"].ats == "manual"                    # explicit override beats resolution
    assert cs["delta"].ats == "unresolved"
    cs2 = {c.company_id: c for c in load_companies(write(tmp_path, YAML), tokens, include_review=True)}
    assert (cs2["beta-hospital"].ats, cs2["beta-hospital"].token) == ("lever", "beta")


def test_track_summary(tmp_path):
    summary = track_summary(load_companies(write(tmp_path, YAML)))
    assert summary["B"] == {"total": 2, "with_token": 0, "manual": 1, "unresolved": 1}
    assert summary["C"]["manual"] == 1 and summary["C"]["unresolved"] == 1


@pytest.mark.parametrize("bad", [
    "companies:\n  - {name: X, tracks: [Z]}\n",
    "companies:\n  - {name: X, tracks: []}\n",
    "companies:\n  - {name: X, tracks: [A], ats: nope}\n",
    "companies:\n  - {name: X, tracks: [A]}\n  - {name: x, tracks: [B]}\n",
    "nothing: here\n",
])
def test_invalid_config_rejected(tmp_path, bad):
    with pytest.raises(ConfigError):
        load_companies(write(tmp_path, bad))


def test_shipped_companies_yaml_is_valid_and_big_enough():
    cs = load_companies(REAL)
    summary = track_summary(cs)
    for track in "ABC":
        assert summary[track]["total"] >= 40, summary
    assert len({c.company_id for c in cs}) == len(cs)


def test_disabled_ats_becomes_manual_and_keeps_note(tmp_path):
    tokens = tmp_path / "tokens.yaml"
    save_resolutions(tokens, [
        Resolution(company_id="alpha-health", ats="ashby", token="alpha", source="seed", status="accepted"),
    ])
    cs = {c.company_id: c for c in load_companies(
        write(tmp_path, YAML), tokens, disabled_ats={"ashby": "robots.txt disallows"})}
    a = cs["alpha-health"]
    assert (a.ats, a.token) == ("manual", None)
    assert "ashby board 'alpha'" in a.notes and "robots.txt" in a.notes
    # without the switch the board is used
    cs2 = {c.company_id: c for c in load_companies(write(tmp_path, YAML), tokens)}
    assert (cs2["alpha-health"].ats, cs2["alpha-health"].token) == ("ashby", "alpha")


def test_manual_resolution_applies_but_real_board_beats_it(tmp_path):
    tokens = tmp_path / "tokens.yaml"
    save_resolutions(tokens, [
        Resolution(company_id="delta", ats="manual", source="probe", status="accepted"),
        Resolution(company_id="alpha-health", ats="manual", source="probe", status="accepted"),
        Resolution(company_id="alpha-health", ats="lever", token="alpha", source="probe", status="accepted"),
    ])
    cs = {c.company_id: c for c in load_companies(write(tmp_path, YAML), tokens)}
    assert cs["delta"].ats == "manual"
    assert (cs["alpha-health"].ats, cs["alpha-health"].token) == ("lever", "alpha")
    assert track_summary(list(cs.values()))["C"]["unresolved"] == 0
