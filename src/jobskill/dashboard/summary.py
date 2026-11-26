"""The plain-English summary of the project and its findings, generated from the bundle so the numbers never drift.

Two audiences: the author (`bundle.private`, which has the personal skill ratings and so can say which skills are
missing and which project to build) and the public (demand only). The text avoids jargon and defines the few terms it
needs in a glossary.
"""
from __future__ import annotations

try:
    from jobskill.dashboard import core
except ImportError:  # flat layout inside a Hugging Face Space
    import core


def pct(x: float | None, nd: int = 0) -> str:
    return "n/a" if x is None else f"{100 * x:.{nd}f}%"


def _join(items: list[str]) -> str:
    items = [str(i) for i in items]
    return "none" if not items else items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" and {items[-1]}"


def _tracks(b: core.Bundle) -> list[str]:
    return b.tracks


def gap_rows(b: core.Bundle, track: str) -> list[dict]:
    """Author view: gap table from the author's own ratings (needs a private bundle). Skills with no gap are dropped."""
    return [d for d in core.gap_table(b.matrices[track], "all", {}, author=True) if d["gap"] > 0]


def demand_rows(b: core.Bundle, track: str) -> list[dict]:
    rows = [r for r in b.matrices[track] if r.get("demand_pct")]
    return sorted(rows, key=lambda r: (-r["demand_pct"], r["skill"]))


def _overlap(a: dict, c: dict) -> bool:
    if a.get("gap_lo") is None or c.get("gap_lo") is None:
        return False
    return a["gap_lo"] <= c["gap_hi"] and c["gap_lo"] <= a["gap_hi"]


def cross_track(b: core.Bundle, n: int = 10, private: bool = True) -> dict[str, dict]:
    """skill -> {tracks, total} for skills that are a top-`n` gap (or top-`n` demand) in at least two role families,
    most widespread first and then largest first."""
    hits: dict[str, dict] = {}
    for t in _tracks(b):
        top = gap_rows(b, t)[:n] if private else demand_rows(b, t)[:n]
        for r in top:
            h = hits.setdefault(r["skill"], {"tracks": [], "total": 0.0})
            h["tracks"].append(t)
            h["total"] += r.get("gap", r.get("demand_pct", 0.0))
    return dict(sorted(((s, h) for s, h in hits.items() if len(h["tracks"]) >= 2), key=lambda x: (-len(x[1]["tracks"]), -x[1]["total"], x[0])))


def project_view(b: core.Bundle, track: str) -> tuple[list[dict], dict]:
    projects = b.projects.get("projects", [])
    gaps = {d["skill"]: d["gap"] for d in gap_rows(b, track)}
    return core.project_values(projects, gaps), core.session_robustness(projects, gaps)


# ---------------------------------------------------------------- sections
def _short_version(b: core.Bundle, private: bool) -> str:
    corpus = b.funnel.get("corpus", {}) or b.meta.get("corpus", {})
    kept = sum(t["n_postings"] for t in b.meta.get("tracks", {}).values())
    raw, companies = corpus.get("raw_postings"), corpus.get("companies")
    first = (f"I collected {raw:,} public job postings from {companies} companies" if raw and companies
             else "I collected public job postings from company career pages")
    s = (f"{first}, kept {kept:,} entry-level US postings across three role families (counted once per family), and used a language "
         f"model to list the skills each one asks for. Before trusting that reading I measured it against "
         f"{b.eval.get('n_postings', 40)} postings that I had labelled by hand. ")
    if private:
        tops = [f"{b.track_name(t).split('(')[0].strip()}: {_join([r['skill'] for r in gap_rows(b, t)[:3]])}" for t in _tracks(b)]
        s += "My biggest gaps (skills employers ask for that I have least of) are, by role family: " + "; ".join(tops) + ". "
        cross = cross_track(b)
        if cross:
            skill, h = next(iter(cross.items()))
            s += (f"**{skill}** is a top-10 gap in {len(h['tracks'])} of {len(_tracks(b))} role families, the most widespread gap I found. ")
    else:
        tops = [f"{b.track_name(t).split('(')[0].strip()}: {_join([r['skill'] for r in demand_rows(b, t)[:3]])}" for t in _tracks(b)]
        s += "The most requested skills are, by role family: " + "; ".join(tops) + ". "
    ex = b.eval.get("extractors", {})
    e2 = ex.get("e2")
    if e2 and e2.get("open"):
        prec = (e2.get("closed") or e2["open"])["precision"]
        a = b.eval.get("audit")
        s += f"The AI reader was right {pct(prec)} of the time on the skills it knows"
        s += (f", and a hand check of {a['judged']} of its mistakes found {a['counts']['truly_absent']} invented skill"
              f"{'' if a['counts']['truly_absent'] == 1 else 's'}." if a else ".")
    return s


