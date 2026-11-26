import os
import runpy
import sys
import types
from unittest.mock import MagicMock

from jobskill.config import ROOT
from jobskill.dashboard import bundle as bd
from jobskill.dashboard import core
from tests.dashboard_fixtures import build_dir

APP = ROOT / "src" / "jobskill" / "dashboard" / "app.py"


class Stop(Exception):
    pass


def fake_streamlit(choices):
    """A recording stand-in for the Streamlit API (the real package is not needed to test the app's logic)."""
    st = types.ModuleType("streamlit")
    st.calls = []
    rec = lambda name: (lambda *a, **k: st.calls.append((name, a, k)))  # noqa: E731
    for name in ("set_page_config", "error", "info", "caption", "write", "subheader", "metric", "dataframe", "markdown"):
        setattr(st, name, rec(name))
    st.cache_resource = lambda f: f

    def stop():
        raise Stop()

    st.stop = stop
    st.selectbox = lambda label, options, **k: choices.get(k.get("key"), list(options)[0] if list(options) else None)
    st.multiselect = lambda label, options, **k: choices.get(k.get("key"), k.get("default", []))
    st.slider = lambda label, lo, hi, value, **k: choices.get(k.get("key"), value)
    st.checkbox = lambda label, **k: choices.get(k.get("key"), False)
    st.radio = lambda label, options, **k: choices.get(k.get("key"), list(options)[0])
    st.columns = lambda n, **k: [MagicMock() for _ in range(n)]
    st.tabs = lambda names: [MagicMock() for _ in names]
    st.expander = lambda *a, **k: MagicMock()
    st.sidebar = MagicMock()
    st.sidebar.radio = lambda label, options, **k: choices.get(k.get("key"), list(options)[0])
    st.sidebar.multiselect = lambda label, options, **k: choices.get(k.get("key"), [])
    return st


def run_app(data_dir, choices=None):
    st = fake_streamlit(choices or {})
    saved = sys.modules.get("streamlit")
    old = os.environ.get("JOBSKILL_DATA")
    sys.modules["streamlit"] = st
    os.environ["JOBSKILL_DATA"] = str(data_dir)
    try:
        runpy.run_path(str(APP), run_name="__main__")
    finally:
        if saved is None:
            sys.modules.pop("streamlit", None)
        else:
            sys.modules["streamlit"] = saved
        if old is None:
            os.environ.pop("JOBSKILL_DATA", None)
        else:
            os.environ["JOBSKILL_DATA"] = old
    return st


def texts(st, name):
    return [a[0] for n, a, _ in st.calls if n == name and a]


def frames(st):
    return [a[0] for n, a, _ in st.calls if n == "dataframe"]


def test_public_bundle_never_contains_the_authors_ratings_but_the_private_one_does(tmp_path):
    pub, priv = build_dir(tmp_path, False), build_dir(tmp_path, True)
    assert "have" not in (pub / "gap_matrix_A.csv").read_text(encoding="utf-8").splitlines()[0]
    assert not any(c in (pub / "gap_matrix_C.csv").read_text(encoding="utf-8").splitlines()[0] for c in core.PRIVATE_COLS)
    assert "have" in (priv / "gap_matrix_A.csv").read_text(encoding="utf-8").splitlines()[0]
    b = core.load_bundle(pub)
    assert not b.private and b.model_card == "# Model card text" and b.data_statement == "# Data statement text"
    assert core.load_bundle(priv).private and "have" in core.load_bundle(priv).matrices["A"][0]


def test_public_app_runs_every_tab_and_shows_demand_until_the_visitor_enters_skills(tmp_path):
    st = run_app(build_dir(tmp_path, False))
    md = " ".join(str(t) for t in texts(st, "markdown"))
    assert "JobSkillEval in plain English" in md and "My biggest gaps" not in md                       # public text only
    assert any("Enter the skills you already have" in str(t) for t in texts(st, "info"))
    rows = next(f for f in frames(st) if f and "Demand %" in f[0])
    assert rows[0]["Skill"] == "python" and rows[0]["Have"] == 0.0 and rows[0]["Gap"] == rows[0]["Demand %"]
    assert not texts(st, "error")


