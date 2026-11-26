# Evaluation summary: dev split

Generated 2026-11-26 00:55 UTC. 20 postings, 390 gold (posting, skill) pairs. Gold = my pass-1 labels; soft skills excluded; unknown skills compared as `new:<text>` on both sides. Dictionary covers 0.341 of gold pairs. Intervals are 95% bootstrap CIs over postings.

## Comparison

| Extractor | Version | Micro P | Micro R | Micro F1 | Macro F1 | Requirement acc. | Evidence-fail rate | Unsupported (1-P) | Latency s/1k | Hosted-equiv. $/1k |
|---|---|---|---|---|---|---|---|---|---|---|
| E0 | keyword/e0_8edc13d6 | 0.717 (0.61-0.80) | 0.318 (0.24-0.41) | 0.440 (0.35-0.53) | 0.863 (0.79-0.90) | 0.677 (0.52-0.80) | n/a (by construction) | 0.283 (0.20-0.39) | 67 | 0.00 |
| E2 | ollama:gpt-oss:20b / e2_v2 | 0.896 (0.82-0.96) | 0.331 (0.26-0.39) | 0.483 (0.40-0.55) | 0.751 (0.60-0.86) | 0.775 (0.62-0.88) | 0.065 | 0.104 (0.04-0.18) | 7402 | 0.33 |
| E3 | ollama:gpt-oss:20b / e2_v2+e3_v1+k3+ollama | 0.851 (0.78-0.92) | 0.395 (0.31-0.48) | 0.539 (0.45-0.62) | 0.840 (0.78-0.89) | 0.669 (0.51-0.81) | 0.022 | 0.149 (0.08-0.22) | 9615 | 0.64 |

## Closed vocabulary: dictionary skills only (no string-mismatch noise from unknown skills)

| Extractor | Gold pairs | Micro P | Micro R | Micro F1 | Macro F1 | Requirement acc. |
|---|--:|---|---|---|---|---|
| E0 | 133 | 0.717 (0.61-0.80) | 0.932 (0.89-0.97) | 0.810 (0.74-0.87) | 0.863 (0.79-0.90) | 0.677 (0.52-0.80) |
| E2 | 133 | 0.921 (0.86-0.97) | 0.617 (0.49-0.72) | 0.739 (0.63-0.82) | 0.751 (0.60-0.86) | 0.854 (0.73-0.94) |
| E3 | 133 | 0.932 (0.89-0.97) | 0.722 (0.67-0.78) | 0.814 (0.78-0.86) | 0.840 (0.78-0.89) | 0.698 (0.49-0.86) |

Macro F1 averages dictionary categories only (it excludes `unmapped`), so it is higher than micro F1 whenever most gold skills are outside the dictionary.

## F1 by category (gold support in brackets)

| Category | Gold | E0 | E2 | E3 |
|---|--:|---:|---:|---:|
| cloud | 8 | 0.889 | 0.667 | 0.933 |
| data_infra | 21 | 0.864 | 0.625 | 0.811 |
| domain_standard | 0 | 0.000 | n/a | n/a |
| framework | 5 | 1.000 | 0.909 | 1.000 |
| language | 34 | 0.892 | 0.906 | 0.955 |
| library | 4 | 1.000 | 1.000 | 1.000 |
| ml_method | 16 | 0.560 | 0.476 | 0.455 |
| tool | 45 | 0.833 | 0.676 | 0.727 |
| unmapped | 257 | 0.000 | 0.301 | 0.346 |

## Requirement confusion on true positives (rows = my gold level, columns = predicted)

- **E0**: gold preferred -> preferred 29, required 8, unspecified 16; gold required -> preferred 7, required 40, unspecified 3; gold unspecified -> preferred 1, required 5, unspecified 15
- **E2**: gold preferred -> preferred 47, required 5, unspecified 12; gold required -> required 46; gold unspecified -> preferred 4, required 8, unspecified 7
- **E3**: gold preferred -> preferred 49, required 17, unspecified 8; gold required -> preferred 2, required 50; gold unspecified -> preferred 7, required 17, unspecified 4

Postings with ZERO predicted skills (check these for a broken extraction): E2: greenhouse:figureai:4590702006, greenhouse:lovelytics:4248583009; E3: greenhouse:figureai:4590702006

## Error analysis (postings in which the skill is missed / over-extracted)

