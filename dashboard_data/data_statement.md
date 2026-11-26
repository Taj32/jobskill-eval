# Data statement

_Generated 2026-11-25. Snapshot date: 2026-11-25._

## Sources

Public job postings from the career boards that companies publish through **Greenhouse** and **Lever** (their documented public board APIs). Company lists came from public GitHub lists of new-graduate roles plus my own curated targets. **Ashby** is excluded because its API's robots.txt disallows crawlers. **LinkedIn, Indeed and Glassdoor are never used.** Nothing behind a login is accessed. The raw snapshot has 27,440 postings from 332 companies.

## How it was collected

A polite client: at most one request per second per host, robots.txt honoured, a User-Agent that names the project and gives a contact address, exponential backoff, and a dated on-disk cache so a page is fetched once.

## What was kept

United States postings from the last 90 days whose **titles** match one of three role families (A: MLE / DS / AI engineer; B: data and health-data analyst; C: new-grad software / data engineer), de-duplicated across locations. Postings are split into a `main` stratum (fits a new graduate), `stretch` (asks 3+ years) and `internship`; the gap analysis uses `main` only.

| Role family | Candidate rows | Kept (main) | Stretch | Internship |
|---|--:|--:|--:|--:|
| A | 27,440 | 181 | 72 | 55 |
| B | 27,440 | 36 | 10 | 6 |
| C | 27,440 | 349 | 227 | 109 |

## Personal data

Recruiter names, emails, phone numbers and profile links are stripped from stored text. Only short evidence quotes (at most 200 characters) and posting metadata are exported or published; full posting text is not redistributed. Hand labels are mine.

## Terms of service and licensing posture

Postings are public advertisements, collected through each platform's public board endpoint at a low rate. The project reports aggregate statistics and short quotes for evidence; it does not republish the postings. If a company or platform asks for removal, delete the cached rows and re-run.

## Known sampling biases

- **Platform bias:** only companies on Greenhouse or Lever. Start-ups and tech firms are over-represented; hospitals, banks and government mostly use other systems.
- **Role family B is small** (36 postings) and the least representative of hospital analyst jobs.
- **One snapshot**, not a time series; demand shifts with hiring seasons.
- **Title-based role families:** a posting is assigned by its title, so jobs with unusual titles are missed.
- **Dictionary coverage 61%**: skills outside the 295-skill dictionary are not counted.

## Annotations

60 postings labelled by one annotator under written guidelines; the test labels were cleaned of placeholder entries before any test scoring. See `docs/DECISIONS.md` for every decision and incident.
