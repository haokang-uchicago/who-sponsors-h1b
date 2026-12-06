# Stage 1: Ingestion and streaming (Xinyao Huang)

Draft text for the slides (3 slides) and the report section. Numbers come from `docs/ingestion_log.md`.

## Slide 1: What I built
- **Goal:** get every upstream source into one bucket, in a layout the other three stages can read without asking me.
- **Batch landing:** DOL LCA FY2025 Q1 - FY2026 Q4 (8 quarters, 1,150,411 rows), USCIS Employer Data Hub FY2021-23 (~154K rows), OFLC wage year 2025-26 (449K rows).
  Raw files kept as published (`raw/`), then converted to all-string parquet (`bronze/`) so no value is lost before cleaning.
- **Live job postings:** a poller hits the Greenhouse/Lever public APIs for 55 employers every 15 minutes and stores each response as JSON (`raw/jobs/`).
- **Streaming:** a Spark Structured Streaming job turns those snapshots into OPENED / CLOSED / CHANGED events (`silver/job_posting_event/`).
- **Interface to the team:** fixed GCS layout and column contract in `docs/data_contracts.md`.

## Slide 2: What was hard and how I solved it
| Problem | Fix |
|---|---|
| dol.gov and uscis.gov return 403 to scripts | Download in a browser, upload with `upload_local.py`; the downloader keeps size and free-disk guards for sources that allow scripts |
| Only 9 of the top 100 sponsors have a Greenhouse/Lever board | Coverage check measured it (3.6% of top-100 filings), then added hand-picked boards and removed 7 wrong-company slug matches; reported as a known limitation |
| USCIS FY2024+ is not published | Scoped USCIS to FY2021-23 and logged the decision in `DECISIONS.md` |
| FY2025 Q1 LCA has 97 columns, others 98 | Documented: loads must align columns by name, not position |
| Diffing a poll against the last one without false CHANGED events | Pure-Python `diff_poll` with unit tests; fixed NaN-vs-None inside pandas so unchanged jobs are not flagged |
| Databricks serverless limits (no cache/rdd, lazy paths, memory) | Rewrote the batch handler: explicit schema, one poll round per batch, temp-write then re-read, probe-then-fallback for first-run state |
| Laptop disk | Nothing large touched the laptop: conversion reads from and writes to the bucket |

## Slide 3: Results and volume
- **Bucket:** raw LCA files are 58-137 MB each; the poller adds ~150 MB per round (55 boards).
- **Events:** 12,629 OPENED, 2 CLOSED, 3 CHANGED events across 55 boards; 12,627 postings currently open in `silver/job_posting_state/`.
- **Operations:** poller (VM cron) and streaming job (Databricks Job, serverless) both run every 15 minutes, about 1 minute per streaming run.
- **Verified:** 9 unit tests pass; LCA row counts match DOL Selected Statistics; scheduled runs confirmed to succeed unattended.
- **Handoff:** Snowflake loads LCA from bronze and events from silver; Cloud SQL `job_posting` is upserted from the state table.

## Report section (paragraph form)
The ingestion stage lands all source data in a single Google Cloud Storage bucket using a raw / bronze / silver layout. Static sources
(DOL LCA disclosures for FY2025-FY2026, USCIS Employer Data Hub for FY2021-FY2023, and the OFLC wage file) are stored exactly as published
and then converted to parquet with every column kept as a string, deferring type decisions to the batch-cleaning stage. Two publishers
block scripted downloads, so those files were fetched manually and uploaded with a script that validates names and paths.

Live postings are collected by a poller that queries the public Greenhouse and Lever APIs for 55 employers every 15 minutes. The employer
list came from a coverage check of the top 300 H-1B sponsors; only a minority have a public board, which limits live-job coverage and
is stated as a limitation. A Spark Structured Streaming job, scheduled every 15 minutes on Databricks serverless compute, compares each
new snapshot with the previous state of the same board and appends OPENED, CLOSED and CHANGED events, while keeping a state table of
currently open postings. The first full run produced 12,629 events over 55 boards. Because snapshots are immutable and event ids are
deterministic, the job can be replayed from the checkpoint without creating duplicates.

Limitations: coverage of large sponsors is low, USCIS data ends in FY2023, and the Databricks trial environment expires, so the job must be
rebuilt in another workspace after that (steps in `ingestion/README.md`).