def _steps(b: core.Bundle) -> str:
    n_sk = b.meta.get("dictionary_skills")
    cov = b.meta.get("mapped_share")
    return "\n".join([
        "1. **Collected.** I read the public job boards that companies publish through Greenhouse and Lever, politely (one request "
        "per second per site, obeying each site's robots.txt, identifying myself). No LinkedIn, Indeed or Glassdoor, and nothing "
        "behind a login.",
        "2. **Cleaned and filtered.** I kept US postings from the last 90 days whose titles match one of three role families "
        "(A: ML / data science / AI engineer, B: data and health-data analyst, C: software and data engineer), removed duplicates "
        "and stripped personal details such as recruiter names and emails.",
        "3. **Read each posting with a language model.** The model must list every skill and, for each, **quote the sentence that "
        "proves it**. If the quote is not word-for-word in the posting, the skill is thrown away. That one rule is what keeps the "
        "AI from making things up.",
        f"4. **Mapped wording to a dictionary** of {n_sk if n_sk else 'about 300'} skills (so \"k8s\" and \"Kubernetes\" "
        f"count as one skill). " + (f"About {pct(cov)} of the skills the model found map to the dictionary; the rest are rarer "
                                         "and are left out of the results." if cov else ""),
        "5. **Scored demand and gaps.** Demand is the share of postings that ask for a skill, counting \"required\" more than "
        "\"preferred\" and weighting employers I am targeting more. A **gap** is demand multiplied by how little of it I already "
        "have. Every number comes with a margin of error from re-sampling the postings 1,000 times.",
        "6. **Tested the AI reader.** I labelled 60 postings by hand, used 20 to tune the method, and kept 40 locked away until the "
        "end. I compared three readers on the locked set, then hand-checked the mistakes of the best one.",
        "7. **Ranked projects.** For each project I might build, I added up the gaps it would close and divided by the time it "
        "takes, then checked how much the ranking changes if my time guesses are wrong."])


def _demand_section(b: core.Bundle, private: bool, prefix: str | None) -> str:
    L = ["### What employers ask for", ""]
    for t in _tracks(b):
        rows = demand_rows(b, t)[:6]
        n = b.meta.get("tracks", {}).get(t, {}).get("n_postings")
        L.append(f"**{b.track_name(t)}** ({n} postings): " + ", ".join(f"{r['skill']} ({r['demand_pct']:.0f}%)" for r in rows) + ".")
        if n and n < 60:
            L.append(f"_Only {n} postings, so the ordering here is rough._")
        L.append("")
    L.append("\"%\" is the share of postings that ask for the skill (weighted by how strongly).")
    everywhere = [r["skill"] for r in demand_rows(b, _tracks(b)[0])
                  if all(next((x["demand_pct"] for x in b.matrices[t] if x["skill"] == r["skill"]), 0) >= 30 for t in _tracks(b))] if _tracks(b) else []
    if everywhere:
        L[-1] += (f" {_join(everywhere)} {'is' if len(everywhere) == 1 else 'are'} asked for by 30% or more of postings in every role "
                  "family, which is why the interesting question is the gap, not the demand.")
    if prefix:
        L += ["", f"![Most requested skills, role family A]({prefix}demand_A.svg)", f"![Demand by role family]({prefix}heatmap_demand.svg)"]
    return "\n".join(L)


