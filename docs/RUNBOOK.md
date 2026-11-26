# Runbook: commands for every session

_This is the per-session command reference that used to be the README. The README now tells the story; this file is the how-to._

# JobSkillEval

Evaluated LLM skill-extraction pipeline over public ATS job postings: finds the skill gaps
between three resumes (A: MLE/DS/AI, B: Health Data Analyst, C: SWE/DE) and current entry-level
postings, and measures how trustworthy the extraction is. Spec: `docs/SPEC.md`.

**Status: Session 7 of 8 (final gap matrix, sub-role clusters, sensitivity, project ranking).**

## Hard rules
No LinkedIn / Indeed / Glassdoor. Public ATS APIs (Greenhouse, Lever, Ashby), seed lists for
company names only, and hand-pasted postings. Polite client: robots.txt, >=1 s per host,
descriptive User-Agent with a contact email, backoff on 429/5xx, cache everything.

## Setup (Windows PowerShell)
```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python tasks.py setup            # pip install -e ".[dev]"
copy .env.example .env           # then edit CONTACT_EMAIL (and later GROQ_API_KEY)
$env:PYTHONUTF8 = "1"            # avoid cp1252 console crashes on emoji in seed lists
python tasks.py ci               # ruff + pytest, fully offline
```
`make setup && make test` also works where make exists (CI uses Ubuntu); `tasks.py` is the real runner.

## S1 run order
```powershell
copy path\to\your\truth_file.json data\reference\truth_file.json   # gitignored, personal
python -m jobskill.cli truth-validate --load      # must print OK before S3
python -m jobskill.cli init-db
python -m jobskill.cli seeds-fetch                # downloads seed lists (names/tokens only)
python -m jobskill.cli seeds-parse
python -m jobskill.cli resolve                    # tokens found in seed apply URLs
python -m jobskill.cli resolve --probe            # + guess slugs for unresolved companies (~10 min)
python -m jobskill.cli review-list                # confirm probe hits, set status: accepted
python -m jobskill.cli fetch --limit-companies 3  # smoke test first
python -m jobskill.cli fetch
python -m jobskill.cli report                     # S1 acceptance: >=40 resolved-or-manual per track
```
If `seeds-fetch` reports a 404, save the file from your browser into `data/seeds/<date>/` and
run `seeds-parse --file <path>`; fix the URL in `config/seeds.yaml`.

## Findings from the first real run (2026-11-24)
- **Ashby API is off-limits:** `api.ashbyhq.com/robots.txt` disallows our crawler, and the polite
  client refused every request. `config/ats.yaml` disables Ashby; those companies are manual-ingest.
- Greenhouse and Lever boards worked. Raw counts are dominated by a few large tech boards
  (Databricks, Stripe, Cloudflare...) and are not comparable across companies: judge coverage
  after the S2 funnel, not before. Healthcare tracks will lean on manual ingest.

## S1 close-out commands
```powershell
python -m jobskill.cli resolve --probe --mark-unresolved-manual   # probe results are cached: instant
python -m jobskill.cli review-list
python -m jobskill.cli review-set <company_id> <greenhouse|lever|ashby> <accepted|rejected>
python -m jobskill.cli fetch
python scripts/s1_sanity.py                    # checks on real data (escaping, nulls, empty boards)
python scripts/s1_sanity.py --save-fixtures    # 2 truncated real postings per ATS -> tests/fixtures/real/
python tasks.py ci
```

