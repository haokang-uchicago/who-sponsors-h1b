# Ingestion & streaming runbook (Stage 1)

Run everything from the repo root with `.env` filled in (`GCP_PROJECT_ID`, `GCS_BUCKET`, `GOOGLE_APPLICATION_CREDENTIALS`).
No GCP yet? Set `STORAGE_ROOT=./data` and every script writes to that local folder with the same layout.

## 1. Land raw + bronze data (one-off)
```bash
python -m ingestion.batch.download --list                       # see what will be fetched
python -m ingestion.batch.download --source dol_lca             # FY2024 - FY2026 Q3 (large, start early)
python -m ingestion.batch.download --source uscis_hub
python -m ingestion.batch.download --source oflc_wage
python -m ingestion.batch.to_bronze --all                       # xlsx/csv -> parquet, all string columns
```
dol.gov and uscis.gov return 403 to scripts: download those files in a browser and use `python -m ingestion.batch.upload_local <file>` instead.

URLs in `ingestion/batch/sources.py` follow the publishers' usual patterns but do move. If one 404s, copy the real link
from the publisher page and pass `--url`. The OFLC URL in particular needs checking.

## 2. Pick the employers to poll
```bash
pip install pandas openpyxl requests
python ingestion/coverage_check/check_coverage.py <LCA file>.xlsx --top 300 [--overrides overrides.csv]
python -m ingestion.coverage_check.make_target_employers coverage_results.csv --max 100 --extra ref/extra_employers.csv --exclude ref/excluded_boards.csv
```
Writes `ref/target_employers.csv` (`employer_id, platform, slug`). Upload it to `gs://<bucket>/ref/`.

The committed `ref/target_employers.csv` is the coverage-check hits plus hand-picked boards (`ref/extra_employers.csv`), with wrong-company
boards removed (`ref/excluded_boards.csv`). Only 9 of the top 100 sponsors have a Greenhouse/Lever board, so live-job coverage is a
known limitation, not a bug.

## 3. Poll job boards every 15 minutes
```bash
python -m ingestion.poller.poll_jobs --targets ref/target_employers.csv
```
Pick ONE scheduler: Cloud Scheduler -> Cloud Run job, a Databricks Job (python script task), or VM cron:
```
*/15 * * * * cd /path/to/who-sponsors-h1b && .venv/bin/python -m ingestion.poller.poll_jobs >> poll.log 2>&1
```

## 4. Streaming events
`databricks/streaming_job_events.py` is a Databricks notebook (import via Repos). Schedule it as a Job every 15 minutes.
It reads new files in `raw/jobs/` with Structured Streaming (`availableNow=True`), diffs each poll against the previous
state of that board (`ingestion/events.py`), and writes:
- `silver/job_posting_event/` : OPENED / CLOSED / CHANGED events (contract section 2)
- `silver/job_posting_state/` : latest known open postings per board

The first poll of a board marks every posting OPENED (baseline). TODO (Day 4): copy events to Snowflake and upsert
Cloud SQL `job_posting` from `silver/job_posting_state/`.

## Tests
```bash
pip install pytest && python -m pytest ingestion/tests
```