**E0** most missed: new:data analysis (5), new:data labeling (3), new:software engineering (2), new:evaluation framework (2), new:tool (2), new:reliability (2), c (2), new:debugging (2), new:report (2), new:computer science (2), new:production code (2), go (2), new:reporting (2), new:required python (1), new:function calling (1), new:structured output (1), new:retrieval augmented workflow (1), new:evaluation criteria (1), new:test harnesse (1), new:gpt (1)

**E0** most over-extracted: unit testing (4), machine learning (4), llms (3), ai agents (3), business intelligence (3), cloud computing (2), optimization (2), data engineering (2), data structures and algorithms (2), fine-tuning (2), python (1), explainability (1), agile (1), databases (1), data science (1), openai api (1), llm apis (1), rest apis (1), robotics (1), data quality (1)

**E2** most missed: new:data analysis (5), data visualization (4), code review (3), data quality (3), new:data labeling (3), new:software engineering (2), new:tool (2), new:reliability (2), llms (2), new:debugging (2), new:report (2), new:computer science (2), new:production code (2), machine learning (2), sql (2), new:reporting (2), new:required python (1), new:evaluation criteria (1), new:test harnesse (1), new:gpt (1)

**E2** most over-extracted: python (1), new:simulation and hil environment (1), new:secure software development and cybersecurity best practice (1), new:agile or iterative development methodologie (1), new:software verification validation and integration in defense environment (1), openai api (1), llm apis (1), new:c++ and webassembly (1), new:python scientific stack (1), dynamodb (1), new:widesurf (1), node.js (1), new:owasp (1), linux (1), power bi (1)

**E3** most missed: new:data analysis (5), data visualization (4), code review (3), data quality (3), new:data labeling (3), new:software engineering (2), new:evaluation framework (2), new:tool (2), new:reliability (2), new:debugging (2), new:report (2), new:computer science (2), new:reporting (2), new:required python (1), new:function calling (1), new:structured output (1), prompt engineering (1), new:retrieval augmented workflow (1), new:evaluation criteria (1), new:test harnesse (1)

**E3** most over-extracted: python (1), new:protein language model (1), new:microscopy dataset (1), new:gnc (1), new:fpga (1), new:hil (1), new:simulation (1), agile (1), new:web application (1), openai api (1), llm apis (1), new:evaluation framework (1), new:gpu cluster (1), new:petabytes of data (1), new:data strategy (1), new:cloud migration (1), new:modernization (1), new:large ml model (1), dynamodb (1), new:widesurf (1)

## Downstream sensitivity: does the extractor change the top-N gap list?

| Extractor | Spearman rho vs gold | Jaccard@N vs gold | Enter top-N | Leave top-N |
|---|---|---|---|---|
| E0 | 0.728 (0.58-0.80) | 0.579 (0.54-0.76) | ai agents, cloud computing, cpt, data engineering, data structures and algorithms, databases, linux, software security | a/b testing, c, data quality, go, google cloud, javascript, spark, tensorflow |
| E2 | 0.649 (0.47-0.78) | 0.579 (0.46-0.72) | dbt, dynamodb, linux, node.js, nosql, openai api, oracle, prompt engineering | a/b testing, cassandra, code review, data quality, google cloud, scala, spark, statistics |
| E3 | 0.743 (0.56-0.81) | 0.714 (0.50-0.78) | agile, dbt, dynamodb, kubernetes, openai api | a/b testing, code review, data quality, google cloud, statistics |

## Hallucination audit

not done yet: run `eval-audit-sample`, fill the `verdict` column, then `eval-audit-summary`.

## Test-split usage record

dev split (used for tuning prompts and few-shot settings); test numbers are reported separately.

## Limitations

- n is small (a few dozen postings, 3 tracks): intervals are wide and per-category numbers are noisy.
- Gold is a single annotator (agreement is reported separately by `gold-kappa`); the dev split is used only for tuning.
- Soft skills are excluded from extraction, gold and scoring. Parents are not expanded: scoring is at the level named.
- The E2 prompt was written after reading about 15 corpus outputs, before the gold sample existed; any overlap with test is incidental.
- Latency is measured on a local GPU; the dollar figure prices the same tokens at the hosted Groq rate (local cost is $0).
- Pass-1 gold labels were cross-checked against a blind LLM annotator before this evaluation (see docs/DECISIONS.md).