def _gap_section(b: core.Bundle, prefix: str | None) -> str:
    L = ["### My biggest gaps", ""]
    L.append("Ranked by gap (demand x how little I already have), with the margin of error in brackets.")
    L.append("")
    for t in _tracks(b):
        rows = gap_rows(b, t)
        n = b.meta.get("tracks", {}).get(t, {}).get("n_postings")
        L += [f"**{b.track_name(t)}** ({n} postings)", "", "| # | Skill | Demand | I have | Gap (margin) |", "|--:|---|--:|--:|---|"]
        for r in rows[:8]:
            ci = f"{r['gap']:.1f} ({r['gap_lo']:.1f}-{r['gap_hi']:.1f})" if r.get("gap_lo") is not None else f"{r['gap']:.1f}"
            L.append(f"| {r['rank']} | {r['skill']} | {r['demand']:.0f}% | {r['have']:g} | {ci} |")
        notes = []
        if len(rows) > 1 and _overlap(rows[0], rows[1]):
            notes.append(f"The top two ({rows[0]['skill']} and {rows[1]['skill']}) overlap within their margins of error: their "
                         "order means nothing.")
        if n and n < 60:
            notes.append(f"With only {n} postings the margins are wide; treat this list as a rough direction.")
        if notes:
            L += ["", "_" + " ".join(notes) + "_"]
        L.append("")
    cross = cross_track(b)
    if cross:
        L.append("**Gaps that show up in more than one role family:** "
                 + "; ".join(f"{s} ({', '.join(h['tracks'])})" for s, h in list(cross.items())[:6]) + ".")
        L.append("")
    if prefix:
        L += [f"![Biggest gaps, role family C]({prefix}gaps_C.svg)", ""]
    return "\n".join(L)


def _project_section(b: core.Bundle, prefix: str | None) -> str:
    projects = b.projects.get("projects", [])
    if not projects:
        return ""
    L = ["### What to build next", "",
         "Each project is scored by the gaps it would close, times 1.5 if it ends in something deployable or measurable, divided by "
         "the sessions it needs. My time estimates are guesses, so I re-ranked 1,000 times with every estimate randomly off by up to "
         "50% and report how often each project stays first.", ""]
    for t in _tracks(b):
        ranked, rob = project_view(b, t)
        L += [f"**{b.track_name(t)}**", "", "| # | Project | Value | #1 / top-3 if my estimates are off |", "|--:|---|--:|--:|"]
        ranked = [p for p in ranked if p["value"] > 0]
        for i, p in enumerate(ranked[:3], 1):
            r = rob[p["key"]]
            L.append(f"| {i} | {p['name']} | {p['value']:.1f} | {pct(r['top1'])} / {pct(r['top3'])} |")
        if not ranked:
            L += ["", "_None of the candidate projects covers a skill that is a gap here. Add projects in `config/projects.yaml`._", ""]
            continue
        top = ranked[0]
        if rob[top["key"]]["top1"] < 0.6 and len(ranked) > 1:
            L += ["", f"_It is close: '{top['name']}' stays first in only {pct(rob[top['key']]['top1'])} of the re-rankings, so "
                  f"'{ranked[1]['name']}' is nearly as good._"]
        L.append("")
    ranks = {}
    for t in _tracks(b):
        for d in gap_rows(b, t):
            if d["skill"] in ("aws", "dbt"):
                ranks.setdefault(d["skill"], {})[t] = d["rank"]
    if ranks:
        L.append("**Optional extras.** " + " ".join(
            f"{skill} ranks {', '.join(f'#{r} in {t}' for t, r in sorted(rs.items()))}." for skill, rs in sorted(ranks.items())))
        L.append("As a rule of thumb, a skill ranked in the top 5 is worth building a deployed project around, and one ranked below 10 is low priority.")
        L.append("")
    if prefix:
        L += [f"![Project ranking, role family C]({prefix}projects_C.svg)", ""]
    return "\n".join(L)


