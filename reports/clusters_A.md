# Sub-role clusters: Track A (MLE / DS / AI Engineer)

181 postings clustered on title words and canonical skills (TF-IDF, spherical k-means). k was chosen by mean silhouette over [3, 4, 5, 6]: k=3: 0.067, k=4: 0.072, k=5: 0.080, k=6: 0.076.

**Weak cluster structure** (best silhouette 0.08 < 0.15, or too few postings). Treat these groups as a convenience for reading the data, not as real sub-roles.

## C1: sql, python (47 postings)

Common title words: scientist, data, applied, ai
Over-represented skills (lift vs the whole track, share inside the cluster): sql (2.8x, 62%), python (1.2x, 87%)

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| aws | 17.0 | 0 |
| snowflake | 15.5 | 0 |
| r | 15.5 | 0 |
| power bi | 12.8 | 0 |
| airflow | 9.6 | 0 |
| spark | 11.7 | 0.5 |
| statistics | 16.0 | 1 |
| tensorflow | 10.6 | 0.5 |

## C2: typescript, python (46 postings)

Common title words: engineer, ai, deployed, forward
Over-represented skills (lift vs the whole track, share inside the cluster): typescript (3.7x, 33%), python (1.1x, 78%)

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| typescript | 32.6 | 0 |
| aws | 21.7 | 0 |
| ai agents | 22.8 | 0.5 |
| llm apis | 16.3 | 0 |
| ai coding assistants | 15.2 | 0 |
| go | 15.2 | 0 |
| kubernetes | 14.1 | 0 |
| javascript | 27.2 | 1 |

## C3: jax, tensorflow, pytorch (35 postings)

Common title words: learning, machine, engineer, scientist
Over-represented skills (lift vs the whole track, share inside the cluster): jax (3.3x, 31%), tensorflow (2.3x, 31%), pytorch (2.1x, 63%), c++ (2.1x, 40%), python (0.9x, 66%)

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| jax | 30.0 | 0 |
| c++ | 35.7 | 0.5 |
| tensorflow | 30.0 | 0.5 |
| reinforcement learning | 15.1 | 0 |
| robotics | 12.9 | 0 |
| aws | 9.4 | 0 |
| isaac sim | 7.1 | 0 |
| mujoco | 7.1 | 0 |

## C4: pytorch, python (29 postings)

Common title words: research, scientist, engineer, ai
Over-represented skills (lift vs the whole track, share inside the cluster): pytorch (1.4x, 41%), python (0.7x, 52%)

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| jax | 19.0 | 0 |
| ai agents | 14.8 | 0.5 |
| reinforcement learning | 8.6 | 0 |
| tensorflow | 9.7 | 0.5 |
| ray | 6.9 | 0 |
| cuda | 6.9 | 0 |
| airflow | 5.2 | 0 |
| active learning | 5.2 | 0 |

## C5: c++, llms, python (24 postings)

Common title words: ai, engineer, computer, vision
Over-represented skills (lift vs the whole track, share inside the cluster): c++ (2.9x, 54%), llms (1.5x, 33%), python (0.8x, 58%)

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| c++ | 50.0 | 0.5 |
| robotics | 17.9 | 0 |
| ros | 16.7 | 0 |
| aws | 6.2 | 0 |
| cuda | 6.2 | 0 |
| linux | 6.2 | 0 |
| rust | 6.2 | 0 |
| tensorflow | 8.3 | 0.5 |
