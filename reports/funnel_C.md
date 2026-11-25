# Funnel: Track C (SWE / Data Engineer)

Snapshot 2026-11-25. Generated 2026-11-25 17:17 UTC. Tracks are title-defined: one posting can appear in several tracks.

**Main-stratum postings: 349 (target 150): MEETS.** Shortfalls are reported, not padded.

| Stage | Remaining | Dropped here | greenhouse | lever |
|---|---:|---:|---:|---:|
| Raw (fetched + manual) | 27440 | | 22163 | 5277 |
| Date (<= window days) | 24071 | 3369 | 21322 | 2749 |
| Geography (United States only) | 18260 | 5811 | 16178 | 2082 |
| Title include | 1885 | 16375 | 1708 | 177 |
| Title exclude | 728 | 1157 | 621 | 107 |
| Years of experience (strata, no drops) | 728 | 0 | 621 | 107 |
| Healthcare flag (a tag; drops only if configured) | 728 | 0 | 621 | 107 |
| Dedupe | 685 | 43 | 586 | 99 |

Final kept: **685**; by stratum: internship 109, main 349, stretch 227. Clones collapsed by dedupe: 43.

## Main stratum breakdown

- By source: greenhouse 297, lever 52
- By geography: boston 10, dc 16, nyc 65, philadelphia 3, unplaced 11, us_other 218, us_remote 26
- Healthcare flag: no 338, yes 11

## Main stratum composition (is this a good corpus?)

- 349 postings from 126 companies.
- Years of experience stated: 161 (46%); not stated: 188 (54%). Unstated counts as main until S3 reconciles it with the LLM.
- Early-career signal in title/text: 56 (16%).

**Top companies (share of main; heavy concentration skews the gap analysis):**

- accenture: 19 (5%)
- stripe: 16 (5%)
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
- Angular Full Stack Developer
- Backend Engineer, Core Technology
- Campus Full Time 2027 - Software Developer
- Data Engineer Brazil
- Flight Software Engineer
- Frontend Engineer
- Full-Stack Engineer - Fleet Management
- Internal Auditor I (2027 Early Career Program)
- Mid Level Cloud Software Engineer
- RF Software Engineer Level 0
- Software Developer - Android (US)
- Software Development Engineer I
- Software Engineer (New Grad December 2026)
- Software Engineer - Customer Lifecycle
- Software Engineer - Internal Tools
- Software Engineer I (Factory Platform)
- Software Engineer I, General
- Software Engineer, Ads Product 
- Software Engineer, C#
- Software Engineer, Data Primitives
- Software Engineer, GPU Performance
- Software Engineer, Kernels/CUDA (C++)
- Software Engineer, New Grad
- Software Engineer, Robot Manufacturing

## Diagnostics (tune the filters from these)

**Most common locations dropped by the geography filter:**

- London, England, United Kingdom: 116
- Singapore: 104
- Bangalore, Karnataka, India: 96
- Dublin, Ireland: 95
- Bristol, UK: 90
- Bengaluru, India; Bengaluru: 85
- London; London, Greater London, England, United Kingdom: 80
- Bengaluru, India: 78
- Hong Kong, Hong Kong: 69
- London, United Kingdom - Deliveroo: 68
- Auckland, NZ; Auckland, New Zealand: 66
- Tokyo, Japan: 62
- London, United Kingdom: 56
- Dublin; Ireland Locations: 55
- Singapore; Singapore Locations: 51

**Why titles were excluded:**

- excluded:senior: 607
- excluded:staff: 286
- excluded:II: 73
- excluded:sr: 64
- excluded:principal: 43
- excluded:manager: 35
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
-  Justice Sales Engineer 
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
