# JobSkillEval — Technical Spec (portfolio version)

Owner: Tajvir Chahal · Drafted Nov 23, 2026 · Status: not started
Replaces: Project 3 (Punjabi RAG tutor), which is dropped. This project takes Project 3's slot on Resume A as the shipped LLM + evaluation artifact.

---

## 1. Goal and what it must prove

**Insight goal.** For each resume track (A, B, C), produce a ranked list of skills, tools and keywords that current entry-level East Coast postings demand and that I lack. Then produce a ranked list of projects that close the biggest gaps per session spent.

**Portfolio goal.** Prove that I can build and *evaluate* an LLM information-extraction system:
- a hand-labeled gold set with measured annotator agreement,
- a comparison of extractor approaches (keyword baseline vs. zero-shot LLM vs. few-shot LLM),
- a defined, measured hallucination rate,
- a test of whether the extractor choice actually changes the downstream decision (the gap ranking).

**Target resume bullet** (fill only with real numbers at the end):
> Built and evaluated an LLM skill-extraction pipeline over N postings pulled from public ATS APIs; few-shot extractor reached X micro-F1 vs. Y for a keyword baseline on a hand-labeled gold set (κ = Z), with a verbatim-evidence guard holding unsupported extractions to W%.

## 2. Architecture and repo layout

```
jobskill-eval/
├── config/            # tracks.yaml, filters.yaml, companies.yaml, llm.yaml, scoring.yaml, projects.yaml
├── data/
│   ├── raw/           # cached API responses (gitignored), dated snapshots
│   ├── manual/        # hand-pasted postings (Workday/iCIMS employers), one .md per posting w/ front matter
│   ├── gold/          # gold labels (committed), annotation guidelines
│   ├── reference/     # truth_file.json, canonical_skills.csv, aliases.csv, real_hires.csv
│   └── exports/       # parquet for dashboard
├── src/jobskill/
│   ├── seeds/         # parse SimplifyJobs / speedyapply → (company, ats, token)
│   ├── fetch/         # greenhouse.py, lever.py, ashby.py, manual.py, http.py (polite client)
│   ├── clean/         # html_to_text.py, pii.py, dedupe.py
│   ├── filter/        # title.py, seniority.py, yoe.py, geo.py, healthcare.py, funnel.py
│   ├── extract/       # schema.py, e0_keyword.py, e1_jobspanbert.py (optional), e2_llm_zeroshot.py, e3_llm_fewshot.py, evidence_guard.py
│   ├── normalize/     # aliases.py, embed_cluster.py, hierarchy.py
│   ├── gold/          # labeler (small Streamlit app or CSV workflow), agreement.py
│   ├── evaluate/      # metrics.py, run_eval.py, error_analysis.py, sensitivity.py
│   ├── score/         # demand.py, have.py, gap.py, bootstrap.py, cluster_subroles.py, rank_projects.py
│   ├── store/         # duckdb schema + queries (sql/*.sql)
│   └── llm/           # client.py — single provider-agnostic wrapper (Groq default)
├── app/               # Streamlit dashboard
├── tests/             # offline fixtures only
├── .github/workflows/ # ci.yml (ruff + pytest), refresh.yml (scheduled fetch, optional)
└── README.md, MODEL_CARD.md, DATA_STATEMENT.md
```

## 3. Data sources

