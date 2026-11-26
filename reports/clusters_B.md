# Sub-role clusters: Track B (Data Analyst (health-flavoured titles included; domain no longer required))

36 postings clustered on title words and canonical skills (TF-IDF, spherical k-means). k was chosen by mean silhouette over [3, 4, 5, 6]: k=3: 0.107, k=4: 0.079, k=5: 0.095, k=6: 0.135.

**Weak cluster structure** (best silhouette 0.13 < 0.15, or too few postings). Treat these groups as a convenience for reading the data, not as real sub-roles.

## C1: tableau, power bi, r (16 postings)

Common title words: analyst, data, people, research
Over-represented skills (lift vs the whole track, share inside the cluster): tableau (1.9x, 62%), power bi (1.6x, 44%), r (1.5x, 38%), sql (1.5x, 81%), looker (1.2x, 31%), python (1.1x, 75%)

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| power bi | 37.5 | 0 |
| r | 28.1 | 0 |
| looker | 28.1 | 0 |
| excel | 22.5 | 0 |
| aws | 21.9 | 0 |
| redshift | 15.6 | 0 |
| snowflake | 14.4 | 0 |
| qlik | 12.5 | 0 |

## C2: microsoft office, excel, power bi (6 postings)

Common title words: analyst, data, health, mid
Over-represented skills (lift vs the whole track, share inside the cluster): microsoft office (3.0x, 50%), excel (2.7x, 83%), power bi (1.8x, 50%)

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| excel | 63.3 | 0 |
| microsoft office | 50.0 | 0 |
| power bi | 38.3 | 0 |
| jira | 25.0 | 0 |
| llm apis | 8.3 | 0 |
| oracle | 8.3 | 0 |
| salesforce | 8.3 | 0 |
| icd-10 | 8.3 | 1 |

## C3: c++, r, python (6 postings)

Common title words: analyst, research, quantitative, city
Over-represented skills (lift vs the whole track, share inside the cluster): c++ (6.0x, 50%), r (2.0x, 50%), python (1.3x, 83%)

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| r | 50.0 | 0 |
| c++ | 50.0 | 0.5 |
| regression | 33.3 | 1 |
| statistics | 33.3 | 1 |
| clickhouse | 5.0 | 0 |
| go | 5.0 | 0 |
| grafana | 5.0 | 0 |
| rust | 5.0 | 0 |

## C4: google cloud, bigquery, jupyter (4 postings)

Common title words: analyst, data, analytics, business
Over-represented skills (lift vs the whole track, share inside the cluster): google cloud (9.0x, 100%), bigquery (7.2x, 100%), jupyter (6.8x, 75%), pandas (4.5x, 75%), looker (4.0x, 100%), sql (1.8x, 100%)

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| bigquery | 75.0 | 0 |
| looker | 75.0 | 0 |
| google cloud | 75.0 | 1 |
| time series | 25.0 | 0 |
| excel | 25.0 | 0 |
| google sheets | 25.0 | 0 |
| microsoft office | 25.0 | 0 |
| statistics | 25.0 | 1 |

## C5: analyst, quality, data (3 postings)

Common title words: analyst, quality, data, ai

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| clickhouse | 16.7 | 0 |

## C6: analyst, data, sf (1 postings)

Common title words: analyst, data, sf

| Top gaps inside the cluster | Demand % | Have |
|---|--:|--:|
| spark | 50.0 | 0.5 |
