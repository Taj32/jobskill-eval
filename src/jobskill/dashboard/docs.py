"""MODEL_CARD.md and DATA_STATEMENT.md, generated from the bundle so every number matches the results."""
from __future__ import annotations

from jobskill.dashboard import core
from jobskill.dashboard.summary import _join, pct


def _row(label: str, v: dict | None) -> str:
    if not v:
        return f"| {label} | n/a | n/a | n/a | n/a |"
    ci = v.get("ci", {})

    def f(metric: str, val: float | None) -> str:
        c = ci.get(metric)
        return "n/a" if val is None else f"{val:.3f}" + (f" ({c[0]:.2f}-{c[1]:.2f})" if c else "")
    return f"| {label} | {f('precision', v['precision'])} | {f('recall', v['recall'])} | {f('f1', v['f1'])} | {f('req_acc', v.get('req_acc'))} |"


def model_card(b: core.Bundle) -> str:
    ev = b.eval
    ex = ev.get("extractors", {})
    L = ["# Model card: the skill extractors", "",
         f"_Generated {b.meta.get('generated', '')}. Scope: the three ways this project reads skills out of a job posting._", "",
         "## What the models are", "",
         "| Name | What it is |", "|---|---|",
         "| **E0** | A rule-based baseline: dictionary and alias matching with simple section rules for required vs preferred. No machine learning. |",
         f"| **E2** | A language model (`{ex.get('e2', {}).get('version') or 'gpt-oss:20b via Ollama'}`) run locally, zero-shot, "
         "constrained to a JSON schema. For every skill it must return the exact sentence that proves it. |",
         "| **E3** | E2 plus three worked examples, chosen by similarity from my 20 development postings. Compared with E2, not adopted. |", "",
         "E2 is the extractor behind the published gap analysis. No model was trained or fine-tuned in this project.", "",
         "## Intended use", "",
         "Estimating which named skills entry-level job postings ask for, and how strongly (required, preferred, unspecified), to "
         "study skill demand in aggregate.", "",
         "**Not intended for:** screening, ranking or rejecting applicants; any decision about an individual; postings outside the "
         "scope below (non-US, non-English, senior roles).", "",
         "## Evaluation data", "",
         f"60 postings labelled by hand by one annotator (me): 20 development postings used to tune prompts and choose examples, and "
         f"{ev.get('n_postings', 40)} locked test postings scored once per final configuration. Soft skills (communication, teamwork) "
         "are excluded. Labels follow written guidelines (`data/gold/GUIDELINES.md`). "
         + (f"Only {pct(ev.get('gold_in_dictionary'))} of the labelled skills are in the 295-skill dictionary, so results are reported twice: "
            "on dictionary skills only (\"closed\") and on all labelled skills (\"open\")." if ev.get("gold_in_dictionary") is not None else ""), ""]
    if ex:
        L += ["## Results on the locked test set (95% bootstrap intervals over postings)", "",
              "**Dictionary skills only**", "", "| Reader | Precision | Recall | F1 | Requirement level correct |", "|---|---|---|---|---|"]
        L += [_row(e["label"], e.get("closed")) for e in ex.values()]
        L += ["", "**All labelled skills (including rarer ones outside the dictionary)**", "",
              "| Reader | Precision | Recall | F1 | Requirement level correct |", "|---|---|---|---|---|"]
        L += [_row(e["label"], e.get("open")) for e in ex.values()]
        L += ["", "| Reader | Quote check rejected | Wrong skills / all predicted (open) | Seconds per 1,000 postings | Hosted-equivalent $ per 1,000 |",
              "|---|--:|--:|--:|--:|"]
        for e in ex.values():
            lat = "n/a" if e.get("latency_s_per_1000") is None else f"{e['latency_s_per_1000']:.0f}"
            usd = "n/a" if e.get("usd_per_1000") is None else f"{e['usd_per_1000']:.2f}"
            L.append(f"| {e['label']} | {pct(e.get('evidence_fail'), 1) if e.get('evidence_fail') is not None else 'n/a'} | {pct(e.get('unsupported'), 1)} | {lat} | {usd} |")
        L.append("")
    a = ev.get("audit")
    if a:
        L += ["## Audit of the mistakes", "",
              f"I judged {a['judged']} of the {a['false_positives_total']} false positives of the E2 reader on the test set "
              f"({a['judged'] / a['false_positives_total']:.0%} of them):", ""]
        L += [f"- **{a['labels'][k]}**: {a['counts'][k]} ({pct(a['shares'][k])}; 95% interval {pct(a['ci'][k][0])} to {pct(a['ci'][k][1])})"
              for k in ("gold_miss", "normalization_error", "not_a_skill", "truly_absent")]
        L += ["", f"Scored predictions have already passed the evidence check, so a fabrication here is a leak in that check. Measured precision "
                  f"is {a['precision_measured']:.3f}; if posting-supported items count as correct it is {a['precision_if_supported_correct']:.3f}. "
                  f"Fabrications are about {pct(a['fabrication_share_of_all_predictions'], 1)} of all predictions (at most "
                  f"{pct(a['fabrication_ci_of_all_predictions'][1], 1)} at 95% confidence).", ""]
    miss = ex.get("e2", {}).get("most_missed", [])
    over = ex.get("e2", {}).get("most_over_extracted", [])
    if miss or over:
        L += ["## Where E2 goes wrong", "",
              f"- Most often missed (postings): {_join([f'{s} ({n})' for s, n in miss[:8]]) if miss else 'n/a'}",
              f"- Most often added without a matching label: {_join([f'{s} ({n})' for s, n in over[:8]]) if over else 'n/a'}", ""]
    k = ev.get("kappa")
    L += ["## Label reliability", "",
          (f"Re-labelling {k.get('relabel_postings_done')} postings at least five days after the first pass gave Cohen's kappa "
           f"{k['headline']['kappa_presence']:.2f} for which skills are present." if k and k.get("headline") else
           "Self-agreement (re-labelling a subset after a delay) has not been measured yet."), "",
          "## Limitations", "",
          "- One annotator, so the labels carry one person's judgement; the audit shows they also miss skills the postings name.",
          "- The reader only returns skills phrased in the posting; implied skills are not inferred, by design.",
          "- Long postings are cut at 12,000 characters before reading.",
          "- Postings come from Greenhouse and Lever boards only.",
          "- The reader was tuned on development postings, and the prompt was first written after reading about 15 corpus outputs "
          "before the labelled set existed; any overlap with the test set is incidental.",
          "- Gap and demand numbers depend on a 295-skill dictionary; skills outside it are not counted.", "",
          "## Ethical considerations", "",
          "Inputs are public job postings; personal details such as recruiter names and emails are removed before analysis. The "
          "system describes postings, not people, and no fairness evaluation across demographic groups is possible or claimed.", "",
          "## Reproducing this", "",
          "Everything is seeded and versioned (`config/`, `docs/DECISIONS.md`). Run `python -m jobskill.cli eval-score --split test` "
          "and `python -m jobskill.cli build-report`.", ""]
    return "\n".join(L)


