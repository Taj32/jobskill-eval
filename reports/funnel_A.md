# Funnel: Track A (MLE / DS / AI Engineer)

Snapshot 2026-11-25. Generated 2026-11-25 17:17 UTC. Tracks are title-defined: one posting can appear in several tracks.

**Main-stratum postings: 181 (target 150): MEETS.** Shortfalls are reported, not padded.

| Stage | Remaining | Dropped here | greenhouse | lever |
|---|---:|---:|---:|---:|
| Raw (fetched + manual) | 27440 | | 22163 | 5277 |
| Date (<= window days) | 24071 | 3369 | 21322 | 2749 |
| Geography (United States only) | 18260 | 5811 | 16178 | 2082 |
| Title include | 721 | 17539 | 634 | 87 |
| Title exclude | 325 | 396 | 266 | 59 |
| Years of experience (strata, no drops) | 325 | 0 | 266 | 59 |
| Healthcare flag (a tag; drops only if configured) | 325 | 0 | 266 | 59 |
| Dedupe | 308 | 17 | 254 | 54 |

Final kept: **308**; by stratum: internship 55, main 181, stretch 72. Clones collapsed by dedupe: 17.

## Main stratum breakdown

- By source: greenhouse 153, lever 28
- By geography: boston 19, dc 18, nyc 33, unplaced 5, us_other 87, us_remote 19
- Healthcare flag: no 168, yes 13

## Main stratum composition (is this a good corpus?)

- 181 postings from 88 companies.
- Years of experience stated: 61 (34%); not stated: 120 (66%). Unstated counts as main until S3 reconciles it with the LLM.
- Early-career signal in title/text: 27 (15%).

**Top companies (share of main; heavy concentration skews the gap analysis):**

- accenture: 19 (10%)
- lila-sciences: 13 (7%)
- scale-ai: 6 (3%)
- innodata: 5 (3%)
- sharkninja: 5 (3%)
- avride: 4 (2%)
- databricks: 4 (2%)
- figure: 4 (2%)
- jane-street: 4 (2%)
- the-allen-institute-for-artificial-intelligence: 4 (2%)

**Most common kept titles:**

- Data Scientist: 9
- Forward Deployed Engineer: 8
- Machine Learning Engineer: 7
- Applied AI Engineer: 5
- Data Science Practitioner: 2
- AI Researcher - New Grad (PhD): 2
- AI Researcher - New Grad (BS/MS): 2
- Research Engineer: 2
- Machine Learning Researcher: 2
- Associate Research Scientist, Real World Evidence: 2
- Cleared GenAI Engineer: 1
- Cleared AI/ML Engineer: 1
- Cleared Computer Vision Scientist  : 1
- SAP AI Developer: 1
- Jr. Data Scientist: 1

**Evenly spaced sample of kept titles (look for false positives):**

-  Palantir Forward Deployed Engineer (Secret cleared) 
- AI Data Scientist 
- AI Engineer – Forward Deployed Engineering (AI FDE)
- AI Research Scientist
- AI Scientist - Biomedical Multimodal Modeling
- Applied AI Analyst -  Flexible Hours
- Applied ML Scientist 
- BioMedical AI Research Engineer
- Cubist Data Scientist
- Data Scientist - Fluent English
- Data Scientist – Analytics 
- Economic Research Analyst / Junior Data Scientist - 1089
- Forward Deployed Engineer - Entry Level
- Forward Deployed Research Scientist
- Helix AI Engineer, Perception
- Junior Machine Learning Engineer
- ML Research Scientist, Scientific Evaluations
- Machine Learning Engineer – Motion Planning & Prediction
- Machine Learning Research Engineer
- Machine Learning Scientist, BioML
- Platform Engineer - AI Engineering
- Research Engineer, AI
- Research Scientist / Research Engineer, Automated Safety
- Research Scientist, Robot Learning - Continual Adaptation
- Robotics Applied Scientist, Spatio-Temporal Scene Understanding & Memory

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

- excluded:senior: 165
- excluded:staff: 90
- excluded:sr: 74
- excluded:principal: 17
- excluded:lead: 14
- excluded:II: 11
- excluded:manager: 10
- excluded:director: 8
- excluded:architect: 4
- excluded:III: 3

**Dropped at title-include but matching a hint word (did a regex miss a real role?):**

-  Principal Scientist, Biology
-  Senior Software Engineer, AI Memory Systems & Resource Management (Architecture)
- (Senior) Scientist, Machine Learning
- (Senior) Scientist, Optical Technologies
- (Senior) Scientist, Translational Biology
- 2027 - AI and People Transformation Intern, NYC
- 2027 Health AI Scholar, Digital Health Algorithms Team
- 2027 Hearst AI Newsroom Developer Fellowship Program
- 2027 Internship - Software Engineer (AI/ML)
- 2027 Spring/Summer PhD Intern, AI Research
- 2027 Summer Intern, Generative AI based Imaging and Video R&D
- 2027 Summer Internship - Fundamental Researcher, Canvas
- 2027 Summer Internship - Sector Analyst, Proprietary Research
- AI & Data Analytics Opportunities
- AI & Software Engineering Lead 
- AI & Software Engineering Manager
- AI & Software Engineering Senior Manager
- AI Accelerator Architect
- AI Accelerator Design Verification Engineer - Full Time
- AI Accelerator Physical Design Engineer - Full Time
- AI Advisor 
- AI Agent Product Manager
- AI Agentic Workflow Reviewer
- AI Applied Engineer
- AI Architect
