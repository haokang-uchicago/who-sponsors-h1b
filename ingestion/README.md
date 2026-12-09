# Ingestion & streaming runbook (Stage 1)

Run everything from the repo root with `.env` filled in (`GCP_PROJECT_ID`, `GCS_BUCKET`, `GOOGLE_APPLICATION_CREDENTIALS`).
No GCP yet? Set `STORAGE_ROOT=./data` and every script writes to that local folder with the same layout.

## 1. Land raw + bronze data (one-off)
```bash
python -m ingestion.batch.download --list                       # see what will be fetched
python -m ingestion.batch.download --source dol_lca             # FY2025 Q1 - FY2026 Q4 (large, start early)
python -m ingestion.batch.download --source uscis_hub
python -m ingestion.batch.download --source oflc_wage
python -m ingestion.batch.to_bronze --all                       # xlsx/csv -> parquet, all string columns
```
dol.gov and uscis.gov return 403 to scripts: download those files in a browser and use `python -m ingestion.batch.upload_local <file>` instead
(that is how the data was actually landed). USCIS only publishes FY2021-FY2023; see `docs/DECISIONS.md`. Keep disk use low: never
download the full datasets to a laptop, `to_bronze` reads straight from the bucket.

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
**Deployed as:** VM cron on a Compute Engine e2-micro (`poller`), every 15 minutes, 55 boards, about 150 MB per round into `raw/jobs/source=<src>/dt=<date>/hour=<hh>/`.
Other options if the VM is gone: Cloud Scheduler -> Cloud Run job, or a Databricks Job (python script task). Cron line:
```
*/15 * * * * cd /path/to/who-sponsors-h1b && .venv/bin/python -m ingestion.poller.poll_jobs >> poll.log 2>&1
```

## 4. Streaming events
`databricks/streaming_job_events.py` is a Databricks notebook (import via Git folder). **Deployed as** the Databricks Job
`job_posting_events`: serverless compute, every 15 minutes, max 1 concurrent run, about 1 minute per run.
To rebuild it: Jobs & Pipelines -> Create job -> Notebook task (Workspace source, path to this file) -> Add trigger -> Scheduled, every 15 min.
Serverless notes: no `.cache()`/`.rdd`, the binaryFile stream needs an explicit schema, `maxFilesPerTrigger=55` (one poll round per batch)
keeps the first run over a big backlog from running out of memory. The checkpoint is `gs://<bucket>/_checkpoints/job_posting_event/`;
delete it (and `silver/job_posting_*`) to replay everything from scratch.
It reads new files in `raw/jobs/` with Structured Streaming (`availableNow=True`), diffs each poll against the previous
state of that board (`ingestion/events.py`), and writes:
- `silver/job_posting_event/` : OPENED / CLOSED / CHANGED events (contract section 2)
- `silver/job_posting_state/` : latest known open postings per board

The first poll of a board marks every posting OPENED (baseline). First full run: 12,629 OPENED, 2 CLOSED, 3 CHANGED over 55 boards.
Snowflake reads `silver/job_posting_event/event_date=*/part-*.parquet`. Still open for other stages: upsert Cloud SQL `job_posting`
from `silver/job_posting_state/`.

## 5. Mirror open postings into Cloud SQL
`ingestion/cloudsql/upsert_job_postings.py` makes Cloud SQL `job_posting` equal to `silver/job_posting_state/` (upsert, then delete
postings that are no longer open, in one transaction; it refuses to run on an empty state and fails if the final row counts differ).
```bash
python -m ingestion.cloudsql.upsert_job_postings --dry-run        # works without Cloud SQL
python -m ingestion.cloudsql.upsert_job_postings --create-table   # only if the DDL (issue #6) has not created job_posting yet
python -m ingestion.cloudsql.upsert_job_postings                  # normal run; schedule it every 15 min after the streaming job
```
Needs `CLOUDSQL_*` in `.env` and a network path to the instance. If the DDL from #6 differs from the columns in this script
(`employer_id, source, slug, job_id, title, location_raw, salary_min, salary_max, mentions_no_sponsorship, updated_at`), change `COLUMNS`/`CREATE_SQL`.
First real run on 2026-12-09 against the team instance (via the Cloud SQL Auth Proxy from Cloud Shell, user `ingest`): upserted 12,601, `job_posting` = 12,601 = state. The `ingest` user has only SELECT/INSERT/UPDATE/DELETE, so the script uses no temp tables.

## 6. Shutting down
After the demo: delete the `poller` VM, pause the Databricks Job, and (optionally) empty `raw/jobs/` to stop storage growth.

## Tests
```bash
pip install pytest && python -m pytest ingestion/tests
```
