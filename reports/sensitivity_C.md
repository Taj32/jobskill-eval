# Sensitivity: Track C (SWE / Data Engineer)

349 postings. Each row changes ONE analysis choice and compares the resulting gap ranking with the baseline (E2 extractions, configured weights). Spearman rho is computed over all skills' gap scores; Jaccard@30 compares the top-30 sets.

| Variant | Postings | Spearman vs baseline | Jaccard@30 | Enter top 30 | Leave top 30 |
|---|--:|--:|--:|---|---|
| E0 keyword extractor instead of E2 | 349 | 0.82 | 0.43 | agile, ai agents, cloud computing, code review, data engineering, data quality, data structures and algorithms, databases | airflow, angular, azure, c, c#, databricks, go, grpc |
| E2 + E0 union | 349 | 0.87 | 0.54 | agile, ai agents, cloud computing, code review, data engineering, data structures and algorithms, databases, optimization | airflow, angular, azure, c#, databricks, google cloud, grpc, mysql |
| equal requirement weights (all 1.0) | 349 | 0.99 | 0.94 | elasticsearch | grpc |
| required skills only | 349 | 0.95 | 0.82 | dbt, llm apis, ruby on rails | airflow, azure, google cloud |
| no company boost | 349 | 1.00 | 1.00 | - | - |

**Robust top-10** (inside the top 30 under every variant): c++, aws, typescript, linux, kubernetes, rust, javascript, kafka

**Fragile top-10** (drop out under at least one variant): go, c
