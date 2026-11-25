# Funnel: Track B (Data Analyst (health-flavoured titles included; domain no longer required))

Snapshot 2026-11-24. Generated 2026-11-24 23:39 UTC. Tracks are title-defined: one posting can appear in several tracks.

**Main-stratum postings: 35 (target 150): SHORT by 115.** Shortfalls are reported, not padded.

| Stage | Remaining | Dropped here | greenhouse | lever |
|---|---:|---:|---:|---:|
| Raw (fetched + manual) | 27475 | | 22181 | 5294 |
| Date (<= window days) | 24106 | 3369 | 21347 | 2759 |
| Geography (United States only) | 18267 | 5839 | 16179 | 2088 |
| Title include | 71 | 18196 | 59 | 12 |
| Title exclude | 55 | 16 | 45 | 10 |
| Years of experience (strata, no drops) | 55 | 0 | 45 | 10 |
| Healthcare flag (a tag; drops only if configured) | 55 | 0 | 45 | 10 |
| Dedupe | 52 | 3 | 42 | 10 |

Final kept: **52**; by stratum: internship 6, main 35, stretch 11. Clones collapsed by dedupe: 3.

## Main stratum breakdown

- By source: greenhouse 27, lever 8
- By geography: dc 3, nyc 10, philadelphia 2, unplaced 1, us_other 17, us_remote 2
- Healthcare flag: no 31, yes 4

## Main stratum composition (is this a good corpus?)

- 35 postings from 27 companies.
- Years of experience stated: 17 (49%); not stated: 18 (51%). Unstated counts as main until S3 reconciles it with the LLM.
- Early-career signal in title/text: 8 (23%).

**Top companies (share of main; heavy concentration skews the gap analysis):**

- recidiviz: 3 (9%)
- rvo-health: 3 (9%)
- stevens-capital-management: 3 (9%)
- accenture: 2 (6%)
- drw: 2 (6%)
- avride: 1 (3%)
- charterup: 1 (3%)
- cloudflare: 1 (3%)
- figure: 1 (3%)
- graham-capital-management: 1 (3%)

**Most common kept titles:**

- Data Analyst: 9
- Quantitative Research Analyst: 2
- Data Analyst II: 2
- People Data Analyst: 2
- Recruiting Research Analyst (Entry Level): 1
- Data Quality Analyst- Autonomous Vehicles : 1
- Security Research Analyst, WAF Managed Rules: 1
- Data Analyst, Exploration: 1
- Data Analyst - Business Intelligence: 1
- Data Quality Analyst: 1
- AI Quality Analyst -  Flexible Hours: 1
- Fundamental Research Analyst: 1
- Business Data Analyst: 1
- Impact Analytics Data Analyst: 1
- Data Analyst (Entry-Level): 1

**Evenly spaced sample of kept titles (look for false positives):**

- AI Quality Analyst -  Flexible Hours
- Business Data Analyst
- Data Analyst
- Data Analyst (Entry-Level)
- Data Analyst - Business Intelligence
- Data Analyst II
- Data Analyst, Exploration
- Data Analyst, SF
- Data Quality Analyst
- Data Quality Analyst- Autonomous Vehicles 
- Economic Research Analyst / Junior Data Scientist - 1089
- Entry-Level Occupational Safety and Health Data Analyst
- Fundamental Research Analyst
- Impact Analytics Data Analyst
- Junior Data Analyst
- Mid Level Data Analyst
- People Data Analyst
- Programmer Analyst - (entry-level data analyst/data scientist) Marketing Analytics
- Quantitative Research Analyst
- Quantitative Research Analyst - Jersey City, NJ
- Quantitative Research Analyst - Remote 
- Recruiting Research Analyst (Entry Level)
- Research Analyst (Product Launchpad Program - June 2027)
- Security Research Analyst, WAF Managed Rules

## Diagnostics (tune the filters from these)

**Most common locations dropped by the geography filter:**

- London, England, United Kingdom: 120
- Singapore: 105
- Bangalore, Karnataka, India: 99
- Dublin, Ireland: 95
- Bristol, UK: 90
- Bengaluru, India: 89
- Bengaluru, India; Bengaluru: 87
- London; London, Greater London, England, United Kingdom: 79
- London, United Kingdom - Deliveroo: 69
- Hong Kong, Hong Kong: 69
- Auckland, NZ; Auckland, New Zealand: 66
- Tokyo, Japan: 62
- London, United Kingdom: 56
- Dublin; Ireland Locations: 53
- Singapore; Singapore Locations: 51

**Why titles were excluded:**

- excluded:senior: 9
- excluded:sr: 4
- excluded:lead: 1
- excluded:director: 1
- excluded:II: 1

**Dropped at title-include but matching a hint word (did a regex miss a real role?):**

-  Accounts Payable & Expense Operations Analyst (Contractor)
-  Platform Analytics Engineer, Hyperscale Line of Business
-  Production Planner / Scheduler / Analyst
-  Senior Analyst, Payment Integrity
- 2027 Summer Internship - Sector Analyst, Proprietary Research
- 2028 Point72 Academy Investment Analyst Summer Internship Program - US
- AI & Data Analytics Opportunities
- AI Consulting Associate Program (AI CAP) People Analytics Intern - Summer 2027
- AI Conversation Recording Contributor - Eastern Punjabi/Punjabi (India)
- Accounts Payable Analyst
- Accounts Receivable Analyst
- Accounts Receivable Operations Analyst
- Acquisition Program Analyst, Journeyman
- Acquisition Program Analyst, Junior
- Acquisition Program Analyst, Senior
- AddeGrad Program (2027) - Client Solutions Analyst
- Addegrad Program (2027) - Client Solutions Analyst 
- Agentic Manufacturing Test & Data Engineer – Line Telemetry & Analytics
- All Source Analyst
- Alternative Data Management - Analyst
- Alternatives Distribution, Outbound Specialist - Analyst/ Associate
- Alternatives, Operational Due Diligence Analyst - Assistant Vice President
- Alternatives, Operational Due Diligence Analyst - Vice President
- Analyst Relations Manager
- Analyst Relations Senior Manager
