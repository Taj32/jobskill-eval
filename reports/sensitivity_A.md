# Sensitivity: Track A (MLE / DS / AI Engineer)

181 postings. Each row changes ONE analysis choice and compares the resulting gap ranking with the baseline (E2 extractions, configured weights). Spearman rho is computed over all skills' gap scores; Jaccard@30 compares the top-30 sets.

| Variant | Postings | Spearman vs baseline | Jaccard@30 | Enter top 30 | Leave top 30 |
|---|--:|--:|--:|---|---|
| E0 keyword extractor instead of E2 | 181 | 0.70 | 0.43 | a/b testing, big data, cloud computing, computer vision, data engineering, data quality, data structures and algorithms, databases | azure, cuda, dbt, go, javascript, llm apis, power bi, r |
| E2 + E0 union | 181 | 0.79 | 0.50 | a/b testing, cloud computing, data engineering, data quality, data structures and algorithms, databases, generative models, optimization | azure, cuda, dbt, google cloud, javascript, power bi, ros, scala |
| equal requirement weights (all 1.0) | 181 | 0.98 | 0.94 | ray | vector databases |
| required skills only | 181 | 0.93 | 0.88 | prompt engineering, sagemaker | cuda, vector databases |
| no company boost | 181 | 1.00 | 1.00 | - | - |

**Robust top-10** (inside the top 30 under every variant): aws, c++, tensorflow, jax, typescript, ai agents, kubernetes, rust, robotics, reinforcement learning

**Fragile top-10** (drop out under at least one variant): none