| Source | Use | Notes (verify against current docs) |
|---|---|---|
| Greenhouse Job Board API | `GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` | Description HTML is HTML-escaped (unescape, then parse). Whole board per call; no date filter, so filter client-side |
| Lever Postings API | `GET https://api.lever.co/v0/postings/{site}?mode=json` (EU: `api.eu.lever.co`) | `skip`/`limit` paging. Honor `Crawl-delay`. Occasionally returns HTML; detect and retry or skip |
| Ashby Posting API | `GET https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true` | Skip `isListed=false` |
| SimplifyJobs/New-Grad-Positions, speedyapply/2027-AI-College-Jobs | **Company seed lists only** | Parse apply URLs to detect the ATS and token (e.g. `boards.greenhouse.io/{token}`, `jobs.lever.co/{site}`, `jobs.ashbyhq.com/{name}`). 2027 roles are mixed with older classes, so the date filter handles that |
| `data/manual/` | Health systems, pharma and banks on Workday/iCIMS/Taleo | I paste 40–60 postings by hand (mostly Track B). Front matter: company, title, location, url, date_seen, employer_type |
| Kaggle "LinkedIn Job Postings 2023–24" (arshkon, CC BY-SA 4.0) | Optional historical baseline | Use only for "what changed since 2024." Never mixed into the current corpus |

**Company list:** `config/companies.yaml` has 60–100 companies per track, each tagged `employer_type` (big_tech, healthtech, health_system, payer, pharma, ai_startup, bank, other) and `is_target` (bool). Seeds come from the GitHub lists plus the employers in `03_candidate_context.md`. Where a company's ATS isn't Greenhouse, Lever or Ashby, mark it `manual`.

**Corpus target:** 150–250 postings per track after filtering. If a track comes up short (Track B likely will), the shortfall is reported, not padded.

## 4. Comparability filters (apply in order; log counts at each stage)

1. **Date:** posted or updated within 90 days of the snapshot.
2. **Geography:** Boston/Cambridge, NYC metro (incl. NJ), Philadelphia / Lehigh Valley, DC metro, or US-remote. Keep a `geo_bucket` column.
3. **Title include:** regex per track from `config/tracks.yaml` (the search titles in the context file).
4. **Title exclude:** `\b(senior|sr\.?|staff|principal|lead|manager|director|head of|architect|vp)\b` and Roman-numeral levels `\b(III|IV)\b`. Keep `II` only for Track B Data Analyst II when YOE ≤ 2. Interns and co-ops go to a separate `internship` stratum, excluded from main analysis.
5. **YOE:** regex for patterns like "3+ years", "2-4 years", "minimum of 1 year" near "experience", reconciled with the LLM's `min_yoe`. Keep `min_yoe ≤ 2`, or a new-grad/early-career/university/2027 signal. Postings with `min_yoe ≥ 3` go to a `stretch` stratum: stored and reported separately, not deleted.
6. **Healthcare flag:** set if `employer_type` ∈ {healthtech, health_system, payer, pharma} OR the text mentions any of: EHR, EMR, Epic, Clarity, Caboodle, Cerner, Oracle Health, HL7, FHIR, claims, ICD-10, CPT, HEDIS, CMS, HIPAA, PHI, quality measures, RWD, RWE, OMOP, clinical trial, REDCap. Required for Track B; a stratum for Track A.
7. **Dedupe:** same company + normalized title + MinHash/embedding similarity ≥ 0.9 (multi-location clones) → keep one, record `n_locations`.

**Funnel report** (`reports/funnel_{track}.md`): counts after each filter stage, by track and source.

## 5. Storage (DuckDB)

Core tables:
- `companies(company_id, name, ats, token, employer_type, is_target, tracks)`
- `postings_raw(posting_id, company_id, source, fetched_at, raw_json)`
- `postings(posting_id, company_id, track, title, title_norm, location, geo_bucket, posted_at, text_clean, min_yoe, stratum[main|stretch|internship], healthcare_flag, n_locations, snapshot_date)`
- `canonical_skills(skill_id, canonical, category, parent_skill_id, esco_uri NULL, onet_tech_skill NULL)`
- `aliases(alias, skill_id)`
- `skill_mentions(posting_id, extractor, run_id, surface, skill_id, requirement[required|preferred|unspecified], evidence_quote, evidence_ok)`
- `gold_labels(posting_id, skill_id, requirement, annotator_pass[1|2], labeled_at)`
- `eval_runs(run_id, extractor, model, prompt_version, split, config_json, metrics_json, cost_usd, latency_s, created_at)`
- `truth(skill_id, have, evidence, verified)`