def _reader_section(b: core.Bundle, prefix: str | None) -> str:
    ex = b.eval.get("extractors", {})
    if not ex:
        return ""
    L = ["### How good is the AI that reads the postings?", ""]
    c0, c2, c3 = (ex.get(k, {}).get("closed") for k in ("e0", "e2", "e3"))
    if c0 and c2:
        over = [s_ for s_, _ in (ex.get("e0", {}).get("most_over_extracted") or [])[:3]]
        L.append(f"Of the skills I labelled that my dictionary knows, **plain keyword search** found {pct(c0['recall'])} but was right only "
                 f"{pct(c0['precision'])} of the time" + (f" (what it most often added wrongly: {_join(over)})" if over else "") + ". "
                 f"**The language model** was right {pct(c2['precision'])} of the time but found {pct(c2['recall'])}. "
                 "So the model is trustworthy but misses a share, while keyword search misses little but raises many false alarms.")
    o2, o3 = (ex.get(k, {}).get("open") for k in ("e2", "e3"))
    if o2 and o3:
        lo2, hi2 = (o2.get("ci") or {}).get("f1") or (None, None)
        lo3, hi3 = (o3.get("ci") or {}).get("f1") or (None, None)
        if None not in (lo2, hi2, lo3, hi3):
            same = lo2 <= hi3 and lo3 <= hi2
            L.append("")
            t2, t3 = ex.get("e2", {}).get("tokens_in"), ex.get("e3", {}).get("tokens_in")
            cost = f", and it reads about {t3 / t2:.1f}x as much text per posting" if t2 and t3 else ""
            L.append(f"I also tried **showing the model worked examples** from my labelled postings. Overall score (F1) was "
                     f"{o3['f1']:.3f} with examples versus {o2['f1']:.3f} without. " +
                     (f"The margins of error overlap, so it made no measurable difference{cost}. I kept the simpler version."
                      if same else "The difference is larger than the margins of error."))
    gd = b.eval.get("gold_in_dictionary")
    if gd is not None:
        L += ["", f"Counting every skill I labelled, including rarer ones outside the dictionary (only {pct(gd)} are inside it), all "
                  "three readers score lower. That is mostly a limit of the dictionary, not of the reader."]
    a = b.eval.get("audit")
    if a:
        L += ["", f"**Does it make things up?** I checked {a['judged']} of the {a['false_positives_total']} mistakes the model made on the "
                  f"locked test set. {a['counts']['gold_miss']} were skills the posting really names that I had simply forgotten to label, "
                  f"{a['counts']['normalization_error']} were wording mismatches, {a['counts']['not_a_skill']} were named but not really skills, "
                  f"and **{a['counts']['truly_absent']} was a true invention**. That is about "
                  f"{pct(a['fabrication_share_of_all_predictions'], 1)} of everything it said (at most {pct(a['fabrication_ci_of_all_predictions'][1], 1)} "
                  f"with 95% confidence). The quote rule also rejected {pct(ex.get('e2', {}).get('evidence_fail'), 1)} of the skills it proposed before they "
                  "ever reached the results."]
    k = b.eval.get("kappa")
    if k and k.get("headline"):
        hk = k["headline"]
        L += ["", f"**Am I a consistent labeller?** I re-labelled {k.get('relabel_postings_done', 15)} postings at least five days later. "
                  f"Agreement (Cohen's kappa) was {hk.get('kappa_presence'):.2f} on which skills are present"
                  + (f" and {hk['kappa_requirement']:.2f} on how strongly they are required." if hk.get("kappa_requirement") is not None else ".")]
    else:
        L += ["", "_I have not yet re-labelled postings to measure my own consistency; that number will be added when I do._"]
    if prefix:
        L += ["", f"![Keyword search vs language models]({prefix}extractors_closed.svg)", f"![Why the audited mistakes were wrong]({prefix}audit.svg)"]
    return "\n".join(L)


