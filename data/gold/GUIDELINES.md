# Gold-set annotation guidelines (v1)

Purpose: decide, per posting, which skills a posting asks for, so extractors can be scored against you.
One annotator (you); agreement is between your pass 1 and a blind pass 2 at least 5 days later.

## The unit
For each posting, a set of **(skill, requirement)** pairs. Presence is scored first; requirement second.

## What counts as a skill (label it)
- Languages, frameworks, libraries, cloud services, databases, tools, platforms: *Python, React, PyTorch, S3, Postgres, Tableau, Docker*.
- Methods and named competencies written as a skill: *machine learning, A/B testing, ETL, data modeling, system design*.
- Domain standards: *FHIR, HL7, ICD-10, Epic*.
- Label **every skill the posting names**, at the level it names it: "AWS (S3, Lambda)" is three skills; "SageMaker" alone is
  one skill (do NOT also label AWS: parents are added later by code).

## What does not count (do not label)
- **Soft skills** (communication, teamwork, leadership, problem solving). Not extracted, not scored.
- **Duties without a named tool or method**: "build dashboards", "write clean code", "analyze data" name no skill.
  "Build dashboards in Tableau" names Tableau: label Tableau only.
- **Implied skills**: never label what a role "usually needs" (a data scientist posting that never says SQL has no SQL).
- Years of experience, degrees, clearances, certifications-as-credentials (a skill-like cert such as "AWS Certified" counts as AWS only if the
  posting asks for AWS knowledge).
- The company's own products and customers, benefits, perks, EEO text, salary text.
- Anything in a "Who we are / About us" section describing the company's stack, unless the posting says you will work with it.

## "Or" lists and slashes
- "Python or R" -> both, with the same requirement. "Java/C++" -> both. "SQL and/or NoSQL" -> both.
- "Experience with one of: Spark, Flink, Beam" -> all three, **preferred**, unless the heading makes them required.

## Requirement level
- **required**: under Requirements / Basic or Minimum Qualifications / What you'll need / You have / Must have, or phrased with
  must, required, proficiency in, strong experience in.
- **preferred**: under Preferred / Nice to have / Bonus / A plus, or phrased with ideally, familiarity with, exposure to,
  experience with ... is a plus.
- **unspecified**: the skill is named but no heading or cue says how much it matters (typically in Responsibilities or a
  paragraph). Do not guess "required" from tone.
- When one skill appears several times, use its **strongest** requirement.

## Names and variants
- Type it however the posting writes it ("k8s", "Node", "scikit learn"): the dictionary maps variants to one skill.
- A skill the dictionary does not know is saved automatically as a **new skill** (🆕). Do not skip it: unknown skills are exactly
  what the dictionary needs to learn. Use a short, standard name.
- Compounds ("C/C++", "JavaScript/TypeScript") are fine: they become two skills.

## Process rules
- **Test postings are labeled from blank**: no E0 prefill, no looking at extractor output, no LLM help. Dev postings may be
  prefilled from E0 (the labeler button); correct the prefill, do not trust it.
- Read the whole posting once, then label. 4-5 minutes per posting is the target; do not hunt for completeness past that.
- A posting with no named skills is allowed: tick the box in the labeler and mark it done.
- **Pass 2** (the 15 re-label postings, at least 5 days after pass 1): do not look at your pass-1 labels or notes. The labeler hides them.
- If these rules need a change, write the change and its date below and keep going (do not relabel earlier postings).

## Change log
- v1 (2026-11-24): initial rules; soft skills excluded (matches extraction; deviation from the spec's "labeled but scored separately").
