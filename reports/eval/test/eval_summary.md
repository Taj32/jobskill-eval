# Evaluation summary: test split

Generated 2026-11-26 01:55 UTC. 40 postings, 1035 gold (posting, skill) pairs. Gold = my pass-1 labels; soft skills excluded; unknown skills compared as `new:<text>` on both sides. Dictionary covers 0.375 of gold pairs. Intervals are 95% bootstrap CIs over postings.

## Comparison

| Extractor | Version | Micro P | Micro R | Micro F1 | Macro F1 | Requirement acc. | Evidence-fail rate | Unsupported (1-P) | Latency s/1k | Hosted-equiv. $/1k |
|---|---|---|---|---|---|---|---|---|---|---|
| E0 | keyword/e0_8edc13d6 | 0.711 (0.64-0.77) | 0.350 (0.29-0.41) | 0.469 (0.41-0.53) | 0.800 (0.74-0.86) | 0.622 (0.53-0.70) | n/a (by construction) | 0.289 (0.23-0.36) | 67 | 0.00 |
| E2 | ollama:gpt-oss:20b / e2_v2 | 0.862 (0.80-0.91) | 0.355 (0.30-0.41) | 0.502 (0.44-0.56) | 0.849 (0.79-0.88) | 0.733 (0.63-0.82) | 0.055 | 0.138 (0.09-0.20) | 8435 | 0.38 |
| E3 | ollama:gpt-oss:20b / e2_v2+e3_v1+k3+ollama | 0.878 (0.80-0.94) | 0.349 (0.30-0.39) | 0.499 (0.44-0.55) | 0.800 (0.69-0.85) | 0.745 (0.65-0.83) | 0.085 | 0.122 (0.06-0.20) | 8052 | 0.62 |

## Closed vocabulary: dictionary skills only (no string-mismatch noise from unknown skills)

| Extractor | Gold pairs | Micro P | Micro R | Micro F1 | Macro F1 | Requirement acc. |
|---|--:|---|---|---|---|---|
| E0 | 388 | 0.711 (0.64-0.77) | 0.933 (0.90-0.96) | 0.807 (0.75-0.85) | 0.800 (0.74-0.86) | 0.622 (0.53-0.70) |
| E2 | 388 | 0.931 (0.87-0.98) | 0.657 (0.60-0.71) | 0.770 (0.72-0.81) | 0.849 (0.79-0.88) | 0.718 (0.61-0.81) |
| E3 | 388 | 0.943 (0.88-0.99) | 0.639 (0.57-0.70) | 0.762 (0.71-0.81) | 0.800 (0.69-0.85) | 0.746 (0.65-0.83) |

Macro F1 averages dictionary categories only (it excludes `unmapped`), so it is higher than micro F1 whenever most gold skills are outside the dictionary.

## F1 by category (gold support in brackets)

| Category | Gold | E0 | E2 | E3 |
|---|--:|---:|---:|---:|
| cloud | 15 | 0.857 | 0.929 | 0.966 |
| data_infra | 61 | 0.784 | 0.680 | 0.674 |
| domain_standard | 3 | 0.375 | 1.000 | 0.800 |
| framework | 11 | 0.957 | 0.957 | 0.800 |
| language | 74 | 0.873 | 0.923 | 0.900 |
| library | 20 | 1.000 | 1.000 | 0.974 |
| ml_method | 81 | 0.724 | 0.576 | 0.513 |
| tool | 123 | 0.827 | 0.725 | 0.771 |
| unmapped | 647 | 0.000 | 0.280 | 0.284 |

## Requirement confusion on true positives (rows = my gold level, columns = predicted)

- **E0**: gold preferred -> preferred 88, required 38, unspecified 12; gold required -> preferred 25, required 106, unspecified 27; gold unspecified -> preferred 9, required 26, unspecified 31
- **E2**: gold preferred -> preferred 154, required 28, unspecified 11; gold required -> preferred 9, required 103, unspecified 16; gold unspecified -> preferred 7, required 27, unspecified 12
- **E3**: gold preferred -> preferred 141, required 27, unspecified 4; gold required -> preferred 5, required 119, unspecified 4; gold unspecified -> preferred 9, required 43, unspecified 9

Postings with ZERO predicted skills (check these for a broken extraction): E2: greenhouse:grahamcapitalmanagement:4058503005

## Error analysis (postings in which the skill is missed / over-extracted)

**E0** most missed: new:data analysis (12), c (5), new:automation (4), new:report (4), new:word (4), new:bachelor s degree in computer science (3), r (3), new:data product (3), new:full stack development (2), new:process improvement (2), new:risk management (2), new:exploratory data analysis (2), new:data management (2), new:future (2), unit testing (2), new:deployment (2), new:quantitative analysis (2), new:accounting (2), new:strategic planning (2), data quality (2)