def data_statement(b: core.Bundle) -> str:
    corpus = b.funnel.get("corpus", {}) or b.meta.get("corpus", {})
    f = b.funnel.get("tracks", {})
    L = ["# Data statement", "",
         f"_Generated {b.meta.get('generated', '')}. Snapshot date: {b.meta.get('snapshot_date', 'n/a')}._", "",
         "## Sources", "",
         "Public job postings from the career boards that companies publish through **Greenhouse** and **Lever** (their documented public "
         "board APIs). Company lists came from public GitHub lists of new-graduate roles plus my own curated targets. "
         "**Ashby** is excluded because its API's robots.txt disallows crawlers. **LinkedIn, Indeed and Glassdoor are never used.** "
         "Nothing behind a login is accessed."
         + (f" The raw snapshot has {corpus['raw_postings']:,} postings from {corpus['companies']} companies." if corpus.get("raw_postings") else ""), "",
         "## How it was collected", "",
         "A polite client: at most one request per second per host, robots.txt honoured, a User-Agent that names the project and "
         "gives a contact address, exponential backoff, and a dated on-disk cache so a page is fetched once.", "",
         "## What was kept", "",
         "United States postings from the last 90 days whose **titles** match one of three role families "
         "(A: MLE / DS / AI engineer; B: data and health-data analyst; C: new-grad software / data engineer), de-duplicated across "
         "locations. Postings are split into a `main` stratum (fits a new graduate), `stretch` (asks 3+ years) and `internship`; the "
         "gap analysis uses `main` only.", ""]
    if f:
        L += ["| Role family | Candidate rows | Kept (main) | Stretch | Internship |", "|---|--:|--:|--:|--:|"]
        for t, d in sorted(f.items()):
            L.append(f"| {t} | {d['total']:,} | {d['kept'].get('main', 0)} | {d['kept'].get('stretch', 0)} | {d['kept'].get('internship', 0)} |")
        L.append("")
    L += ["## Personal data", "",
          "Recruiter names, emails, phone numbers and profile links are stripped from stored text. Only short evidence quotes (at most 200 "
          "characters) and posting metadata are exported or published; full posting text is not redistributed. Hand labels are mine.", "",
          "## Terms of service and licensing posture", "",
          "Postings are public advertisements, collected through each platform's public board endpoint at a low rate. The project reports "
          "aggregate statistics and short quotes for evidence; it does not republish the postings. If a company or platform asks for removal, "
          "delete the cached rows and re-run.", "",
          "## Known sampling biases", "",
          "- **Platform bias:** only companies on Greenhouse or Lever. Start-ups and tech firms are over-represented; hospitals, banks and "
          "government mostly use other systems.",
          "- **Role family B is small** "
          + (f"({b.meta.get('tracks', {}).get('B', {}).get('n_postings')} postings)" if b.meta.get("tracks", {}).get("B") else "")
          + " and the least representative of hospital analyst jobs.",
          "- **One snapshot**, not a time series; demand shifts with hiring seasons.",
          "- **Title-based role families:** a posting is assigned by its title, so jobs with unusual titles are missed.",
          "- **Dictionary coverage "
          + (f"{pct(b.meta.get('mapped_share'))}**: " if b.meta.get("mapped_share") else "is partial**: ")
          + "skills outside the 295-skill dictionary are not counted.", "",
          "## Annotations", "",
          "60 postings labelled by one annotator under written guidelines; the test labels were cleaned of placeholder entries before any "
          "test scoring. See `docs/DECISIONS.md` for every decision and incident.", ""]
    return "\n".join(L)
