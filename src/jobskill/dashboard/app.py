"""JobSkillEval dashboard (Streamlit).

Run locally:   streamlit run src/jobskill/dashboard/app.py
It reads a bundle built by `python -m jobskill.cli build-report`: `dashboard_data_private/` if present (author view, includes
my own skill ratings), otherwise the public `dashboard_data/`. On a Hugging Face Space only the public bundle is shipped, and
visitors enter their own skills to see their own gaps.
"""
from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

try:
    from jobskill.dashboard import charts, core, figures, summary
except ImportError:  # flat layout inside a Hugging Face Space
    import charts
    import core
    import figures
    import summary

STATUS = {"TP": "✅ both agree", "FP": "⚠️ model only", "FN": "❌ model missed"}


def find_data() -> Path | None:
    here = Path(__file__).resolve().parent
    cands = [Path(os.environ["JOBSKILL_DATA"])] if os.environ.get("JOBSKILL_DATA") else []
    cands.append(here / "dashboard_data")                                   # inside a Space
    for anc in here.parents[:4]:
        cands += [anc / "dashboard_data_private", anc / "dashboard_data"]   # inside the repo
    return next((c for c in cands if (c / "meta.json").exists()), None)


@st.cache_resource
def load(path: str) -> core.Bundle:
    return core.load_bundle(path)


def show_svg(svg: str) -> None:
    st.markdown(f'<img src="{charts.svg_data_uri(svg)}" style="max-width:100%;height:auto" alt="chart"/>', unsafe_allow_html=True)


def pct(x: float | None, nd: int = 0) -> str:
    return "n/a" if x is None else f"{100 * x:.{nd}f}%"


def local_texts() -> dict:
    """Full posting text exists only on the author's machine (third-party text is never published)."""
    import json

    path = Path(__file__).resolve().parents[3] / "data" / "gold" / "sample_texts.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


# ---------------------------------------------------------------- tabs
def tab_overview(b: core.Bundle, author: bool) -> None:
    st.markdown(summary.build_summary(b, image_prefix=None, public=not author))
    figs = figures.figure_set(b, public=not author)
    for name in ("heatmap_demand.svg", "extractors_closed.svg", "audit.svg", "funnel.svg"):
        if name in figs:
            show_svg(figs[name])


def tab_gaps(b: core.Bundle, author: bool, have: dict[str, float]) -> None:
    track = st.selectbox("Role family", b.tracks, format_func=lambda t: f"{t}: {b.track_name(t)}", key="gap_track")
    rows = b.matrices[track]
    lenses = core.available_lenses(rows)
    names = b.meta.get("tracks", {}).get(track, {}).get("clusters", {}).get("names", {})
    lens = st.selectbox("Look at", lenses, format_func=lambda c: core.lens_label(c, names), key="gap_lens")
    top = st.slider("How many skills", 5, 40, 15, key="gap_top")
    min_n = st.slider("Ignore skills seen in fewer postings than", 1, 20, 3, key="gap_min")
    table = [d for d in core.gap_table(rows, lens, have, author=author) if d["n_postings"] >= min_n or lens != "all"]
    table = [d for d in table if d["gap"] > 0][:top]
    if not author and not have:
        st.info("Enter the skills you already have in the sidebar and the chart becomes your own gap list. Until then it shows "
                "plain demand (gap = demand when you have nothing).")
    if lens != "all":
        st.caption(f"Showing {core.lens_label(lens, names)}: demand within that slice of postings, so no margins of error.")
    chart_rows = [{"label": d["skill"], "value": d["gap"], "lo": d["gap_lo"], "hi": d["gap_hi"],
                   "color": charts.GREEN if d["have"] >= 2 else charts.ORANGE if d["have"] > 0 else charts.BLUE,
                   "note": f"have {d['have']:g}" if d["have"] else ""} for d in table]
    n = b.meta.get("tracks", {}).get(track, {}).get("n_postings")
    show_svg(charts.hbar_chart(chart_rows, f"{b.track_name(track)}: biggest gaps", f"{n} postings. {core.lens_label(lens, names)}.",
                               xlabel="gap (weighted % of postings)"))
    st.dataframe([{"#": d["rank"], "Skill": d["skill"], "Category": d["category"], "Demand %": round(d["demand"], 1),
                   "Demand 95% CI": f"{d['demand_lo']:.1f}-{d['demand_hi']:.1f}" if d["demand_lo"] is not None else "",
                   "Required share": None if d["required_share"] is None else round(d["required_share"], 2),
                   "Have": d["have"], "Gap": round(d["gap"], 1), "Postings": d["n_postings"]} for d in table])
    info = b.meta.get("tracks", {}).get(track, {}).get("clusters", {})
    if info.get("weak"):
        st.caption("Sub-role clusters are weak for this role family (silhouette below 0.15): treat the cluster lenses as a reading aid.")