## S2: clean, filter, funnel
```powershell
# 1. (optional, in parallel) paste postings into data/manual/*.md - copy data\manual\_TEMPLATE.md
python -m jobskill.cli ingest-manual     # validates ALL files, lists every problem at once
python -m jobskill.cli process           # HTML->text, PII strip, filters 1-7, funnel reports
python -m jobskill.cli funnel            # re-render reports/funnel_{A,B,C}.md from stored results
```
- Tracks are defined by **title** (`config/tracks.yaml`), not by which company tagged them.
- **Geography is United States only.** A posting is kept with US evidence (state, US city, "United
  States", "Remote - US"), dropped with non-US evidence, and an unplaced one ("Hybrid", "Remote") is
  kept by default (`geo.unplaced` in `config/filters.yaml`). The Boston / NYC / Philadelphia / DC
  buckets are now informational tags only.
- **Healthcare is a tag, not a filter.** `healthcare_flag` is still computed (a stratum for analysis);
  set `healthcare.required_for_tracks: [B]` in `config/filters.yaml` to require it again.
- Every decision that departs from the spec is logged in `docs/DECISIONS.md`.
- Every (posting, track) row is stored with the stage that dropped it (`postings.stage_dropped`);
  analysis uses the `postings_kept` view. `text_clean` is stored only for kept rows.
- Strata: `main` (min_yoe <= 2, unknown YOE, or an early-career signal), `stretch` (min_yoe >= 3,
  stored not deleted), `internship` (intern/co-op titles, excluded from main analysis).
- Re-run `process` after editing `config/filters.yaml` or `config/tracks.yaml`: it recomputes the
  whole snapshot. Read the diagnostics at the bottom of each funnel report to tune the regexes.
- Limitations: PII names are only caught on labelled lines ("Recruiter: ..."); the YOE regex takes
  the lowest requirement mentioned (reconciled with the LLM's min_yoe in S3); a bare
  "United States" location is not treated as remote unless you flip the switch in filters.yaml.
- `data/manual/*.md` is gitignored (third-party text); only the template is tracked.

## Growing the corpus (S2 follow-up)
The first real run found only 18 / 0 / 42 main-stratum postings (A / B / C) from 30 curated boards.
```powershell
python -m jobskill.cli discover --max-boards 400   # top boards by ACTIVE seed listings (new-grad lists)
python -m jobskill.cli fetch                        # ~1 req/s per host: 400 boards is roughly 7-10 min
python -m jobskill.cli process
```
- `discover` writes `data/reference/discovered_companies.yaml` (names + tokens only); it never
  touches `config/companies.yaml`. `report` still counts only the curated list.
- `fetch` stores a **stub** (no text, no raw JSON) for postings whose title matches no track, so the
  database stays small while funnel counts stay exact. Use `fetch --full` to keep everything; the
  full responses are in `data/raw/<date>/` either way.
- Locations now combine Greenhouse `offices` / Lever `allLocations` with the headline location, so
  "Hybrid" + an office in New York is classified as NYC.
- If A/C are still short after this, the spec says report the shortfall, not pad it. Track B depends
  on `data/manual/` postings.

## S3: extract skills, preliminary gaps
```powershell
python tasks.py setup                                  # installs the groq dependency
python -m jobskill.cli truth-validate --load           # the gap math reads `have` from this table
python -m jobskill.cli build-dictionary                # validates config/skills.yaml, loads it into DuckDB
python -m jobskill.cli extract --extractor e0          # keyword baseline: free, instant
python -m jobskill.cli extract --extractor e2 --dry-run   # estimate tokens/cost/days, sends nothing
python -m jobskill.cli extract --extractor e2 --limit 5   # smoke test (GROQ_API_KEY in .env)
python -m jobskill.cli extract --extractor e2          # full main-stratum run; resumable
python -m jobskill.cli gaps                            # reports/gaps_prelim_{A,B,C}.md|csv + unmatched_surfaces.csv
```
**What the LLM does:** reads one cleaned posting and fills a fixed form (title, seniority, years of
experience, degree, skills). Every skill must carry a **verbatim quote**; code rejects quotes that are not in
the posting and counts them (the hallucination numerator for S6). Gap math is plain arithmetic; the model
never sees your truth file.

### How to run it: cost / time options (main stratum, about 550 postings)
| Option | Time | Cost | Notes |
|---|---|---|---|
| **Groq paid tier** (`extract --paid`) | ~15-30 min | **about $0.30** (my estimate; the dry run recomputes it from real tokens) | Cheapest model Groq has for you is already `gpt-oss-20b`. Recommended. |
| Groq free tier, one model | **~10 days** | $0 | 200K tokens/day per model; resumable, run it once a day. Cached prompt tokens do not count. |
| **Local `gpt-oss:20b` via Ollama (chosen)** | ~2-4 h on a 16 GB-VRAM GPU; **impractical** on 8 GB VRAM or CPU only | $0 | Same model family as the hosted one. See below. |
| Local smaller model (`--model qwen3:8b`) | hours on an 8 GB GPU | $0 | Cheaper to run, expect more misses; judge it on the gold set in S6, not here. |
| Rotating 3 free Groq models | ~3-4 days | $0 | **Not recommended**: three different models in one corpus confound the evaluation. |

### Local run (the chosen path: RTX 4070 Ti Super, 16 GB VRAM)
```powershell
# one-time
# 1. install Ollama for Windows from ollama.com (it starts a background server on port 11434)
ollama pull gpt-oss:20b                      # ~13 GB download
ollama run gpt-oss:20b "say hi" --verbose    # look at 'eval rate' (tokens/s); expect roughly 80-140 on this GPU
ollama ps                                    # PROCESSOR must say 100% GPU. A CPU/GPU split means VRAM spill:
                                             # close GPU-heavy apps or lower ollama.num_ctx (config/llm.yaml)
# smoke test (provider is already ollama in config/llm.yaml)
python -m jobskill.cli extract --extractor e2 --dry-run
python -m jobskill.cli extract --extractor e2 --limit 5
# overnight
powercfg /change standby-timeout-ac 0        # no sleep while plugged in (restore afterwards, e.g. 30)
python -m jobskill.cli extract --extractor e2 2>&1 | Tee-Object -FilePath reports\extract_e2.log
```
- **Read the smoke test before going overnight:** `failed` should be 0-1 of 5, `evidence failures` a minority, and
  `model time` per posting roughly 10-30 s (then ~550 postings is 2-4 hours).
- The run is **resumable**: if it stops (reboot, Windows Update, Ctrl+C) run the same command again; finished
  postings are skipped and failed ones are retried.
- **gpt-oss + schema-constrained output has a history of problems in Ollama.** If the smoke test shows several
  failed postings or malformed JSON, try in this order: (1) `ollama.format_mode: json` in `config/llm.yaml`;
  (2) `format_mode: none` (the schema is already in the prompt; our validator and one repair retry still apply);
  (3) **Plan B model:** `ollama pull qwen3:14b` (~9 GB, fits 16 GB, structured output is reliable),
  then set `ollama.model: qwen3:14b` and `ollama.think: false`. Each model has its own results, never mixed.
- `ollama.think: low` is the reasoning level for gpt-oss (it ignores a plain true/false). If an Ollama error
  mentions `think`, set it to `null`.
- Results are stored under `ollama:<model>`, so local and Groq-hosted extractions never overwrite each other.

### Before the overnight run: check the evidence-failure rate
The first smoke test rejected 35% of quotes (and 15 of 15 on one posting). Find out why before spending 3 hours:
```powershell
python -m jobskill.cli recheck-evidence          # re-scores stored mentions with the current guard (no model, instant)
python -m jobskill.cli audit-evidence --limit 40 # why quotes were rejected, with the closest text in the posting
python -m jobskill.cli extract --extractor e2 --limit 10   # a representative sample (evenly spaced, not the first 10)
python -m jobskill.cli audit-evidence
```
- `near_miss` (>= 0.90 similar) = formatting only: the guard is too strict or the prompt should say how to quote
  (e.g. merged bullets). Fixable without re-running the model.
- `paraphrase` / `fabricated` = the model reworded or invented: that is the real hallucination signal for S6.
  If these dominate, change `prompts/e2_v2.txt` (or try `think: medium`, or Plan B `qwen3:14b`) BEFORE the full run.

**Token savers already on:** prompt v2 asks for the shortest verbatim quote (output is ~100 tokens per skill, so
quote length is the biggest cost); soft skills are not extracted (`extract_soft_skills: false`; they are excluded
from gaps anyway, and this also shrinks the S4 labeling job); Groq's automatic prompt cache covers the fixed system
prompt. The dry run uses real averages once 3+ postings have been extracted.

### After the run: grow the dictionary, no re-extraction needed
Skill names are mapped **when `gaps` runs** (surface phrase -> canonical skill with the current dictionary), so
editing the dictionary never requires re-running the model. "C/C++" and "JavaScript/TypeScript" map to two skills.
```powershell
python -m jobskill.cli gaps                      # writes reports/unmatched_surfaces.csv (ranked by postings)
# open the CSV; in the add_to_dictionary_as column write the skill each row belongs to (an existing name
# makes the surface an alias; a new name creates the skill with the CSV's category). Leave junk rows blank.
python -m jobskill.cli apply-aliases --dry-run   # shows what would change; conflicts are listed, nothing written
python -m jobskill.cli apply-aliases
python -m jobskill.cli build-dictionary
python -m jobskill.cli gaps                      # unmatched share drops; repeat until the top rows are junk
```
**The truth file limits the gap list.** `have` comes only from `data/reference/truth_file.json`, and a skill missing
there counts as 0. Umbrella skills (llms, machine learning, ci/cd, rest apis...) that your specific skills clearly
imply must be listed too, or they show up as false gaps. `truth_additions_DRAFT.json` proposes entries; verify them.

## S4: gold set (you label; about 4-5 minutes per posting)
```powershell
python -m pip install -e ".[ui]"                 # adds streamlit (the labeler only; CI does not need it)
python -m jobskill.cli gold-sample                # draws the 60 postings ONCE (seeded); frozen after the first label
streamlit run src/jobskill/gold/app.py            # the labeler (reads local files only, never the database)
python -m jobskill.cli gold-status                # progress + when pass 2 (kappa) opens
python -m jobskill.cli gold-load                  # completed labels -> DuckDB (sample + gold_labels)
python -m jobskill.cli gold-new-skills            # gold skills the dictionary lacks -> reports/gold_new_skills.csv
```
- **Read `data/gold/GUIDELINES.md` first** (5 minutes). Soft skills are not labeled; implied skills are not labeled.
- **Order is built into the labeler:** pass 1 shows the 15 re-label postings first (so the 5-day agreement clock starts
  now), then the 20 dev postings, then the rest of test. S4 is done when those 35 are labeled.
- **Test postings are labeled from blank.** Dev postings have a "Prefill from E0" button (never LLM output).
- **Pass 2** (S5) shows only the 15 re-label postings, hides your pass-1 labels, and warns if less than 5 days passed.
- Labels are an append-only log (`data/gold/labels.jsonl`): safe if the app or PC dies mid-session; commit it.
  `data/gold/sample_texts.json` is the third-party text you label from (gitignored): back it up, since your gold
  labels only make sense against exactly those texts.
- Unknown skills you type are saved as new skills (🆕). `gold-new-skills` lists them in the same format as
  `apply-aliases` takes, so the dictionary learns them.
- **Dictionary catch-up (optional, in parallel):** `gaps` now fills a `suggested` column in
  `reports/unmatched_surfaces.csv` (high-confidence only: a known skill plus filler words, or a near-typo).
  `python -m jobskill.cli apply-aliases --accept-suggestions --dry-run` shows what it would add; drop `--dry-run` to apply.

## S5: agreement pass (kappa)
All 60 postings are labeled (pass 1). Pass 2 re-labels the 15 flagged test postings at least 5 days later, blind.
```powershell
python -m jobskill.cli gold-status      # prints when pass 2 opens for each re-label posting
streamlit run src/jobskill/gold/app.py  # choose "Pass 2": your pass-1 labels are hidden; do NOT use any LLM check here
python -m jobskill.cli gold-kappa       # presence + requirement kappa, bootstrap CI, disagreement list
python -m jobskill.cli gold-load        # loads sample + completed labels into DuckDB (gold set = pass 1)
```
- **The gold set is pass 1.** Pass 2 only measures how stable your labeling is; never edit pass 1 to resolve a disagreement.
- **Two kappas are reported.** The headline compares pass 2 with pass 1 *as it stood at your first "done"* (before any
  edits from an external cross-check); the second uses the final, corrected pass 1. The gap between them, plus the
  revision line from `gold-status` / `gold-kappa` (skills added / removed / level-changed after the first "done"), is the
  disclosure of how much the cross-check changed the labels.
- Presence kappa is over the union of (posting, skill) pairs; requirement kappa is over pairs present in both passes
  (spec s10). With n = 15 postings the bootstrap interval matters more than the point estimate.

## S6: evaluation (E0 vs E2 vs E3 on the gold set)
```powershell
python -m pip install -e ".[eval]"                 # mlflow (optional: without it, results still go to eval_runs + reports)
ollama pull nomic-embed-text                        # E3 retrieval embeddings (or set e3.retriever: tfidf in config/eval.yaml)

# 0. dictionary catch-up, so unknown skills do not depress scores. DEV labels and corpus surfaces only:
#    test labels must never shape the dictionary (gold-new-skills uses --split dev by default)
python -m jobskill.cli gaps                         # refreshes reports/unmatched_surfaces.csv (corpus-wide, no gold)
python -m jobskill.cli apply-aliases --accept-suggestions --dry-run   # then apply for real
python -m jobskill.cli gold-new-skills              # dev gold skills -> reports/gold_new_skills.csv (fill add_to_dictionary_as)
python -m jobskill.cli apply-aliases --csv reports/gold_new_skills.csv --accept-suggestions --dry-run
python -m jobskill.cli apply-aliases --csv reports/gold_new_skills.csv --accept-suggestions
python -m jobskill.cli build-dictionary

# 1. baselines on DEV (no model calls: E0 runs in-process, E2 was already extracted for every main posting)
python -m jobskill.cli eval-score --split dev --extractors e0,e2
# 2. tune E3 on DEV only (k, retriever, prompt wording); each run is cheap (~20 postings)
python -m jobskill.cli eval-e3 --split dev
python -m jobskill.cli eval-score --split dev --extractors e0,e2,e3
# 3. FINAL: E3 on TEST, once per final configuration, then score
python -m jobskill.cli eval-e3 --split test --confirm-final
python -m jobskill.cli eval-score --split test
# 4. audit of 30 sampled false positives that YOU classify (gold_miss / normalization_error / not_a_skill / truly_absent)
python -m jobskill.cli eval-audit-sample --extractor e2     # fill the `verdict` column in the CSV it writes
python -m jobskill.cli eval-audit-summary --extractor e2
python -m jobskill.cli eval-score --split test              # re-run to put the audit in eval_summary.md
```
Outputs land in `reports/eval/<split>/`: `eval_summary.md` (comparison table with 95% CIs, per-category F1, error
analysis, gap-ranking sensitivity, audit, test-usage record), `eval_metrics.json`, `errors_<extractor>.csv`.
- **Rules that keep the test numbers honest:** never tune prompts, k, or the dictionary mapping rules on test; the
  `--confirm-final` flag and the test-usage record in the summary exist so any reuse of test is visible. Do not edit
  test gold labels after seeing scores.
- **Scoring conventions:** gold = pass-1 labels; soft skills excluded both sides; an unknown skill is compared as
  `new:<text>` on both sides; presence is scored at the canonical level named (parents are not expanded); requirement
  accuracy is measured on true positives only.
- **The audit asks why a false positive is still a false positive.** Scored LLM predictions already passed the
  evidence guard (their words are in the posting), so `truly_absent` (a fabrication that got past the guard) should be
  rare; the usual causes are `gold_miss` (the posting names it, my labels missed it), `normalization_error`
  (wording or mapping) and `not_a_skill` (named, but a duty, data type, soft or implied item). Re-running
  `eval-audit-sample` refreshes the quote columns and keeps the verdicts already typed. Never add audited skills to
  the gold labels: that would grade the extractor against its own output.
- **Two views are reported.** The open view compares unknown skills as `new:<text>` (string match on both sides); the
  **closed view** keeps dictionary skills only. If most gold skills are outside the dictionary, read the closed view for
  extractor quality and the open view as a coverage-limited upper bound. The report also lists the requirement
  confusion matrix and any posting for which an extractor predicted zero skills.
- **E3** shows the model the 3 most similar DEV postings (by embedding similarity) with your gold labels as worked
  examples (each skill's quote is located in the shown text; skills whose words are not there are left out).
  If `ollama ps` shows a CPU/GPU split during E3, lower `e3.num_ctx` and `e3.example_chars` in `config/eval.yaml`.
- **Audit your dictionary edits:** `python -m jobskill.cli dictionary-diff` lists every alias and skill added since the
  shipped seed (`tests/fixtures/skills_seed.yaml`) and flags suspicious ones; `build-dictionary` warns about aliases
  made only of generic words ("programming language"), and `apply-aliases` now refuses them. A junk alias is
  dangerous because every extractor's output is mapped through the dictionary.
- **Before the final run:** `python -m jobskill.cli gold-lint` flags placeholder or junk labels (e.g. a skill typed
  as "none"). `gold-lint --fix` removes placeholders through the append-only log (close the labeler first; the log
  records annotator `gold-lint-fix`, and `--include-sentences` also removes sentence-like labels such as a degree
  requirement). Decide by label text alone, never by extractor output. Scoring uses the E3 version named by `e3.prompt_label` in
  `config/eval.yaml` (its wording lives in `FEWSHOT_NOTES`, so a label can never run with different text); the
  scored version is printed. Tests use a frozen seed dictionary (`tests/fixtures/skills_seed.yaml`) so growing
  `config/skills.yaml` never breaks them; one test checks the live file.
- **Undo a wrong dictionary entry:** `python -m jobskill.cli remove-alias <alias> --dry-run`, then without `--dry-run`,
  then `build-dictionary`. **Always read the `apply-aliases --dry-run` list before applying it**: suggestions are
  mechanical (the typo rule once mapped "caching" to "mentoring").
- **Why did a posting get zero skills?** `python -m jobskill.cli inspect-posting --posting <id>` shows the text, your
  gold labels and every stored extraction with its raw model reply.
- **Unknown skills** are compared after a light symmetric normalization (case, hyphens, trailing plural s), applied
  identically to gold and predictions, so "data pipelines" matches "data pipeline" without a dictionary entry.
- E1 (a span-tagger baseline) is optional in the spec and is not built.

## S7: final gap matrix, clusters, sensitivity, project ranking
```powershell
git tag -l                                                   # s6-final marks the frozen S6 state
python -m jobskill.cli recheck-evidence --extractor e2        # applies the whole-word evidence guard across the corpus
python -m jobskill.cli final-gaps                             # matrix + CIs + clusters + sensitivity + parquet exports
python -m jobskill.cli rank-projects                          # reports/projects_ranked.md + the dbt/AWS (M1/M2) decision
python -m jobskill.cli real-hires                             # OPTIONAL: needs data/manual/real_hires.csv (see below)
```
- **Extractor:** E2 (zero-shot) is primary: it covers the whole corpus and tied E3 on the held-out test split (E3 exists only
  for the gold postings). `--extractor e0` runs the same analysis on the keyword baseline. The sensitivity report compares
  E2 with E0 and with their union.
- **Outputs:** `exports/gap_matrix_{A,B,C}.csv` (demand and gap with 95% bootstrap CIs, required share, have, rank, **rank
  stability** = share of resamples in which the skill stays in the top 30, demand by sub-role cluster and by geography),
  `exports/postings.parquet` (metadata only, no posting text), `exports/skills_long.parquet`, and in `reports/`:
  `gap_matrix_*.md`, `clusters_*.md`, `sensitivity_*.md`, `projects_ranked.md`.
- **Clusters** use TF-IDF over title words and skills with k-means (k from 3 to 6 by silhouette). A silhouette below 0.15
  is flagged "weak structure": then the groups are a reading aid, not real sub-roles (expect this for the small Track B).
- **Coverage:** only mentions that map to the dictionary enter the matrix; the printed coverage percentage says how many
  were excluded. Grow the dictionary (`apply-aliases`, `dictionary-diff`) and re-run to include more.
- **Project robustness:** session counts are guesses, so `rank-projects` re-ranks 1,000 times with every project's sessions
  independently scaled by up to +-50% and reports how often each project is #1 and in the top 3. Trust a #1 that holds in
  most perturbations; treat a project that is #1 in 30% as a coin-flip against its neighbours. Values are per project and
  not additive: projects that share skills (aws, docker) double-count them.
- **Projects:** edit `config/projects.yaml` (sessions are estimates; skill names are checked against the dictionary).
  `project_value = sum(gap) x credibility / sessions`. M1 (dbt) and M2 (AWS) are recommended only if the skill is a top-15 gap
  in some track.
- **Real hires (optional):** copy the template to `data/manual/real_hires.csv`, delete its example row, add 15-25 anonymized
  profiles per track. The report flags wish-list and hidden-signal skills; at this n it gives ratios, not p-values.

## Layout
`config/` yaml settings and the company list (names only) - `src/jobskill/` code -
`tests/` offline fixtures only (synthetic, shaped like the documented API responses) -
`data/raw/<date>/` response cache (gitignored) - `data/reference/ats_tokens.yaml` resolved boards.
