# Decisions and deviations from the spec

Kept for the README / data statement. Each line: what changed, why, how to reverse it.

| Date | Decision | Why | Reverse with |
|---|---|---|---|
| 2026-11-24 | Ashby API disabled; Ashby companies are manual-ingest | `api.ashbyhq.com/robots.txt` disallows our crawler | `config/ats.yaml` (only if robots.txt changes) |
| 2026-11-24 | Tracks are defined by posting TITLE, not by the company's tag | Companies tagged for one track post roles for others; a Stripe ML Engineer is still Track A evidence | n/a (design) |
| 2026-11-24 | `postings` stores every (posting, track) candidate with its drop stage; use view `postings_kept` | The funnel is reproducible from SQL | n/a |
| 2026-11-24 | Non-matching titles are stored as stubs (no text / raw JSON) at fetch time | DB size; they can never reach text cleaning. Full responses stay in `data/raw/<date>/` | `fetch --full` |
| 2026-11-24 | Healthcare keyword regexes narrowed (Epic / Clarity / CMS / claims) | Avoid "CMS = content management system" style false positives | `config/filters.yaml` |
| 2026-11-24 | **Geography: United States only** (was: Boston / NYC / Philadelphia / DC / US-remote) | Willing to relocate; the metro buckets remain as informational tags | metro-only needs the old classifier (git history) |
| 2026-11-24 | Locations with no evidence either way ("Hybrid", "Remote", "Distributed") are kept | Do not drop postings that may be in the US | `geo.unplaced: drop` in `config/filters.yaml` |
| 2026-11-24 | **Healthcare domain is no longer a filter** (horizontal search; Track B no longer requires it) | Domain matters less than fitting the role targets; `healthcare_flag` is still computed as a stratum | `healthcare.required_for_tracks: [B]` |
| 2026-11-24 | Extra Greenhouse/Lever boards discovered from the seed lists (`discover`) | 30 curated boards gave 18 / 0 / 42 main postings (A / B / C), far below the 150 target | delete `data/reference/discovered_companies.yaml` |
| 2026-11-24 | S3: skill dictionary is hand-seeded (268 skills), not O*NET-seeded | O*NET could not be fetched; the dictionary covers every truth-file skill and grows from `reports/unmatched_surfaces.csv` | add O*NET Technology Skills rows to `config/skills.yaml` |
| 2026-11-24 | S3: embedding alias-clustering layer deferred; a frequency-ranked unmatched-surface CSV is used for manual alias review instead | keeps S3 in budget; nothing merges automatically either way | add in S6/S7 if the CSV proves too long to review |
| 2026-11-24 | S3: run logging goes to the `eval_runs` table; MLflow logging starts in S6 | spec uses MLflow for eval runs, not extraction runs | n/a |
| 2026-11-24 | S3: healthcare-employer company weight set to 1.0 (spec: 1.5 for Tracks A/B) | horizontal search; `is_target` weight stays 1.5 | `w_company_healthcare` in `config/gap.yaml` |
| 2026-11-24 | S3: hierarchy is more generous than the spec's four examples (e.g. pandas also counts as Python, Keras as TensorFlow and Python) | demand is reported at both levels; `level` marks skills never mentioned directly as `parent` | edit `p:` links in `config/skills.yaml` |
| 2026-11-24 | S3: Groq strict structured output falls back to best-effort mode once on `json_validate_failed` (intermittent 400s reported publicly) | keep the run going; our own validator + evidence guard still apply | n/a |
| 2026-11-24 | S3: extraction runs on the `main` stratum only first | token budget; stretch can be added later (`--strata main,stretch`) | `extract --strata` |
| 2026-11-24 | S3: soft skills are not extracted by default (`extract_soft_skills: false`; prompt `e2_v2`) | excluded from gap scoring anyway; cuts output tokens ~15-20% and S4 labeling effort. Spec says "extracted but excluded", so this is a deviation | set `extract_soft_skills: true` (new cache key `e2_v2+soft`) |
| 2026-11-24 | S3: prompt v2 asks for the shortest verbatim quote (<=120 chars requested; the guard still allows 200) | output cost is dominated by quotes (~100 tokens per skill) | `prompts/e2_v1` is in git history |
| 2026-11-24 | S3: a local-model provider (Ollama) sits behind the same client interface | free, unlimited option if the GPU is fast enough; results are keyed `ollama:<model>` so they never mix with hosted ones | `provider: groq` in `config/llm.yaml` |
| 2026-11-24 | **S3: extraction runs locally** (Ollama, `gpt-oss:20b`, RTX 4070 Ti Super 16 GB); no paid API | no money on this project; ~2-4 h overnight beats ~10 days on the free Groq tier | `provider: groq` (and `--paid`) in `config/llm.yaml` |
| 2026-11-24 | S3: local client sends the schema in the prompt too, `think: low`, `seed: 42`; `format_mode` schema / json / none | gpt-oss with Ollama's constrained decoding has reported problems; the validator + repair retry + evidence guard still apply | `ollama.format_mode`, `ollama.think` |
| 2026-11-24 | S3: Plan B model if gpt-oss output is unreliable: `qwen3:14b` (think: false) | reported reliable structured output in Ollama; fits 16 GB | `ollama.model` |
| 2026-11-24 | S6 note: the free Groq tier can still run a ~40-posting hosted comparison (about one free day) | gives a hosted-vs-local E2 comparison without paying | n/a |
| 2026-11-24 | S3: evidence guard ignores punctuation at the edges of a quote and treats Unicode hyphens as `-` (soft hyphens dropped) | first smoke test: 35% rejected; these are formatting differences, not hallucinations. Inside the quote matching stays strict (merged bullets / rewording still fail) | `extract/evidence.py` |
| 2026-11-24 | S3: evidence guard also treats an in-word hyphen as a space ("hands-on" == "hands on") | after the Unicode-hyphen fix, the only remaining rejection in the smoke test was exactly this | `extract/evidence.py` |
| 2026-11-24 | S3: `--limit N` samples evenly instead of taking the first N postings | the first N were all from one company | n/a |
| 2026-11-24 | S3: skill names are mapped to the dictionary when `gaps` runs (read time), not frozen at extraction; stored `canonical` is only a fallback for E0 | the first full run left 47% of mentions unmatched; growing the dictionary must not require re-running the model | n/a |
| 2026-11-24 | S3: compound surfaces ("C/C++", "JavaScript/TypeScript") map to several skills, only when every part resolves | "R&D" must not become the language R | `Dictionary.normalize_all` |
| 2026-11-24 | S3: in-word hyphens count as spaces in dictionary keys ("event-driven" == "event driven") | same rule as the evidence guard | `norm_key` |
| 2026-11-24 | S3: `apply-aliases` applies a reviewed CSV to `config/skills.yaml` (validated before writing) | review in a spreadsheet instead of editing YAML | edit the YAML by hand |
| 2026-11-24 | S3: truth-file additions for umbrella skills are proposed, not assumed | an unlisted skill counts as 0 (spec), which made `llms` Track A's top "gap" despite RAG/LLM-evaluation experience | `truth_additions_DRAFT.json` |
| 2026-11-24 | S4: soft skills are not labeled in the gold set (spec: labeled, scored separately) | not extracted either (S3 decision); saves labeling time | add them to the guidelines and `extract_soft_skills: true` |
| 2026-11-24 | S4: the gold sample is drawn once from MAIN-stratum postings, seeded, stratified by employer type, max 2 per company per track, stubs (<800 chars) excluded; frozen once labeling starts | no extractor output is used to choose postings; company cap stops one employer dominating | `config/gold.yaml` (before labeling only) |
| 2026-11-24 | S4: Track B's gold postings come from the 35 main postings (no manual postings) | no time for manual ingest; B gold is therefore most of B's corpus | add manual postings, redraw before labeling |
| 2026-11-24 | S4: labels live in an append-only JSONL log, loaded into DuckDB by `gold-load` | the labeler must work while extraction holds the database; log is auditable | n/a |
| 2026-11-24 | S4: `sample.csv` and `labels.jsonl` are committed; `sample_texts.json` (third-party text) is not | provenance via IDs + URLs without redistributing posting text | `.gitignore` |
| 2026-11-24 | S4: the labeler queues the re-label set first, then dev, then other test | starts the 5-day agreement clock as early as possible | n/a |

## Known limitations of the US-wide geography rule
- A bare city that exists in both countries can be misread: "Dublin, CA/OH" and "Vancouver, WA" are
  dropped because the city name matches the non-US list.
- ", CA" is read as California, so "Remote, CA" meant as Canada would be kept.
- "Georgia" is not treated as a US state name (it is also a country); ", GA" still is.
- Unplaced locations are kept on benefit of the doubt and tagged `geo_bucket = unplaced`/`us_remote`;
  filter on that column in analysis if you want a stricter corpus.
