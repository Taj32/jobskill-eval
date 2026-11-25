"""DuckDB schema (spec s5). Later-session tables are created now so S2+ need no migration.

Deviations from the spec:
- postings_raw carries snapshot_date and is keyed on (posting_id, snapshot_date), so repeat
  fetches on different days are kept as snapshots.
- postings (S2) holds one row per (posting, track, snapshot) for EVERY candidate, including the
  ones a filter dropped (stage_dropped / drop_reason), so the funnel is reproducible from SQL.
  Use the postings_kept view for analysis. text_clean is stored only for kept rows.
"""

SCHEMA_STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS companies (
        company_id VARCHAR PRIMARY KEY, name VARCHAR, ats VARCHAR, token VARCHAR, region VARCHAR,
        employer_type VARCHAR, is_target BOOLEAN, tracks VARCHAR, notes VARCHAR)""",
    """CREATE TABLE IF NOT EXISTS postings_raw (
        posting_id VARCHAR, snapshot_date DATE, company_id VARCHAR, source VARCHAR,
        fetched_at TIMESTAMP, raw_json VARCHAR, title VARCHAR, location VARCHAR, url VARCHAR,
        posted_at VARCHAR, updated_at VARCHAR, description_html VARCHAR, description_plain VARCHAR,
        PRIMARY KEY (posting_id, snapshot_date))""",
    """CREATE TABLE IF NOT EXISTS fetch_log (
        company_id VARCHAR, ats VARCHAR, token VARCHAR, snapshot_date DATE, fetched_at TIMESTAMP,
        status VARCHAR, n_postings INTEGER, message VARCHAR)""",
    """CREATE TABLE IF NOT EXISTS postings (
        posting_id VARCHAR, track VARCHAR, snapshot_date DATE, company_id VARCHAR, source VARCHAR,
        title VARCHAR, title_norm VARCHAR, location VARCHAR, geo_bucket VARCHAR, url VARCHAR,
        posted_at TIMESTAMP, updated_at TIMESTAMP, text_clean VARCHAR, min_yoe INTEGER,
        yoe_max_mention INTEGER, early_career_signal BOOLEAN, stratum VARCHAR,
        healthcare_flag BOOLEAN, n_locations INTEGER, locations_all VARCHAR,
        stage_dropped VARCHAR, drop_reason VARCHAR, pii_stripped VARCHAR,
        PRIMARY KEY (posting_id, track, snapshot_date))""",
    "CREATE OR REPLACE VIEW postings_kept AS SELECT * FROM postings WHERE stage_dropped IS NULL",
    """CREATE TABLE IF NOT EXISTS canonical_skills (
        skill_id INTEGER PRIMARY KEY, canonical VARCHAR UNIQUE, category VARCHAR,
        parent_skill_id INTEGER, esco_uri VARCHAR, onet_tech_skill VARCHAR)""",
    "CREATE TABLE IF NOT EXISTS aliases (alias VARCHAR PRIMARY KEY, skill_id INTEGER)",
    """CREATE TABLE IF NOT EXISTS skill_mentions (
        posting_id VARCHAR, extractor VARCHAR, run_id VARCHAR, surface VARCHAR, skill_id INTEGER,
        requirement VARCHAR, evidence_quote VARCHAR, evidence_ok BOOLEAN)""",
    """CREATE TABLE IF NOT EXISTS extractions (
        posting_id VARCHAR, extractor VARCHAR, model VARCHAR, prompt_version VARCHAR, run_id VARCHAR,
        status VARCHAR, title_normalized VARCHAR, seniority VARCHAR, min_yoe INTEGER, max_yoe INTEGER,
        degree_req VARCHAR, sponsorship_note VARCHAR, prompt_tokens INTEGER, completion_tokens INTEGER,
        cached_tokens INTEGER, latency_s DOUBLE, strict_used BOOLEAN, truncated BOOLEAN, problems VARCHAR,
        raw_response VARCHAR, created_at TIMESTAMP,
        PRIMARY KEY (posting_id, extractor, model, prompt_version))""",
    """CREATE TABLE IF NOT EXISTS gold_labels (
        posting_id VARCHAR, skill_id INTEGER, requirement VARCHAR, annotator_pass INTEGER,
        labeled_at TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS gold_sample (
        posting_id VARCHAR PRIMARY KEY, track VARCHAR, split VARCHAR, relabel BOOLEAN,
        employer_type VARCHAR, company_id VARCHAR, title VARCHAR, url VARCHAR, n_chars INTEGER)""",
    """CREATE TABLE IF NOT EXISTS eval_runs (
        run_id VARCHAR PRIMARY KEY, extractor VARCHAR, model VARCHAR, prompt_version VARCHAR,
        split VARCHAR, config_json VARCHAR, metrics_json VARCHAR, cost_usd DOUBLE,
        latency_s DOUBLE, created_at TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS truth (
        skill_id VARCHAR PRIMARY KEY, have DOUBLE, evidence VARCHAR, verified BOOLEAN)""",
]

# Columns added to tables that S1 already created (applied only if missing; see db._add_missing_columns)
ADDED_COLUMNS = {
    "gold_labels": {"canonical": "VARCHAR", "surface": "VARCHAR", "split": "VARCHAR", "is_new": "BOOLEAN"},
    "skill_mentions": {"canonical": "VARCHAR", "category": "VARCHAR", "canonical_guess": "VARCHAR",
                       "reject_reason": "VARCHAR"},
}