## 6. Extraction schema (LLM extractors E2/E3)

```json
{
  "title_normalized": "string",
  "seniority": "new_grad|entry|mid|senior|unknown",
  "min_yoe": "int|null",
  "max_yoe": "int|null",
  "degree_req": "none|bachelors|masters|phd|unspecified",
  "sponsorship_note": "string|null",
  "skills": [
    {
      "surface": "exact phrase as written",
      "canonical_guess": "string",
      "category": "language|framework|library|cloud|data_infra|ml_method|domain_standard|tool|soft",
      "requirement": "required|preferred|unspecified",
      "evidence_quote": "verbatim substring of the posting, ≤ 200 chars"
    }
  ]
}
```

Rules:
- Use JSON-schema / structured output if the Groq model supports it; otherwise JSON mode plus `pydantic` validation and one repair retry.
- **Requiredness:** section headers ("Requirements", "Basic/Minimum Qualifications", "What you'll need" → required; "Preferred", "Nice to have", "Bonus", "Plus" → preferred) plus cue words ("must", "required" vs. "familiarity", "a plus"). The prompt explains this; E0 uses a section-header heuristic.
- **Evidence guard:** normalize whitespace, quotes and dashes, then check `evidence_quote ⊂ text_clean`. Also check that `surface` appears inside the quote. Failure → `evidence_ok = false` and the item is excluded from downstream counts. Logged.
- Soft skills are extracted but excluded from gap scoring by default (config flag).
- Prompt files are versioned (`prompts/e2_v1.txt`, ...) and the version is logged in every run.

## 7. Normalization

1. **Rule layer:** lowercase, strip punctuation and version numbers ("Python 3" → python), apply `aliases.csv` (k8s → kubernetes, gcp → google cloud, postgres → postgresql, huggingface → hugging face transformers, retrieval augmented generation → rag, etc.).
2. **Embedding layer:** cluster unmatched surfaces with sentence-transformers at cosine ≥ 0.85. Output `reports/alias_candidates.csv` for **my manual review**. Nothing merges automatically.
3. **Hierarchy:** parent links (SageMaker → AWS, Clarity → Epic, PySpark → Spark, LangGraph → LangChain). Count at both levels.
4. **Canonical dictionary:** 300–500 skills seeded from O*NET Technology Skills for the relevant occupations (Data Scientists 15-2051, Software Developers 15-1252, Health Information Technologists 29-9021, Statisticians 15-2041, Database Architects 15-1243) plus the top LLM-extracted terms. ESCO/O*NET IDs are optional columns for taxonomy-alignment claims.

## 8. Gap scoring (per track, `stratum = main`)

- `w_req`: required 1.0, preferred 0.5, unspecified 0.3
- `w_company`: 1.5 if `is_target` or healthcare employer (Tracks A/B), else 1.0
- `demand(s) = Σ_p w_req(p,s) · w_company(p) / Σ_p w_company(p)`, reported as weighted % of postings
- `have(s)` ∈ {0, 0.5, 1, 2} from the verified truth file (missing = 0)
- `gap(s) = demand(s) · (1 − have(s)/2)`
- **95% CIs** via bootstrap over postings (1,000 resamples, seeded). Report rank stability: how often each skill stays in the top 30.
- Also report `required_share(s)` and demand by sub-role cluster and `geo_bucket`.

**Project ranking:** `config/projects.yaml` lists candidate projects with the canonical skills each covers, estimated sessions and whether it yields a deployable artifact or eval numbers.
`project_value = Σ_{s ∈ covers} gap(s) · credibility / sessions`, where credibility = 1.5 for a deployable artifact or eval numbers, else 1.0. Output the top 5 per track with the skills each closes.

Seed `projects.yaml` with: (a) clinical RAG + eval harness on AWS with Synthea FHIR data; (b) Synthea/CMS claims → dbt → Airflow → dashboard with HEDIS-style measures; (c) Synthea FHIR → Postgres add-on to the existing Health Data Analytics project. I'll add more after seeing results.

