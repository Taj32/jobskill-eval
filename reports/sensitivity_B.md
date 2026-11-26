# Sensitivity: Track B (Data Analyst (health-flavoured titles included; domain no longer required))

36 postings. Each row changes ONE analysis choice and compares the resulting gap ranking with the baseline (E2 extractions, configured weights). Spearman rho is computed over all skills' gap scores; Jaccard@30 compares the top-30 sets.

| Variant | Postings | Spearman vs baseline | Jaccard@30 | Enter top 30 | Leave top 30 |
|---|--:|--:|--:|---|---|
| E0 keyword extractor instead of E2 | 36 | 0.55 | 0.50 | clarity, cloud computing, cpt, data engineering, data quality, databases, epic, optimization | airflow, azure, bash, causal inference, clickhouse, ehr data, linux, pyspark |
| E2 + E0 union | 36 | 0.65 | 0.50 | clarity, cloud computing, cpt, data engineering, data quality, databases, epic, optimization | airflow, azure, bash, causal inference, clickhouse, ehr data, linux, pyspark |
| equal requirement weights (all 1.0) | 36 | 0.97 | 0.88 | go, grafana | ehr data, pyspark |
| required skills only | 36 | 0.88 | 0.71 | numpy | airflow, bash, causal inference, clickhouse, data warehousing, linux, salesforce, time series |
| no company boost | 36 | 1.00 | 1.00 | - | - |

**Robust top-10** (inside the top 30 under every variant): excel, power bi, looker, microsoft office, aws, bigquery, redshift, snowflake, c++

**Fragile top-10** (drop out under at least one variant): r
