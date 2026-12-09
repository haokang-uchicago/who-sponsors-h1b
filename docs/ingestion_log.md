# Ingestion log (Stage 1)

**Author / owner:** Xinyao Huang (`xh8866-art`). Set up GCP and the bucket, downloaded and uploaded the raw data, and ran the conversions and checks below. The ingestion code was written with Claude's assistance, so those commits are authored as "Claude"; PR #31 was opened and merged by Xinyao.

Running record of what the ingestion stage has actually loaded, so progress can be checked without access to GCP.
Counts are from the scripts' own output. Update this file as steps complete.

## 2026-12-06 (Day 2)

**GCP**
- Project and bucket `gs://who-sponsors-raw` created; service account with Storage Object Admin; write test to `raw/` passed.
- Teammates granted Storage Object Admin on the bucket. No credentials in git (`secrets/` is gitignored).

**Raw files in GCS** (uploaded by hand: dol.gov and uscis.gov block scripted downloads, see `ingestion/batch/upload_local.py`)

| Path | Source | Size |
|---|---|---|
| `raw/dol_lca/fy=2025/q=1..4/`, `fy=2026/q=1..4/` | DOL LCA FY2025 Q1 - FY2026 Q4 (8 files; FY2026 Q3 uploaded by hand, the other 7 copied from the warehouse owner's bucket) | 58-137 MB each |
| `raw/uscis_hub/fy=2021/Employer_Information.csv` | USCIS H-1B Employer Data Hub | 4 MB |
| `raw/uscis_hub/fy=2022/Employer_Information.csv` | USCIS H-1B Employer Data Hub | 4 MB |
| `raw/uscis_hub/fy=2023/Employer_Information.csv` | USCIS H-1B Employer Data Hub | 2 MB |
| `raw/oflc_wage/year=2026/ALC_Export.csv` | OFLC wage year 2025-26 | 29 MB |

**Bronze parquet (all string columns)**

| Path | Rows | Cols |
|---|---|---|
| `bronze/uscis_hub/fy=2021/` | 60,806 | 11 |
| `bronze/uscis_hub/fy=2022/` | 59,983 | 11 |
| `bronze/uscis_hub/fy=2023/` | 33,332 | 11 |
| `bronze/oflc_wage/fy=2026/` | 449,440 | 9 |
| `bronze/dol_lca/fy=2025/q=1/` | 107,414 | 97 |
| `bronze/dol_lca/fy=2025/q=2/` | 132,133 | 98 |
| `bronze/dol_lca/fy=2025/q=3/` | 238,425 | 98 |
| `bronze/dol_lca/fy=2025/q=4/` | 118,580 | 98 |
| `bronze/dol_lca/fy=2026/q=1/` | 82,477 | 98 |
| `bronze/dol_lca/fy=2026/q=2/` | 121,912 | 98 |
| `bronze/dol_lca/fy=2026/q=3/` | 230,263 | 98 |
| `bronze/dol_lca/fy=2026/q=4/` | 119,207 | 98 |

LCA row counts match DOL Selected Statistics per the warehouse owner's expected counts. FY2025 Q1 has 97 columns (one fewer than the other quarters): batch and warehouse loads must align columns by name, not position.

**Job board polling:** the poller and event logic were tested live on 6 Greenhouse boards (2 polls each). First poll produced OPENED for every posting; the second produced no spurious events. Poller now runs every 15 min on a GCE e2-micro VM (cron).

**Streaming job (Databricks serverless)**
- `databricks/streaming_job_events.py` run end to end over the full backlog: 12,629 OPENED, 2 CLOSED, 3 CHANGED events across 55 boards; `silver/job_posting_state` holds 12,627 open jobs (= OPENED - CLOSED).
- Scheduled as the Databricks Job `job_posting_events`, every 15 minutes, serverless, max 1 concurrent run. First scheduled-style run succeeded in 49 s.
- Output: `gs://who-sponsors-raw/silver/job_posting_event/event_date=*/part-*.parquet` (columns per `docs/data_contracts.md` section 2).

**Coverage check and polling list**
- Ran on LCA FY2026 Q3, top 300 sponsors: 9 of the top 100 (31 of the top 300) have a findable Greenhouse/Lever board; the 9 cover about 3.6% of the top 100's LCA filings (2,310 of 63,789).
- `ref/target_employers.csv` (also uploaded to `gs://who-sponsors-raw/ref/`): 55 employers = coverage-check hits plus hand-picked boards. 7 wrong-company slug matches were removed (`ref/excluded_boards.csv`).

## Not done yet
- LCA FY2024 (stretch): not available yet.
- Snowflake and Cloud SQL writes (other stages).
- USCIS FY2024+ is not published on the Data Hub page; see `docs/DECISIONS.md`.


## 2026-12-09: Cloud SQL job_posting
- `ingestion/cloudsql/upsert_job_postings.py` run against the team instance (`who-sponsors-h1b-516901:us-central1:who-sponsors-mysql`) through the Auth Proxy: 12,601 open postings across 55 boards upserted, 0 closed rows to delete, `job_posting` now has 12,601 rows = `silver/job_posting_state/`.
- First attempt failed with MySQL error 1044 (`CREATE TEMPORARY TABLE` not allowed for the least-privilege `ingest` user); fixed by diffing keys in Python (PR #58).
- Not scheduled yet: run it again before each demo so the app shows current postings.
