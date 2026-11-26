# JobSkillEval in plain English

_Generated 2026-11-25 from e2 / ollama:gpt-oss:20b / e2_v2. Numbers update whenever the pipeline is re-run._

## The short version

I collected 27,440 public job postings from 332 companies, kept 566 entry-level US postings across three role families (counted once per family), and used a language model to list the skills each one asks for. Before trusting that reading I measured it against 40 postings that I had labelled by hand. The most requested skills are, by role family: MLE / DS / AI Engineer: python, pytorch and sql; Data Analyst: python, sql and tableau; SWE / Data Engineer: python, c++ and aws. The AI reader was right 93% of the time on the skills it knows, and a hand check of 30 of its mistakes found 1 invented skill.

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

### How good is the AI that reads the postings?

Of the skills I labelled that my dictionary knows, **plain keyword search** found 93% but was right only 71% of the time (what it most often added wrongly: machine learning, databases and system design). **The language model** was right 93% of the time but found 66%. So the model is trustworthy but misses a share, while keyword search misses little but raises many false alarms.

I also tried **showing the model worked examples** from my labelled postings. Overall score (F1) was 0.499 with examples versus 0.502 without. The margins of error overlap, so it made no measurable difference, and it reads about 3.1x as much text per posting. I kept the simpler version.

Counting every skill I labelled, including rarer ones outside the dictionary (only 37% are inside it), all three readers score lower. That is mostly a limit of the dictionary, not of the reader.

**Does it make things up?** I checked 30 of the 59 mistakes the model made on the locked test set. 24 were skills the posting really names that I had simply forgotten to label, 3 were wording mismatches, 2 were named but not really skills, and **1 was a true invention**. That is about 0.5% of everything it said (at most 2.3% with 95% confidence). The quote rule also rejected 5.5% of the skills it proposed before they ever reached the results.

_I have not yet re-labelled postings to measure my own consistency; that number will be added when I do._

## How much to trust this

- **Coverage.** Only 61% of the skills the model found are in the dictionary, so the results describe the well-known skills and leave out the rarer ones.
- **Demand is probably understated.** The model finds about 66% of the known skills, so real percentages are likely higher. The ranking of skills is more reliable than the percentages.
- **Small role families.** Role family B has under 60 postings, so its margins of error are wide.
- **Where the postings come from.** Only companies that publish through Greenhouse or Lever. That over-represents start-ups and tech companies and under-represents hospitals and banks, which mostly use other systems. This matters most for the health-data analyst role family.
- **One labeller.** The test labels are mine alone, and the audit shows I missed skills the postings name. That makes the model look slightly worse than it is.
- **Sub-roles.** The attempt to split each role family into sub-roles found weak structure in A, B and C, so I do not weight any sub-role.
- **My own skill ratings are self-assessed**, so the gap lists describe me, not anyone else. In the dashboard you can enter your own.

## What I would do next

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