def _trust_section(b: core.Bundle) -> str:
    cov = b.meta.get("mapped_share")
    sizes = {t: v.get("n_postings") for t, v in b.meta.get("tracks", {}).items()}
    small = [t for t, n in sizes.items() if n and n < 60]
    weak = [t for t, v in b.meta.get("tracks", {}).items() if v.get("clusters", {}).get("weak")]
    ex = b.eval.get("extractors", {}).get("e2", {}).get("closed")
    L = ["## How much to trust this", ""]
    if cov:
        L.append(f"- **Coverage.** Only {pct(cov)} of the skills the model found are in the dictionary, so the results describe the "
                 "well-known skills and leave out the rarer ones.")
    if ex:
        L.append(f"- **Demand is probably understated.** The model finds about {pct(ex['recall'])} of the known skills, so real "
                 "percentages are likely higher. The ranking of skills is more reliable than the percentages.")
    if small:
        L.append(f"- **Small role families.** Role family {_join(small)} has under 60 postings, so its margins of error are wide.")
    L.append("- **Where the postings come from.** Only companies that publish through Greenhouse or Lever. That over-represents "
             "start-ups and tech companies and under-represents hospitals and banks, which mostly use other systems. This matters most "
             "for the health-data analyst role family.")
    L.append("- **One labeller.** The test labels are mine alone, and the audit shows I missed skills the postings name. That makes the "
             "model look slightly worse than it is.")
    if weak:
        L.append(f"- **Sub-roles.** The attempt to split each role family into sub-roles found weak structure in {_join(weak)}, so I do "
                 "not weight any sub-role.")
    L.append("- **My own skill ratings are self-assessed**, so the gap lists describe me, not anyone else. In the dashboard you can "
             "enter your own.")
    return "\n".join(L)


def _next_section(b: core.Bundle, private: bool) -> str:
    cov = b.meta.get("mapped_share")
    items = []
    if private and b.projects.get("projects"):
        items.append("Build the project the ranking puts first, then re-run the pipeline: the gap for the skills it covers should shrink.")
    items.append("Grow the skill dictionary from the most common unmapped phrases" + (f", so coverage rises above {pct(cov)}." if cov else "."))
    items.append("Add postings from hospital and bank career sites (other systems) to reduce the biggest sampling bias.")
    if not (b.eval.get("kappa") or {}).get("headline"):
        items.append("Re-label the 15 repeat postings after a few days and report my own consistency.")
    return ("## What I would do next\n\n" + "\n".join(f"- {i}" for i in items) +
            "\n\n**What would change my mind:** if a larger, more varied sample moved the top gaps, or if re-labelling showed I am "
            "inconsistent, I would trust the current ordering less.")

GLOSSARY = """## Glossary

- **Demand**: the share of postings that ask for a skill, counting required skills more than preferred ones.
- **Gap**: demand x (1 - how much I already have). A skill everyone asks for that I lack scores high.
- **Margin of error (95% CI)**: the range the number would likely fall in if I had collected a different sample of postings.
- **Rank stability**: how often a skill stays in the top 30 when the postings are re-sampled.
- **Precision / recall / F1**: of the skills the reader said were there, how many were right; of the skills that really were there,
  how many it found; and one number that balances the two.
- **Evidence quote**: the exact sentence from the posting that the AI must give for each skill; if it is not in the posting, the skill
  is discarded.
- **Held-out test set**: 40 hand-labelled postings that were kept out of all tuning."""


def build_summary(b: core.Bundle, image_prefix: str | None = "figures/", public: bool = False) -> str:
    private = b.private and not public
    head = f"# JobSkillEval in plain English\n\n_Generated {b.meta.get('generated', '')} from {b.meta.get('source', 'the analysis outputs')}. Numbers update whenever the pipeline is re-run._\n"
    parts = [head, "## The short version", "", _short_version(b, private), "",
             "## The question", "",
             "Which skills do entry-level tech and health-data jobs actually ask for, which of those am I missing, and what should I "
             "build to close the biggest gaps? Most advice on this is opinion. I wanted numbers I could defend, including how "
             "uncertain they are.", "",
             "## What I did", "", _steps(b), "",
             "## What I found", "", _demand_section(b, private, image_prefix), ""]
    if private:
        parts += [_gap_section(b, image_prefix), "", _project_section(b, image_prefix), ""]
    reader = _reader_section(b, image_prefix)
    if reader:
        parts += [reader, ""]
    parts += [_trust_section(b), "", _next_section(b, private), "", GLOSSARY, ""]
    return "\n".join(p for p in parts if p is not None)