def test_visitor_skills_change_the_gap_exactly_like_the_formula(tmp_path):
    out = build_dir(tmp_path, False)
    st = run_app(out, {"have_0": ["python"], "have_1": ["sql"], "have_2": ["aws"]})                    # strong / solid / some
    rows = next(f for f in frames(st) if f and "Demand %" in f[0])
    by = {r["Skill"]: r for r in rows}
    assert "python" not in by                                                                           # have 2: no gap, so not listed
    assert by["sql"]["Gap"] == 15.0 and by["aws"]["Gap"] == round(12.6 * 0.75, 1) and by["sql"]["Have"] == 1.0


def test_lenses_and_the_other_tabs_run_in_public_mode(tmp_path):
    out = build_dir(tmp_path, False)
    st = run_app(out, {"gap_lens": "seg:healthcare", "gap_track": "C", "exp_post": "p1", "proj_track": "C", "err_pick": "e2"})
    assert any("Showing Healthcare employers" in str(t) for t in texts(st, "caption"))
    exp = next(f for f in frames(st) if f and "Result" in f[0])
    assert [r["Result"] for r in exp] == ["✅ both agree", "⚠️ model only", "❌ model missed"]
    assert exp[1]["Audit verdict"] == "Posting names it; my labels missed it" and exp[2]["Skill"] == "data labeling (not in dictionary)"
    proj = next(f for f in frames(st) if f and "Project" in f[0])
    assert proj and proj[0]["Value"] >= proj[-1]["Value"] and all(p["Value"] > 0 for p in proj)
    assert any("Most often missed" in str(t) for t in texts(st, "write"))


def test_author_view_uses_the_authors_ratings_and_a_missing_bundle_is_a_clear_error(tmp_path):
    st = run_app(build_dir(tmp_path, True))                                                             # radio defaults to the author view
    md = " ".join(str(t) for t in texts(st, "markdown"))
    assert "My biggest gaps" in md and not any("Enter the skills you already have" in str(t) for t in texts(st, "info"))
    rows = next(f for f in frames(st) if f and "Demand %" in f[0])
    assert (rows[0]["Skill"], rows[0]["Gap"], rows[0]["Have"]) == ("sql", 15.0, 1.0)                  # the author's own rating (solid)
    assert [r["Gap"] for r in rows] == sorted((r["Gap"] for r in rows), reverse=True) and "python" not in {r["Skill"] for r in rows}
    public_view = run_app(build_dir(tmp_path, True), {"view": "Public view (enter your own skills)"})
    assert "My biggest gaps" not in " ".join(str(t) for t in texts(public_view, "markdown"))
    empty = tmp_path / "nothing"
    empty.mkdir()
    st = fake_streamlit({})
    sys.modules["streamlit"] = st
    os.environ["JOBSKILL_DATA"] = str(empty)
    try:
        try:
            runpy.run_path(str(APP), run_name="__main__")
        except Stop:
            pass
    finally:
        sys.modules.pop("streamlit", None)
        os.environ.pop("JOBSKILL_DATA", None)
    assert any("No dashboard data found" in str(a[0]) for n, a, _ in st.calls if n == "error")


def test_bundle_writer_replaces_stale_matrices(tmp_path):
    out = build_dir(tmp_path, False)
    (out / "gap_matrix_Z.csv").write_text("skill\nx\n", encoding="utf-8")
    bd.write_bundle_dir(out, {"tracks": {}}, {}, {}, {}, {}, {"A": tmp_path / "src_A.csv"}, False)
    assert sorted(p.name for p in out.glob("gap_matrix_*.csv")) == ["gap_matrix_A.csv"]
