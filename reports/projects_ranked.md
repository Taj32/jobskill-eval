# Projects ranked by the gaps they close

`project_value = sum(gap(s) for skills the project covers) x credibility / sessions` (credibility 1.5 for a deployable artifact or reported eval numbers, else 1.0). Gap values are weighted % of postings discounted by what the truth file says you already have. Sessions and coverage are estimates in `config/projects.yaml`: edit them and re-run.

## Track A: MLE / DS / AI Engineer

| # | Project | Value | Sessions | #1 / top-3 if sessions are off by up to 50% | Skills it closes (gap %, gap rank) |
|--:|---|--:|--:|--:|---|
| 1 | Deploy an existing project (CT segmentation or Clinical NLP) on AWS with CI/CD | 9.66 | 2 | 56% / 100% | aws (12.6, #1), s3 (0.3, #114) |
| 2 | TensorFlow and JAX re-implementation of an existing model with a benchmark | 9.04 | 3 | 43% / 100% | tensorflow (9.2, #3), jax (8.8, #4) |
| 3 | C++ systems project with benchmarks and unit tests | 5.39 | 4 | 1% / 57% | c++ (12.6, #2), linux (1.7, #37), system design (0.1, #125) |
| 4 | Clinical RAG with an evaluation harness on AWS, using Synthea FHIR data | 4.43 | 6 | 0% / 23% | aws (12.6, #1), vector databases (2.2, #30), prompt engineering (2.1, #32), embeddings (0.8, #63) |
| 5 | Power BI plus Excel dashboard on a public health dataset, published | 4.06 | 2 | 0% / 12% | power bi (3.3, #23), looker (1.4, #48), excel (0.7, #72) |

## Track B: Data Analyst (health-flavoured titles included; domain no longer required)

| # | Project | Value | Sessions | #1 / top-3 if sessions are off by up to 50% | Skills it closes (gap %, gap rank) |
|--:|---|--:|--:|--:|---|
| 1 | Power BI plus Excel dashboard on a public health dataset, published | 50.41 | 2 | 100% / 100% | excel (23.3, #1), power bi (23.1, #2), looker (20.8, #3) |
| 2 | Deploy an existing project (CT segmentation or Clinical NLP) on AWS with CI/CD | 9.38 | 2 | 0% / 100% | aws (11.1, #6), s3 (1.4, #34) |
| 3 | C++ systems project with benchmarks and unit tests | 2.86 | 4 | 0% / 53% | c++ (6.2, #10), linux (1.4, #30) |
| 4 | Clinical RAG with an evaluation harness on AWS, using Synthea FHIR data | 2.78 | 6 | 0% / 45% | aws (11.1, #6) |
| 5 | Synthea/CMS claims -> dbt -> Airflow -> dashboard with HEDIS-style measures | 1.67 | 5 | 0% / 2% | dbt (4.2, #15), airflow (1.4, #25) |

## Track C: SWE / Data Engineer

| # | Project | Value | Sessions | #1 / top-3 if sessions are off by up to 50% | Skills it closes (gap %, gap rank) |
|--:|---|--:|--:|--:|---|
| 1 | Deploy an existing project (CT segmentation or Clinical NLP) on AWS with CI/CD | 17.11 | 2 | 41% / 100% | aws (21.5, #2), s3 (1.3, #62) |
| 2 | Small Go service on Linux (REST API, Docker, CI) with load testing | 16.74 | 3 | 40% / 100% | go (17.8, #4), linux (15.7, #5) |
| 3 | C++ systems project with benchmarks and unit tests | 14.75 | 4 | 19% / 99% | c++ (21.9, #1), linux (15.7, #5), system design (1.8, #43) |
| 4 | Full-stack TypeScript/React app with a Node API, tests and CI, deployed | 7.63 | 4 | 0% / 1% | typescript (18.3, #3), node.js (2.1, #38) |
| 5 | Clinical RAG with an evaluation harness on AWS, using Synthea FHIR data | 5.44 | 6 | 0% / 0% | aws (21.5, #2), prompt engineering (0.1, #154), fhir (0.1, #157) |

## Optional modules (decided by this analysis, spec s14)

A module is justified only if its skill is a top-15 gap in at least one track; BORDERLINE means the only support is a rank within 3 of the cutoff in a small track, which is within the noise.

| Module | Skill | Gap rank by track | Decision |
|---|---|---|---|
| M1: dbt-duckdb transform layer | dbt | A: #27, B: #15, C: #32 | BORDERLINE (only #15 in Track B (36 postings)): lean skip |
| M2: AWS S3 snapshot storage | aws | A: #1, B: #6, C: #2 | DO IT |