## 9. Sub-role clustering

Embed each posting (title + its canonical skills) and run k-means with k ∈ {3..6} chosen by silhouette, or HDBSCAN. Label clusters by top distinguishing skills (by lift vs. track average). Report gaps per cluster. I choose which clusters to weight up.

## 10. Gold set

- **Size:** 60 postings, 20 per track, stratified by employer type. **Dev split = 20** (prompt iteration, few-shot pool). **Test split = 40** (held out, run once per final config).
- **Unit:** (posting, canonical skill) presence + requirement level. Soft skills are labeled but scored separately.
- **Guidelines** (`data/gold/GUIDELINES.md`): what counts as a skill vs. a duty; how to handle "or" lists ("Python or R" → both, required); implied skills are NOT labeled (e.g., "build dashboards" ≠ Tableau unless named); parent/child rules; requiredness rules matching §6.
- **Labeling tool:** a minimal Streamlit labeler. It shows the posting on the left and a canonical-skill picker plus free text on the right, then writes to `gold_labels`. **Test postings are labeled from blank.** Dev postings may be pre-filled from E0 hits (not LLM output, to avoid anchoring on the system being evaluated).
- **Agreement:** re-label 15 test postings at least 5 days later with pass 1 hidden. Report Cohen's κ over the union of (posting, skill) pairs for presence, and over shared pairs for requirement level.
- **Time reality:** expect 4–5 minutes per posting, about 5 hours total. That's why S4–S5 are two sessions.

## 11. Evaluation harness

**Extractors**
- **E0:** dictionary/alias matching + section-header requiredness (baseline)
- **E1 (optional, only if time):** `jjzha/jobspanbert-base-cased` or the current SkillSpan-family tagger (verify the model ID) → spans mapped through the normalization layer
- **E2:** zero-shot LLM (Groq, model per `llm.yaml`)
- **E3:** few-shot LLM, with k = 3 examples retrieved by embedding similarity from the **dev** split only
- Optional: run E2/E3 on two Groq models (one small/fast, one larger) to show the cost–quality tradeoff

**Metrics** (computed on test, at the canonical-skill level after normalization)
- Presence precision / recall / F1, micro and macro across categories, with bootstrap CIs
- Requirement-level accuracy on true-positive pairs
- **Evidence-failure rate:** % of raw LLM items failing the evidence guard (measured before filtering)
- **Unsupported-skill rate (hallucination):** % of post-guard extracted (posting, skill) pairs not in gold, i.e. 1 − precision, broken down by category, with a manual audit of 30 sampled false positives classified as truly absent vs. gold miss vs. normalization error
- Cost (USD) and latency per 1,000 postings
- Error analysis: confusion by category, the 20 most-missed skills, and the 20 most over-extracted

**Downstream sensitivity:** on the test postings, compute the top-30 gap ranking from gold labels and from each extractor. Report Spearman ρ, Jaccard@30 and the skills that enter or exit the top 30, with bootstrap CIs. The point is to say whether extractor choice changes the decision. Then run the chosen extractor on the full corpus for the final gap matrix.

Everything is logged to MLflow, with summary rows in `eval_runs`.

## 12. Real-hire comparison (manual, done by me)

I fill in `real_hires.csv` (template file 05) with 15–25 anonymized profiles per track of 2025–26 new grads now at target employers. I collect these by normal browsing and note-taking, with no tools. Code computes hire-prevalence per canonical skill and plots it against posting demand, flagging "wish-list" skills (high posting demand, low hire prevalence) and "hidden signals" (high hire prevalence, low posting demand, e.g. internships or certifications). This is qualitative at n ≈ 20: present ratios, not p-values.

## 13. Outputs