def tab_eval(b: core.Bundle) -> None:
    ev = b.eval
    if not ev.get("extractors"):
        st.info("No evaluation results in this bundle yet. Run `eval-score --split test`, then `build-report`.")
        return
    st.subheader("How well do the three readers find skills?")
    st.caption(f"Locked test set: {ev.get('n_postings')} hand-labelled postings, {ev.get('n_gold_pairs')} labelled skill mentions.")
    show_svg(figures.extractor_chart(b, "closed"))
    show_svg(figures.extractor_chart(b, "open"))
    st.dataframe([{"Reader": e["label"], "F1 (dictionary skills)": round(e["closed"]["f1"], 3) if e.get("closed") else None,
                   "F1 (all skills)": round(e["open"]["f1"], 3), "Requirement level correct": round(e["open"]["req_acc"] or 0, 3),
                   "Quote check rejected": pct(e.get("evidence_fail"), 1) if e.get("evidence_fail") is not None else "n/a",
                   "Seconds per 1,000 postings": None if e.get("latency_s_per_1000") is None else round(e["latency_s_per_1000"])}
                  for e in ev["extractors"].values()])
    st.subheader("Does the model make things up?")
    if ev.get("audit"):
        show_svg(figures.audit_chart(b))
    else:
        st.info("The false-positive audit has not been done yet.")
    st.subheader("Does the choice of reader change the answer?")
    st.caption("Spearman: how closely the gap ranking from each reader matches the ranking from my hand labels (1 = identical).")
    st.dataframe([{"Reader": ev["extractors"][k]["label"], "Spearman vs hand labels": None if v.get("spearman") is None else round(v["spearman"], 3),
                   "Top-30 overlap (Jaccard)": None if v.get("jaccard") is None else round(v["jaccard"], 3)} for k, v in ev.get("sensitivity", {}).items()])
    for t in b.tracks:
        sens = b.meta.get("tracks", {}).get(t, {}).get("sensitivity", {})
        if sens.get("results"):
            with st.expander(f"Role family {t}: how much do analysis choices move the ranking?"):
                st.dataframe([{"Variant": r["variant"], "Postings": r["n_postings"], "Spearman vs baseline": None if r["spearman"] is None else round(r["spearman"], 2),
                               "Top-30 overlap": None if r["jaccard"] is None else round(r["jaccard"], 2)} for r in sens["results"]])
                st.caption("Stable top 10 across every variant: " + (", ".join(sens.get("robust", [])) or "none"))
    k = ev.get("kappa")
    if k and k.get("headline"):
        st.subheader("Am I a consistent labeller?")
        st.write(f"Cohen's kappa on which skills are present: {k['headline']['kappa_presence']:.2f} "
                 f"({k.get('relabel_postings_done', '?')} postings re-labelled at least five days later).")
    pick = st.selectbox("Skills each reader gets wrong most often", list(ev["extractors"]), format_func=lambda k_: ev["extractors"][k_]["label"], key="err_pick")
    e = ev["extractors"][pick]
    st.write("**Most often missed:** " + (", ".join(f"{s} ({n})" for s, n in e.get("most_missed", [])) or "n/a"))
    st.write("**Most often added without a matching label:** " + (", ".join(f"{s} ({n})" for s, n in e.get("most_over_extracted", [])) or "n/a"))


