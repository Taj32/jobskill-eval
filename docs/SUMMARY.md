# JobSkillEval in plain English

_Generated 2026-11-25 from e2 / ollama:gpt-oss:20b / e2_v2. Numbers update whenever the pipeline is re-run._

## The short version

I collected 27,440 public job postings from 332 companies, kept 566 entry-level US postings across three role families (counted once per family), and used a language model to list the skills each one asks for. Before trusting that reading I measured it against 40 postings that I had labelled by hand. My biggest gaps (skills employers ask for that I have least of) are, by role family: MLE / DS / AI Engineer: aws, c++ and tensorflow; Data Analyst: excel, power bi and looker; SWE / Data Engineer: c++, aws and typescript. **aws** is a top-10 gap in 3 of 3 role families, the most widespread gap I found. The AI reader was right 93% of the time on the skills it knows, and a hand check of 30 of its mistakes found 1 invented skill.

## The question

Which skills do entry-level tech and health-data jobs actually ask for, which of those am I missing, and what should I build to close the biggest gaps? Most advice on this is opinion. I wanted numbers I could defend, including how uncertain they are.

## What I did

1. **Collected.** I read the public job boards that companies publish through Greenhouse and Lever, politely (one request per second per site, obeying each site's robots.txt, identifying myself). No LinkedIn, Indeed or Glassdoor, and nothing behind a login.
2. **Cleaned and filtered.** I kept US postings from the last 90 days whose titles match one of three role families (A: ML / data science / AI engineer, B: data and health-data analyst, C: software and data engineer), removed duplicates and stripped personal details such as recruiter names and emails.
3. **Read each posting with a language model.** The model must list every skill and, for each, **quote the sentence that proves it**. If the quote is not word-for-word in the posting, the skill is thrown away. That one rule is what keeps the AI from making things up.
4. **Mapped wording to a dictionary** of 295 skills (so "k8s" and "Kubernetes" count as one skill). About 61% of the skills the model found map to the dictionary; the rest are rarer and are left out of the results.
5. **Scored demand and gaps.** Demand is the share of postings that ask for a skill, counting "required" more than "preferred" and weighting employers I am targeting more. A **gap** is demand multiplied by how little of it I already have. Every number comes with a margin of error from re-sampling the postings 1,000 times.
6. **Tested the AI reader.** I labelled 60 postings by hand, used 20 to tune the method, and kept 40 locked away until the end. I compared three readers on the locked set, then hand-checked the mistakes of the best one.
7. **Ranked projects.** For each project I might build, I added up the gaps it would close and divided by the time it takes, then checked how much the ranking changes if my time guesses are wrong.

## What I found

### What employers ask for

**MLE / DS / AI Engineer** (181 postings): python (75%), pytorch (28%), sql (21%), c++ (17%), llms (17%), aws (13%).

**Data Analyst (health-flavoured titles included; domain no longer required)** (36 postings): python (52%), sql (52%), tableau (27%), excel (23%), power bi (23%), looker (21%).
_Only 36 postings, so the ordering here is rough._

**SWE / Data Engineer** (349 postings): python (51%), c++ (29%), aws (22%), typescript (18%), go (18%), java (17%).

"%" is the share of postings that ask for the skill (weighted by how strongly). python is asked for by 30% or more of postings in every role family, which is why the interesting question is the gap, not the demand.

![Most requested skills, role family A](figures/demand_A.svg)
![Demand by role family](figures/heatmap_demand.svg)

### My biggest gaps

Ranked by gap (demand x how little I already have), with the margin of error in brackets.

**MLE / DS / AI Engineer** (181 postings)

| # | Skill | Demand | I have | Gap (margin) |
|--:|---|--:|--:|---|
| 1 | aws | 13% | 0 | 12.6 (8.3-16.9) |
| 2 | c++ | 17% | 0.5 | 12.6 (8.7-16.6) |
| 3 | tensorflow | 12% | 0.5 | 9.2 (5.8-13.1) |
| 4 | jax | 9% | 0 | 8.8 (5.2-13.0) |
| 5 | typescript | 9% | 0 | 8.8 (5.0-13.3) |
| 6 | ai agents | 10% | 0.5 | 7.8 (4.9-10.9) |
| 7 | kubernetes | 6% | 0 | 5.8 (3.0-9.1) |
| 8 | rust | 6% | 0 | 5.8 (2.8-9.4) |

_The top two (aws and c++) overlap within their margins of error: their order means nothing._

**Data Analyst (health-flavoured titles included; domain no longer required)** (36 postings)

| # | Skill | Demand | I have | Gap (margin) |
|--:|---|--:|--:|---|
| 1 | excel | 23% | 0 | 23.3 (11.7-36.7) |
| 2 | power bi | 23% | 0 | 23.1 (11.4-36.9) |
| 3 | looker | 21% | 0 | 20.8 (9.7-34.7) |
| 4 | r | 21% | 0 | 20.8 (8.3-33.3) |
| 5 | microsoft office | 15% | 0 | 14.7 (5.6-25.8) |
| 6 | aws | 11% | 0 | 11.1 (4.2-20.8) |
| 7 | bigquery | 11% | 0 | 11.1 (2.8-20.8) |
| 8 | redshift | 7% | 0 | 6.9 (0.0-16.7) |

_The top two (excel and power bi) overlap within their margins of error: their order means nothing. With only 36 postings the margins are wide; treat this list as a rough direction._

**SWE / Data Engineer** (349 postings)

| # | Skill | Demand | I have | Gap (margin) |
|--:|---|--:|--:|---|
| 1 | c++ | 29% | 0.5 | 21.8 (18.4-25.0) |
| 2 | aws | 22% | 0 | 21.5 (17.7-25.6) |
| 3 | typescript | 18% | 0 | 18.3 (14.5-22.0) |
| 4 | go | 18% | 0 | 17.8 (13.8-21.8) |
| 5 | linux | 16% | 0 | 15.7 (12.3-19.3) |
| 6 | kubernetes | 15% | 0 | 15.0 (11.8-18.4) |
| 7 | rust | 8% | 0 | 8.2 (5.6-11.1) |
| 8 | javascript | 16% | 1 | 8.0 (6.2-9.9) |

_The top two (c++ and aws) overlap within their margins of error: their order means nothing._

**Gaps that show up in more than one role family:** aws (A, B, C); c++ (A, B, C); typescript (A, C); kubernetes (A, C); rust (A, C).

![Biggest gaps, role family C](figures/gaps_C.svg)


### What to build next

Each project is scored by the gaps it would close, times 1.5 if it ends in something deployable or measurable, divided by the sessions it needs. My time estimates are guesses, so I re-ranked 1,000 times with every estimate randomly off by up to 50% and report how often each project stays first.

**MLE / DS / AI Engineer**

| # | Project | Value | #1 / top-3 if my estimates are off |
|--:|---|--:|--:|
| 1 | Deploy an existing project (CT segmentation or Clinical NLP) on AWS with CI/CD | 9.7 | 56% / 100% |
| 2 | TensorFlow and JAX re-implementation of an existing model with a benchmark | 9.0 | 43% / 100% |
| 3 | C++ systems project with benchmarks and unit tests | 5.4 | 1% / 57% |

_It is close: 'Deploy an existing project (CT segmentation or Clinical NLP) on AWS with CI/CD' stays first in only 56% of the re-rankings, so 'TensorFlow and JAX re-implementation of an existing model with a benchmark' is nearly as good._

**Data Analyst (health-flavoured titles included; domain no longer required)**

| # | Project | Value | #1 / top-3 if my estimates are off |
|--:|---|--:|--:|
| 1 | Power BI plus Excel dashboard on a public health dataset, published | 50.4 | 100% / 100% |
| 2 | Deploy an existing project (CT segmentation or Clinical NLP) on AWS with CI/CD | 9.4 | 0% / 100% |
| 3 | C++ systems project with benchmarks and unit tests | 2.9 | 0% / 53% |

**SWE / Data Engineer**

| # | Project | Value | #1 / top-3 if my estimates are off |
|--:|---|--:|--:|
| 1 | Deploy an existing project (CT segmentation or Clinical NLP) on AWS with CI/CD | 17.1 | 41% / 100% |
| 2 | Small Go service on Linux (REST API, Docker, CI) with load testing | 16.7 | 40% / 100% |
| 3 | C++ systems project with benchmarks and unit tests | 14.7 | 19% / 99% |

_It is close: 'Deploy an existing project (CT segmentation or Clinical NLP) on AWS with CI/CD' stays first in only 41% of the re-rankings, so 'Small Go service on Linux (REST API, Docker, CI) with load testing' is nearly as good._

**Optional extras.** aws ranks #1 in A, #6 in B, #2 in C. dbt ranks #27 in A, #14 in B, #32 in C.
As a rule of thumb, a skill ranked in the top 5 is worth building a deployed project around, and one ranked below 10 is low priority.

![Project ranking, role family C](figures/projects_C.svg)


### How good is the AI that reads the postings?

Of the skills I labelled that my dictionary knows, **plain keyword search** found 93% but was right only 71% of the time (what it most often added wrongly: machine learning, databases and system design). **The language model** was right 93% of the time but found 66%. So the model is trustworthy but misses a share, while keyword search misses little but raises many false alarms.

I also tried **showing the model worked examples** from my labelled postings. Overall score (F1) was 0.499 with examples versus 0.502 without. The margins of error overlap, so it made no measurable difference, and it reads about 3.1x as much text per posting. I kept the simpler version.

Counting every skill I labelled, including rarer ones outside the dictionary (only 37% are inside it), all three readers score lower. That is mostly a limit of the dictionary, not of the reader.

**Does it make things up?** I checked 30 of the 59 mistakes the model made on the locked test set. 24 were skills the posting really names that I had simply forgotten to label, 3 were wording mismatches, 2 were named but not really skills, and **1 was a true invention**. That is about 0.5% of everything it said (at most 2.3% with 95% confidence). The quote rule also rejected 5.5% of the skills it proposed before they ever reached the results.

_I have not yet re-labelled postings to measure my own consistency; that number will be added when I do._

![Keyword search vs language models](figures/extractors_closed.svg)
![Why the audited mistakes were wrong](figures/audit.svg)

## How much to trust this

- **Coverage.** Only 61% of the skills the model found are in the dictionary, so the results describe the well-known skills and leave out the rarer ones.
- **Demand is probably understated.** The model finds about 66% of the known skills, so real percentages are likely higher. The ranking of skills is more reliable than the percentages.
- **Small role families.** Role family B has under 60 postings, so its margins of error are wide.
- **Where the postings come from.** Only companies that publish through Greenhouse or Lever. That over-represents start-ups and tech companies and under-represents hospitals and banks, which mostly use other systems. This matters most for the health-data analyst role family.
- **One labeller.** The test labels are mine alone, and the audit shows I missed skills the postings name. That makes the model look slightly worse than it is.
- **Sub-roles.** The attempt to split each role family into sub-roles found weak structure in A, B and C, so I do not weight any sub-role.
- **My own skill ratings are self-assessed**, so the gap lists describe me, not anyone else. In the dashboard you can enter your own.

## What I would do next

- Build the project the ranking puts first, then re-run the pipeline: the gap for the skills it covers should shrink.
- Grow the skill dictionary from the most common unmapped phrases, so coverage rises above 61%.
- Add postings from hospital and bank career sites (other systems) to reduce the biggest sampling bias.
- Re-label the 15 repeat postings after a few days and report my own consistency.

**What would change my mind:** if a larger, more varied sample moved the top gaps, or if re-labelling showed I am inconsistent, I would trust the current ordering less.

## Glossary

- **Demand**: the share of postings that ask for a skill, counting required skills more than preferred ones.
- **Gap**: demand x (1 - how much I already have). A skill everyone asks for that I lack scores high.
- **Margin of error (95% CI)**: the range the number would likely fall in if I had collected a different sample of postings.
- **Rank stability**: how often a skill stays in the top 30 when the postings are re-sampled.
- **Precision / recall / F1**: of the skills the reader said were there, how many were right; of the skills that really were there,
  how many it found; and one number that balances the two.
- **Evidence quote**: the exact sentence from the posting that the AI must give for each skill; if it is not in the posting, the skill
  is discarded.
- **Held-out test set**: 40 hand-labelled postings that were kept out of all tuning.