**E0** most over-extracted: machine learning (11), databases (9), system design (9), data science (9), optimization (9), clarity (6), data engineering (6), unit testing (6), statistics (5), data structures and algorithms (5), llms (5), data visualization (4), data pipelines (3), cloud computing (3), business intelligence (3), rest apis (3), fairness / bias evaluation (3), sql (2), looker (2), time series (2)

**E2** most missed: new:data analysis (11), unit testing (8), data pipelines (8), data visualization (7), llms (6), machine learning (6), data quality (6), statistics (6), data structures and algorithms (5), data warehousing (5), new:automation (4), object-oriented programming (4), new:report (4), ai agents (3), deep learning (3), design patterns (3), new:bachelor s degree in computer science (3), sql (3), ci/cd (3), new:data product (3)

**E2** most over-extracted: looker (2), llms (2), .net (1), new:web and mobile application development (1), new:prompting skill (1), python (1), javascript (1), sql (1), new:retool (1), salesforce (1), new:hex (1), new:entropy and mutual information (1), new:large scale noisy heterogeneous or partially observed data (1), new:modern machine learning (1), ai agents (1), new:high speed data acquisition software (1), new:high speed data acquisition and real time closed loop control system (1), new:industrial automation system (1), new:ai models or algorithm (1), new:machine learning model (1)

**E3** most missed: new:data analysis (11), unit testing (7), statistics (7), machine learning (6), data visualization (6), data pipelines (5), data structures and algorithms (5), data quality (5), data warehousing (5), deep learning (4), object-oriented programming (4), sql (4), new:report (4), llms (4), ai agents (3), time series (3), data modeling (3), design patterns (3), new:bachelor s degree in computer science (3), new:automation (3)

**E3** most over-extracted: looker (2), llms (2), .net (1), new:web and mobile application development (1), new:prompting skill (1), python (1), javascript (1), sql (1), new:retool (1), salesforce (1), new:hex (1), new:plotly/dash (1), new:modern machine learning (1), ai agents (1), new:trading software (1), new:distributed system (1), new:industrial automation system (1), new:summarization (1), new:pitch shifting (1), new:speed modification (1)

## Downstream sensitivity: does the extractor change the top-N gap list?

| Extractor | Spearman rho vs gold | Jaccard@N vs gold | Enter top-N | Leave top-N |
|---|---|---|---|---|
| E0 | 0.735 (0.64-0.77) | 0.538 (0.43-0.67) | clarity, data engineering, databases, epic, optimization, reinforcement learning, system design, typescript, workflow automation | a/b testing, bash, c, c#, kafka, matlab, r, tensorflow, time series |
| E2 | 0.741 (0.62-0.78) | 0.538 (0.36-0.67) | azure, bigquery, google cloud, llm apis, looker, networking, prompt engineering, rust, workflow automation | a/b testing, data quality, data structures and algorithms, data warehousing, design patterns, nosql, pyspark, statistics, time series |
| E3 | 0.683 (0.54-0.76) | 0.538 (0.36-0.62) | azure, computer vision, llm apis, looker, networking, numpy, rust, scikit-learn, terraform | a/b testing, bash, data quality, data structures and algorithms, data warehousing, design patterns, nosql, statistics, time series |

## Hallucination audit

30 of 30 sampled false positives judged: gold miss 24, normalization error 3, not a skill 2, truly absent from the posting 1.
Estimated share of false positives that are fabrications: 0.033; estimated precision if the posting-supported ones (gold misses, wording misses) count as correct: 0.986 (a small-sample estimate). Scored predictions have already passed the evidence guard, so fabrications are the guard's leakage; the guard's catch rate is the evidence-fail column.

## Test-split usage record

3 configuration(s) evaluated on test (each row is one configuration):
- e3 / ollama:gpt-oss:20b / e2_v2+e3_v1+k3+ollama: 4 record(s), first on 2026-11-26 01:04:05.476298
- e0 / keyword / e0_8edc13d6: 3 record(s), first on 2026-11-26 01:04:09.962522
- e2 / ollama:gpt-oss:20b / e2_v2: 3 record(s), first on 2026-11-26 01:04:12.098873
More than one E3 or E2 configuration here means the test set was used for selection; say so in the write-up.

## Limitations

- n is small (a few dozen postings, 3 tracks): intervals are wide and per-category numbers are noisy.
- Gold is a single annotator (agreement is reported separately by `gold-kappa`); the dev split is used only for tuning.
- Soft skills are excluded from extraction, gold and scoring. Parents are not expanded: scoring is at the level named.
- The E2 prompt was written after reading about 15 corpus outputs, before the gold sample existed; any overlap with test is incidental.
- Latency is measured on a local GPU; the dollar figure prices the same tokens at the hosted Groq rate (local cost is $0).
- Pass-1 gold labels were cross-checked against a blind LLM annotator before this evaluation (see docs/DECISIONS.md).