- `exports/postings.parquet`, `exports/skills_long.parquet`, `exports/gap_matrix_{A,B,C}.csv` (skill, category, demand %, CI, required share, have, gap, rank stability, per-cluster demand), `reports/projects_ranked.md`, `reports/funnel_*.md`, `reports/eval_summary.md`
- **Streamlit dashboard** (deploy on HF Spaces, reading the parquet exports), with four tabs:
  1. Gap matrix per track with filters (cluster, geo, healthcare-only, required-only)
  2. Eval results (extractor comparison table, hallucination breakdown, sensitivity)
  3. Posting explorer (posting text with extracted skills highlighted, evidence quotes, gold vs. predicted on test items)
  4. Project ranking
- **README** (with an architecture diagram in Mermaid), **MODEL_CARD.md** (extractor, intended use, metrics, limitations), **DATA_STATEMENT.md** (sources, licenses/ToS posture, PII handling, snapshot dates, known sampling biases)

## 14. Optional gap-closing modules (only if S7 results justify them)

- **M1: dbt-duckdb transform layer** (~1 session). Staging → intermediate → marts (`gap_matrix`, `funnel`), with dbt tests (unique, not_null, accepted_values) and docs. This closes a dbt gap for Track C (analytics engineer) and Track B.
- **M2: AWS S3 snapshot storage** (~1 session). Dated raw snapshots and parquet exports go to S3 via `boto3` under a least-privilege IAM user/role. The scheduled GitHub Actions refresh writes to S3, and the dashboard reads the latest export. This closes the "no AWS" gap honestly for Tracks A and C. Stay inside the free tier and set a billing alarm.

The project's own S7 output decides whether M1/M2 happen. If dbt or AWS isn't a top-15 gap for any track, skip it.

## 15. Session plan, acceptance criteria and kill rule

| Session | Deliverable | Acceptance criteria |
|---|---|---|
| **S0 (me, ~45 min, before S1)** | Verify `truth_file.json`; draft `companies.yaml` names per track | Every truth-file line marked `verified: true` or changed |
| **S1** | Repo, config, polite HTTP client, seed parser, Greenhouse/Lever/Ashby fetchers, raw cache + DuckDB tables | ≥ 40 companies per track resolved to an ATS token or marked manual; raw postings stored; `pytest` green offline; CI workflow runs |
| **S2** | HTML→text, PII strip, filters 1–7, manual-ingest loader, funnel report | Funnel report per track; ≥ 150 main-stratum postings for A and C (B may be short, reported); PII tests pass on fixtures |
| **S3** | Canonical dictionary + aliases, E0, E2 with evidence guard, full-corpus E2 run, **preliminary top-30 gap list per track** | `skill_mentions` populated; evidence-failure rate reported; cost logged; preliminary gap lists I can use immediately for resume tweaks |
| **S4** | Guidelines + labeler; label dev (20) + first 15 test | Labeler writes to `gold_labels`; guidelines committed |
| **S5** | Label remaining 25 test; re-label 15 (≥ 5 days after first pass) | 60 labeled; κ computed and reported |
| **S6** | E0/E2/E3 (+E1 optional) on test; metrics; MLflow; error analysis | `eval_summary.md` with comparison table, hallucination audit and CIs |
| **S7** | Final gap matrix (chosen extractor, full corpus), clustering, sensitivity, real-hire comparison, project ranking | `gap_matrix_*.csv`, `projects_ranked.md`; decision on M1/M2 |
| **S8** | Dashboard on HF Spaces, README/model card/data statement, scheduled refresh, 2-min demo | Cold clone → `make setup && make test` works; dashboard live |

**Kill rule.** If the eval harness isn't producing test metrics by the end of S6, ship what exists: the S3/S7 gap analysis plus a written limitations section. Stop there. Hard cap: 8 core sessions plus at most 2 optional modules. Don't let this eat December–January interview prep.

## 16. Out of scope

LinkedIn/Indeed/Glassdoor data of any kind; auto-applying; auto-tailoring or auto-sending resumes or emails; hiring-manager email harvesting; fine-tuning an LLM; Lightcast paid APIs; anything that needs an account login on a job board.
