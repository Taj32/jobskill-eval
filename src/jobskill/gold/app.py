"""Gold-set labeler. Run:  streamlit run src/jobskill/gold/app.py

Thin shell over jobskill.gold.* (all logic lives there and is unit tested). Reads only local files, never the
DuckDB database, so it works while extraction or other commands hold the database.
  - test postings are labeled from blank; dev postings may be prefilled from E0 (never from LLM output)
  - pass 2 shows only the re-label set and never displays pass-1 labels
"""
from __future__ import annotations

import json

import streamlit as st

from jobskill.config import get_settings, load_yaml
from jobskill.extract.e0 import E0Extractor
from jobskill.extract.normalize import Dictionary
from jobskill.gold.labels import NEW_PREFIX, REQUIREMENTS, LabelStore
from jobskill.gold.quick import add_quick
from jobskill.gold.sample import read_sample_csv
from jobskill.gold.status import days_since, progress, queue_order

st.set_page_config(page_title="JobSkillEval gold labeler", layout="wide")
settings = get_settings()
gold_dir = settings.data_dir / "gold"
cfg = load_yaml(settings.config_dir / "gold.yaml")


@st.cache_resource
def _static():
    dictionary = Dictionary.load(settings.config_dir / "skills.yaml")
    sample = read_sample_csv(gold_dir / "sample.csv")
    texts = json.loads((gold_dir / "sample_texts.json").read_text(encoding="utf-8"))
    return dictionary, sample, texts


if not (gold_dir / "sample.csv").exists() or not (gold_dir / "sample_texts.json").exists():
    st.error("No gold sample yet. Run:  python -m jobskill.cli gold-sample")
    st.stop()

dictionary, sample, texts = _static()
store = LabelStore(gold_dir / "labels.jsonl", cfg["annotator"])
labels, done = store.replay()

# ---------------- sidebar ----------------
st.sidebar.title("Gold labeler")
pass_no = st.sidebar.radio("Annotation pass", [1, 2], format_func=lambda p: f"Pass {p}" + (" (re-label, blind)" if p == 2 else ""))
queue = queue_order(sample, pass_no)
pr = progress(sample, done, pass_no)
st.sidebar.progress(pr["overall"][0] / max(pr["overall"][1], 1), text=f"{pr['overall'][0]} / {pr['overall'][1]} done")
for (split, track), (d, t) in pr["cells"].items():
    st.sidebar.caption(f"{split} / Track {track}: {d}/{t}")
ids = [r["posting_id"] for r in queue]
by_id = {r["posting_id"]: r for r in queue}


def _first_undone() -> str | None:
    return next((i for i in ids if (i, pass_no) not in done), None)


def _finish(pid: str, p: int, next_id: str | None) -> None:  # runs as a callback, before the rerun
    store.mark_done(pid, p)
    if next_id:
        st.session_state[f"choice_{p}"] = next_id


if not ids:
    st.info("Nothing to label in this pass.")
    st.stop()
key_choice = f"choice_{pass_no}"
st.session_state.setdefault(key_choice, _first_undone() or ids[0])
pid = st.sidebar.selectbox(
    "Posting", ids, key=key_choice,
    format_func=lambda i: f"{'✓ ' if (i, pass_no) in done else '  '}{by_id[i]['track']} {by_id[i]['split']} | {texts[i]['title'][:42]}")
row, info = by_id[pid], texts[pid]
mine = labels.get((pid, pass_no), {})
is_done = (pid, pass_no) in done

# pass 2 guard: spec asks for >= 5 days after pass 1
proceed = True
if pass_no == 2:
    age = days_since(done.get((pid, 1)))
    if age is None:
        st.warning("Pass 1 is not finished for this posting.")
        proceed = False
    elif age < cfg["min_days_between_passes"]:
        proceed = st.sidebar.checkbox(f"Pass 1 was only {age:.1f} days ago (< {cfg['min_days_between_passes']}). Label anyway?")

left, right = st.columns([3, 2], gap="large")
with left:
    st.subheader(info["title"])
    st.caption(f"Track {row['track']} · {row['split']} · {info['company_id']} · {row['employer_type']}"
               + (f" · [source posting]({info['url']})" if info.get("url") else ""))
    st.text_area("posting text", info["text"], height=720, disabled=True, label_visibility="collapsed")

with right:
    st.markdown("**Guidelines in one line:** label every skill the posting NAMES (tools, languages, frameworks, methods, "
                "standards), not duties or implied skills, no soft skills. See `data/gold/GUIDELINES.md`.")
    if not proceed:
        st.stop()
    st.subheader(f"Labels ({len(mine)})" + ("  ✓ done" if is_done else ""))
    for req in REQUIREMENTS:
        keys = sorted(k for k, v in mine.items() if v["requirement"] == req)
        if keys:
            st.markdown(f"*{req}*")
        for k in keys:
            c1, c2 = st.columns([6, 1])
            c1.write(("🆕 " + k[len(NEW_PREFIX):]) if k.startswith(NEW_PREFIX) else k)
            if c2.button("✕", key=f"rm_{pid}_{pass_no}_{k}", help="remove"):
                store.remove(pid, pass_no, k)
                st.rerun()

    st.divider()
    st.markdown("**Quick add** — one skill per line or comma-separated; `AWS (S3, Lambda)` adds all three")
    with st.form(f"quick_{pid}_{pass_no}", clear_on_submit=True):
        boxes = {req: st.text_area(req, key=f"box_{req}_{pid}_{pass_no}", height=90) for req in REQUIREMENTS}
        if st.form_submit_button("Save skills"):
            new_all = []
            for req, text in boxes.items():
                new_all += add_quick(store, pid, pass_no, text, req, dictionary)["new"]
            if new_all:
                st.session_state["flash"] = "Not in the dictionary yet (saved as new skills): " + ", ".join(sorted(set(new_all)))
            st.rerun()
    if st.session_state.get("flash"):
        st.info(st.session_state.pop("flash"))

    with st.expander("Pick from the dictionary instead"):
        choice = st.selectbox("Skill", [""] + sorted(dictionary.entries), key=f"pick_{pid}_{pass_no}")
        req = st.radio("Requirement", REQUIREMENTS, horizontal=True, key=f"pickreq_{pid}_{pass_no}")
        if st.button("Add", key=f"pickadd_{pid}_{pass_no}") and choice:
            store.add(pid, pass_no, choice, req, surface=choice, source="picker")
            st.rerun()

    if row["split"] == "dev" and pass_no == 1 and not mine:
        if st.button("Prefill from E0 (dev only; correct it afterwards)"):
            for m in E0Extractor(dictionary).extract(info["text"]):
                store.add(pid, pass_no, m.canonical, m.requirement, surface=m.surface, source="e0_prefill")
            st.rerun()

    st.divider()
    if is_done:
        st.button("Reopen this posting", on_click=lambda: store.reopen(pid, pass_no))
    else:
        nxt = next((i for i in ids if i != pid and (i, pass_no) not in done), None)
        ok = bool(mine) or st.checkbox("This posting really names no skills", key=f"empty_{pid}_{pass_no}")
        st.button("Mark done and go to next", type="primary", disabled=not ok, on_click=_finish,
                  args=(pid, pass_no, nxt))
