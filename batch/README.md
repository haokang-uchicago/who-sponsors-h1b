# Batch stage runbook (Stage 2)

Run from the repo root. Contracts: [docs/data_contracts.md](../docs/data_contracts.md) sections 3 (crosswalk) and 4 (Cloud SQL).

## 1. Employer crosswalk: `batch/crosswalk.py`

`ref/crosswalk_manual.csv` is the source of truth, checked by hand with one row per raw spelling. `build` turns it into `ref/employer_crosswalk.csv`, which Snowflake and the cleaning job read.

```bash
python -m batch.crosswalk suggest data/crosswalk_candidates.csv --top 100   # review sheet -> data/crosswalk_review.csv
python -m batch.crosswalk build                                             # manual -> ref/employer_crosswalk.csv
```

- `suggest` input: a CSV with columns `source` (`dol`/`uscis`), `raw_name`, `fein` (USCIS: tax ID last 4), and `n` (count per spelling). Spellings are grouped when they normalize to the same name, or when they share a FEIN (or USCIS tax ID last 4) and the same leading word(s). Placeholder FEINs such as `123456789` are ignored. Every group still needs a human check.
- **Brand level** (team decision): all entities of one brand share an `employer_id`. For example, `amazon` covers Amazon.com Services, AWS, Amazon Development Center and others.
- Keep candidate exports and review sheets in `data/` (gitignored), never in `ref/`.

## 2. Cleaning: bronze -> silver, `databricks/batch_clean.py`

A Databricks notebook (import via the Git folder; serverless is fine). The rules are in `batch/clean.py` and mirror `snowflake/sql/03_mart_build.sql`, so Cloud SQL and the warehouse reconcile. It writes one parquet folder per Cloud SQL table to `gs://<bucket>/silver/<table>/`: `occupation`, `employer`, `employer_alias`, `job_board`, `lca_filing` (partitioned by `fiscal_year`), `uscis_outcome`, `prevailing_wage`. Re-running overwrites them.

It reads `ref/employer_crosswalk.csv` and `ref/target_employers.csv` from the repo, so pull the latest `main` into the Git folder before running.

The last cells check the output and fail the run if:
- the row count differs from the distinct bronze case numbers,
- a primary key is duplicated,
- an `employer_id` or `soc_code` is missing from its parent table.

They also print the 3-employer trace counts.

To run on a copy of the bucket (Databricks Free Edition cannot read GCS), copy `bronze/` into a Unity Catalog Volume and set the `base` widget to it, e.g. `/Volumes/workspace/default/who_sponsors`. Silver is then written next to it, and has to be copied to `gs://<bucket>/silver/` for the loader.

**Run on the full FY2025–26 data** (2026-12-08 on Databricks Free Edition serverless from a Volume copy of bronze, and locally with the same notebook; all 7 tables identical row for row; the copy in `gs://who-sponsors-raw/silver/` is the Databricks output): 1,137,178 LCA cases (same as Snowflake), 146,041 employers, 182,061 aliases, 128,850 USCIS rows, 449,440 prevailing wages, 915 SOC codes. Trace: Stripe 619, Databricks 1,051, Cognizant 18,203.

Rules worth knowing:
- One row per `CASE_NUMBER`; the latest quarterly file wins.
- Wages are annualized: Year ×1, Month ×12, Bi-Weekly ×26, Week ×52, Hour ×2080. OFLC wages are hourly, so ×2080. An unknown unit gives null.
- `pw_wage_level` is null when the LCA has no OES level (9% of filings, survey-based wages).
- DOL renamed `H-1B_DEPENDENT` to `H_1B_DEPENDENT` after FY2025 Q1; both are read.
- Employer resolution: crosswalk > target list > the normalized name itself. A USCIS name equal to a DOL name inherits the DOL employer.
- Bad values become null instead of failing the job. Databricks serverless runs in ANSI mode, so every cast is guarded.

## 3. Load into Cloud SQL: `batch/load_cloudsql.py`

Reads `silver/` and writes the 7 tables in foreign-key order. Apply `sql/cloudsql/01_schema.sql` once first. The connection comes from `CLOUDSQL_*` in `.env`; see `sql/cloudsql/README.md` for how to reach the instance.

```bash
python -m batch.load_cloudsql --dry-run                  # read gs://<GCS_BUCKET>/silver/ and print row counts
python -m batch.load_cloudsql                            # load everything (about 100 MB, downloaded to a temp folder)
python -m batch.load_cloudsql --silver path/to/silver    # from a local copy
```

- `occupation`, `employer` and `job_board` are upserted, never emptied, because `job_posting` (refreshed every 15 minutes by `ingestion/cloudsql/upsert_job_postings.py`) points at them. Rows that left silver are deleted at the end, except the ones a live posting still uses.
- `employer_alias`, `lca_filing`, `uscis_outcome` and `prevailing_wage` are emptied and refilled, one transaction per table. Readers see the old rows until the commit, and a failed load rolls back.
- Before writing, it checks that every silver column exists in the table and fits its length. After writing, it fails if a row count differs from silver, and prints the 3-employer trace counts.

## Tests

```bash
python -m pytest batch/tests/test_crosswalk.py                                      # no Spark needed
JAVA_HOME=$(/usr/libexec/java_home -v 17) python -m pytest batch/tests/test_clean.py # needs pyspark 3.5 + Java 17
python -m pytest batch/tests/test_load_cloudsql.py                                 # MySQL part: see the file header
```
`pyspark` is not in `requirements.txt` (Databricks provides it). For local tests: `pip install pyspark==3.5.3 setuptools`.
