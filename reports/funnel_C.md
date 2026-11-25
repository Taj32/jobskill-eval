# Funnel: Track C (SWE / Data Engineer)

Snapshot 2026-11-24. Generated 2026-11-24 23:39 UTC. Tracks are title-defined: one posting can appear in several tracks.

**Main-stratum postings: 348 (target 150): MEETS.** Shortfalls are reported, not padded.

| Stage | Remaining | Dropped here | greenhouse | lever |
|---|---:|---:|---:|---:|
| Raw (fetched + manual) | 27475 | | 22181 | 5294 |
| Date (<= window days) | 24106 | 3369 | 21347 | 2759 |
| Geography (United States only) | 18267 | 5839 | 16179 | 2088 |
| Title include | 1890 | 16377 | 1708 | 182 |
| Title exclude | 732 | 1158 | 621 | 111 |
| Years of experience (strata, no drops) | 732 | 0 | 621 | 111 |
| Healthcare flag (a tag; drops only if configured) | 732 | 0 | 621 | 111 |
| Dedupe | 687 | 45 | 586 | 101 |

Final kept: **687**; by stratum: internship 111, main 348, stretch 228. Clones collapsed by dedupe: 45.

## Main stratum breakdown

- By source: greenhouse 296, lever 52
- By geography: boston 10, dc 15, nyc 64, philadelphia 4, unplaced 11, us_other 218, us_remote 26
- Healthcare flag: no 336, yes 12

## Main stratum composition (is this a good corpus?)

- 348 postings from 127 companies.
- Years of experience stated: 161 (46%); not stated: 187 (54%). Unstated counts as main until S3 reconciles it with the LLM.
- Early-career signal in title/text: 57 (16%).

**Top companies (share of main; heavy concentration skews the gap analysis):**

- accenture: 18 (5%)
- stripe: 15 (4%)
- xai: 15 (4%)
- doordash: 13 (4%)
- fantom: 13 (4%)
- affirm: 8 (2%)
- atoms-cssmerge: 8 (2%)
- neuralink: 8 (2%)
- jane-street: 7 (2%)
- palantir: 7 (2%)

**Most common kept titles:**

- Data Engineer: 15
- Software Engineer: 13
- Full Stack Software Engineer: 3
- Robotics Software Engineer: 3
- Software Engineer, New Grad: 3
- Software Engineer - New Grad: 3
- RF Software Engineer Level 3: 3
- RF Software Engineer Level 2: 3
- Full Stack Engineer: 2
- Software Engineer I, Fullstack (Search): 2
- Software Engineer I, Backend (Continuous Delivery): 2
- Software Engineer I, Backend (Streaming Infra): 2
- Software Engineer - Customer Lifecycle: 2
- Full-Stack Engineer - Fleet Management: 2
- Back-End Engineer - Fleet Management: 2

**Evenly spaced sample of kept titles (look for false positives):**

-  Flight Software Engineer
- Application Software Engineer
- Backend Engineer, Link
- Cleared Data Engineer
- Data Engineer | 10057
- Flight Software Engineer (All Levels)
- Full Stack Engineer
- Google Cloud Platform (GCP) Data Engineer
- Jr. Software Engineer 
- Mobile Android Engineer
- RF Software Engineer Level 2
- Software Developer - Business Applications & Analytics
- Software Development Engineer in Test I
- Software Engineer - AI Product
- Software Engineer - Data Platform
- Software Engineer - New Grad
- Software Engineer I - Community Growth
- Software Engineer I, Payments
- Software Engineer, Ads Serving
- Software Engineer, C++
- Software Engineer, Data Warehouse Analytics
- Software Engineer, Growth
- Software Engineer, Linux Kernel
- Software Engineer, New Grad - Query Engines
- Software Engineer, Robotics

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

- excluded:senior: 608
- excluded:staff: 285
- excluded:II: 73
- excluded:sr: 64
- excluded:principal: 43
- excluded:manager: 36
- excluded:lead: 32
- excluded:III: 10
- excluded:director: 4
- excluded:architect: 3

**Dropped at title-include but matching a hint word (did a regex miss a real role?):**

-  AI Engineer- Assistant Vice President
-  Applications Engineering Tech Lead - Ethernet
-  Cyber Security Engineer Senior
-  Embedded Controls Engineer, Airborne Electronic Hardware
-  Hardware Systems Engineer
-  IT Support Engineer
-  Integration & Test Engineer II
-  Lead, Engine Assembly Design Engineer
-  Palantir Forward Deployed Engineer (Secret cleared) 
-  Senior Application Security Engineer - Vice President
-  Senior Integration & Test Engineer II
-  Senior Network Engineer
-  Senior RF Test Engineer I
-  Senior Spacecraft Operations Engineer II- Secret Clearance Preferred
-  ServiceNow Senior Developer
-  SharePoint Migration Systems Engineer 
-  Sr. Staff Physical Design Engineer
-  Sr/Staff Digital Design Engineer 
-  Staff Cloud Detection & Response Engineer
-  Systems and Software Test Engineer IV
- .NET and Power Platform App Developer 
- 2027 Electrical Engineer Intern 
- 2027 Engineering Development Program 
- 2027 Hearst AI Newsroom Developer Fellowship Program
- 2027 Internship - Analog Design Engineer
