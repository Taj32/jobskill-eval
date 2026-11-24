# JobSkillEval

Evaluated LLM skill-extraction pipeline over public ATS job postings: finds the skill gaps
between three resumes (A: MLE/DS/AI, B: Health Data Analyst, C: SWE/DE) and current entry-level
postings, and measures how trustworthy the extraction is. Spec: `docs/SPEC.md`.

**Status: Session 1 of 8 (ingestion).** Nothing below S1 exists yet.

## Hard rules
No LinkedIn / Indeed / Glassdoor. Public ATS APIs (Greenhouse, Lever, Ashby), seed lists for
company names only, and hand-pasted postings. Polite client: robots.txt, >=1 s per host,
descriptive User-Agent with a contact email, backoff on 429/5xx, cache everything.

## Setup (Windows PowerShell)
```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python tasks.py setup            # pip install -e ".[dev]"
copy .env.example .env           # then edit CONTACT_EMAIL (and later GROQ_API_KEY)
$env:PYTHONUTF8 = "1"            # avoid cp1252 console crashes on emoji in seed lists
python tasks.py ci               # ruff + pytest, fully offline
```
`make setup && make test` also works where make exists (CI uses Ubuntu); `tasks.py` is the real runner.

## S1 run order
```powershell
copy data\reference\truth_file.json data\reference\truth_file.json   # gitignored, personal
python -m jobskill.cli truth-validate --load      # must print OK before S3
python -m jobskill.cli init-db
python -m jobskill.cli seeds-fetch                # downloads seed lists (names/tokens only)
python -m jobskill.cli seeds-parse
python -m jobskill.cli resolve                    # tokens found in seed apply URLs
python -m jobskill.cli resolve --probe            # + guess slugs for unresolved companies (~10 min)
python -m jobskill.cli review-list                # confirm probe hits, set status: accepted
python -m jobskill.cli fetch --limit-companies 3  # smoke test first
python -m jobskill.cli fetch
python -m jobskill.cli report                     # S1 acceptance: >=40 resolved-or-manual per track
```
If `seeds-fetch` reports a 404, save the file from your browser into `data/seeds/<date>/` and
run `seeds-parse --file <path>`; fix the URL in `config/seeds.yaml`.

## Layout
`config/` yaml settings and the company list (names only) - `src/jobskill/` code -
`tests/` offline fixtures only (synthetic, shaped like the documented API responses) -
`data/raw/<date>/` response cache (gitignored) - `data/reference/ats_tokens.yaml` resolved boards.