def tab_explorer(b: core.Bundle, author: bool) -> None:
    posts = b.explorer.get("postings", [])
    if not posts:
        st.info("The posting explorer needs the test-set predictions; run `build-report` on the machine that has the database.")
        return
    labels = {p["posting_id"]: f"{p['track']} | {p['company']} | {p['title']}" for p in posts}
    pid = st.selectbox("Test posting", list(labels), format_func=labels.get, key="exp_post")
    p = next(x for x in posts if x["posting_id"] == pid)
    s = core.explorer_summary(p)
    c = st.columns(4)
    c[0].metric("Agree", s["TP"])
    c[1].metric("Model only", s["FP"])
    c[2].metric("Model missed", s["FN"])
    c[3].metric("Recall", pct(s["recall"]))
    if p.get("url"):
        st.markdown(f"[Open the original posting]({p['url']})")
    show = st.multiselect("Show", list(STATUS), default=list(STATUS), format_func=STATUS.get, key="exp_show")
    st.dataframe([{"Skill": r["skill"].removeprefix("new:") + (" (not in dictionary)" if r["skill"].startswith("new:") else ""),
                   "Result": STATUS[r["status"]], "My label": r["gold"] or "", "Model": r["pred"] or "",
                   "Audit verdict": (b.eval.get("audit", {}) or {}).get("labels", {}).get(r["audit"], "") if r["audit"] else "",
                   "Evidence quote": r["quote"] or ""} for r in p["rows"] if r["status"] in show])
    if author and st.checkbox("Show the posting text with skills highlighted (this machine only)", key="exp_text"):
        text = local_texts().get(pid, {}).get("text")
        st.markdown(core.highlight_skills(text, [r["skill"].removeprefix("new:") for r in p["rows"]]) if text else "No local text for this posting.")


def tab_projects(b: core.Bundle, author: bool, have: dict[str, float]) -> None:
    projects = b.projects.get("projects", [])
    if not projects:
        st.info("No candidate projects in this bundle (see config/projects.yaml).")
        return
    track = st.selectbox("Role family", b.tracks, format_func=lambda t: f"{t}: {b.track_name(t)}", key="proj_track")
    table = core.gap_table(b.matrices[track], "all", have, author=author)
    gaps = {d["skill"]: d["gap"] for d in table}
    ranked = [p for p in core.project_values(projects, gaps) if p["value"] > 0]
    rob = core.session_robustness(projects, gaps)
    st.caption("Value = gaps closed x 1.5 if it ends in something deployable or measured, divided by sessions. Sessions are guesses, so "
               "the last column re-ranks 1,000 times with each estimate off by up to 50%.")
    if not ranked:
        st.info("None of the candidate projects covers one of your gaps. Edit config/projects.yaml to add more.")
        return
    show_svg(charts.hbar_chart([{"label": p["name"][:60], "value": p["value"], "color": charts.GREEN if p["artifact"] != "none" else charts.GREY,
                                 "note": f"#1 in {pct(rob[p['key']]['top1'])}"} for p in ranked[:6]],
                               f"Role family {track}: which project closes the most gap per session", None, xlabel="project value", label_px=330))
    st.dataframe([{"Project": p["name"], "Value": round(p["value"], 1), "Sessions": p["sessions"], "Artifact": p["artifact"],
                   "#1 if sessions are off": pct(rob[p["key"]]["top1"]), "Top-3 if sessions are off": pct(rob[p["key"]]["top3"]),
                   "Gaps it closes": ", ".join(f"{s} ({g:.1f})" for s, g in p["closes"][:6])} for p in ranked])


def tab_about(b: core.Bundle) -> None:
    for title, text in (("Data statement", b.data_statement), ("Model card", b.model_card)):
        with st.expander(title):
            st.markdown(text or "Not in this bundle.")
    st.caption("Source code, decisions log and the full pipeline: see the project repository.")


def main() -> None:
    st.set_page_config(page_title="JobSkillEval", layout="wide")
    path = find_data()
    if path is None:
        st.error("No dashboard data found. Run `python -m jobskill.cli build-report` first (or set JOBSKILL_DATA).")
        st.stop()
        return
    b = load(str(path))
    st.sidebar.title("JobSkillEval")
    st.sidebar.caption("Which skills do entry-level postings ask for, and what am I missing?")
    author = False
    if b.private:
        view = st.sidebar.radio("View", ["Author view (my ratings)", "Public view (enter your own skills)"], key="view")
        author = view.startswith("Author")
    have: dict[str, float] = {}
    if not author:
        st.sidebar.markdown("**Skills you already have**")
        st.sidebar.caption("Your gap = demand x (1 - have / 2). Nothing is stored or sent anywhere.")
        options = core.skill_options(b.matrices)
        chosen = {label: st.sidebar.multiselect(label, options, key=f"have_{i}") for i, label in enumerate(core.HAVE_LEVELS)}
        have = core.have_map(chosen)
    tabs = st.tabs(["Overview", "Gap matrix", "Eval results", "Posting explorer", "Project ranking", "About"])
    with tabs[0]:
        tab_overview(b, author)
    with tabs[1]:
        tab_gaps(b, author, have)
    with tabs[2]:
        tab_eval(b)
    with tabs[3]:
        tab_explorer(b, author)
    with tabs[4]:
        tab_projects(b, author, have)
    with tabs[5]:
        tab_about(b)


main()
