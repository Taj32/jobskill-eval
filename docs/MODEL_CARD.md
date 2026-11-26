# Model card: the skill extractors

_Generated 2026-11-25. Scope: the three ways this project reads skills out of a job posting._

## What the models are

| Name | What it is |
|---|---|
| **E0** | A rule-based baseline: dictionary and alias matching with simple section rules for required vs preferred. No machine learning. |
| **E2** | A language model (`ollama:gpt-oss:20b / e2_v2`) run locally, zero-shot, constrained to a JSON schema. For every skill it must return the exact sentence that proves it. |
| **E3** | E2 plus three worked examples, chosen by similarity from my 20 development postings. Compared with E2, not adopted. |

E2 is the extractor behind the published gap analysis. No model was trained or fine-tuned in this project.

## Intended use

Estimating which named skills entry-level job postings ask for, and how strongly (required, preferred, unspecified), to study skill demand in aggregate.

**Not intended for:** screening, ranking or rejecting applicants; any decision about an individual; postings outside the scope below (non-US, non-English, senior roles).

## Evaluation data

60 postings labelled by hand by one annotator (me): 20 development postings used to tune prompts and choose examples, and 40 locked test postings scored once per final configuration. Soft skills (communication, teamwork) are excluded. Labels follow written guidelines (`data/gold/GUIDELINES.md`). Only 37% of the labelled skills are in the 295-skill dictionary, so results are reported twice: on dictionary skills only ("closed") and on all labelled skills ("open").

## Results on the locked test set (95% bootstrap intervals over postings)

**Dictionary skills only**

| Reader | Precision | Recall | F1 | Requirement level correct |
|---|---|---|---|---|
| E0 keyword search | 0.711 (0.64-0.77) | 0.933 (0.90-0.96) | 0.807 (0.75-0.85) | 0.622 (0.53-0.70) |
| E2 language model (zero-shot) | 0.931 (0.87-0.98) | 0.657 (0.60-0.71) | 0.770 (0.72-0.81) | 0.718 (0.61-0.81) |
| E3 language model (few-shot) | 0.943 (0.88-0.99) | 0.639 (0.57-0.70) | 0.762 (0.71-0.81) | 0.746 (0.65-0.83) |

**All labelled skills (including rarer ones outside the dictionary)**

| Reader | Precision | Recall | F1 | Requirement level correct |
|---|---|---|---|---|
| E0 keyword search | 0.711 (0.64-0.77) | 0.350 (0.29-0.41) | 0.469 (0.41-0.53) | 0.622 (0.53-0.70) |
| E2 language model (zero-shot) | 0.862 (0.80-0.91) | 0.355 (0.30-0.41) | 0.502 (0.44-0.56) | 0.733 (0.63-0.82) |
| E3 language model (few-shot) | 0.878 (0.80-0.94) | 0.349 (0.30-0.39) | 0.499 (0.44-0.55) | 0.745 (0.65-0.83) |

| Reader | Quote check rejected | Wrong skills / all predicted (open) | Seconds per 1,000 postings | Hosted-equivalent $ per 1,000 |
|---|--:|--:|--:|--:|
| E0 keyword search | n/a | 28.9% | 67 | 0.00 |
| E2 language model (zero-shot) | 5.5% | 13.8% | 8435 | 0.38 |
| E3 language model (few-shot) | 8.5% | 12.2% | 8052 | 0.62 |

## Audit of the mistakes

I judged 30 of the 59 false positives of the E2 reader on the test set (51% of them):

- **Posting names it; my labels missed it**: 24 (80%; 95% interval 63% to 90%)
- **Wording or mapping mismatch**: 3 (10%; 95% interval 3% to 26%)
- **Named, but not a skill**: 2 (7%; 95% interval 2% to 21%)
- **Not in the posting at all**: 1 (3%; 95% interval 1% to 17%)

Scored predictions have already passed the evidence check, so a fabrication here is a leak in that check. Measured precision is 0.862; if posting-supported items count as correct it is 0.986. Fabrications are about 0.5% of all predictions (at most 2.3% at 95% confidence).

## Where E2 goes wrong

- Most often missed (postings): new:data analysis (11), unit testing (8), data pipelines (8), data visualization (7), llms (6), machine learning (6), data quality (6) and statistics (6)
- Most often added without a matching label: looker (2), llms (2), .net (1), new:web and mobile application development (1), new:prompting skill (1), python (1), javascript (1) and sql (1)

## Label reliability

Self-agreement (re-labelling a subset after a delay) has not been measured yet.

## Limitations

- One annotator, so the labels carry one person's judgement; the audit shows they also miss skills the postings name.
- The reader only returns skills phrased in the posting; implied skills are not inferred, by design.
- Long postings are cut at 12,000 characters before reading.
- Postings come from Greenhouse and Lever boards only.
- The reader was tuned on development postings, and the prompt was first written after reading about 15 corpus outputs before the labelled set existed; any overlap with the test set is incidental.
- Gap and demand numbers depend on a 295-skill dictionary; skills outside it are not counted.

## Ethical considerations

Inputs are public job postings; personal details such as recruiter names and emails are removed before analysis. The system describes postings, not people, and no fairness evaluation across demographic groups is possible or claimed.

## Reproducing this

Everything is seeded and versioned (`config/`, `docs/DECISIONS.md`). Run `python -m jobskill.cli eval-score --split test` and `python -m jobskill.cli build-report`.
