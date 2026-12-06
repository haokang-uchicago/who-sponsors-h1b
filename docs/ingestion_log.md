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
| `raw/dol_lca/fy=2026/q=3/LCA_Disclosure_Data_FY2026_Q3.xlsx` | DOL LCA FY2026 Q3 | 122 MB |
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

**Job board polling:** the poller and event logic were tested live on 6 Greenhouse boards (2 polls each). First poll produced OPENED for every posting; the second produced no spurious events. Not yet scheduled.

## Not done yet
- LCA: only FY2026 Q3 is landed; FY2024 Q1 - FY2026 Q2 still to download; LCA bronze conversion pending.
- Coverage check on the LCA file, and the real `ref/target_employers.csv` (the committed one is provisional).
- Poller scheduling (every 15 min), Databricks streaming job run, Snowflake and Cloud SQL writes.
- USCIS FY2024+ is not published on the Data Hub page; see `docs/DECISIONS.md`.
