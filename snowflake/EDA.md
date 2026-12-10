# Warehouse performance, history handling and data profile (Stage 3)

All numbers below were measured on 2026-12-09 against `WHO_SPONSORS.MART`. They cover 1,137,178 LCA cases, 128,853 USCIS rows and 18,714 posting events.

## 1. Query performance

**Compute.** One warehouse, `WHO_SPONSORS_WH`: X-Small, `AUTO_SUSPEND = 60`, `AUTO_RESUME = TRUE`, created suspended (`sql/00_setup.sql`). The build and the app share it. It wakes on the first query and suspends after 60 idle seconds, so an idle day costs nothing.

**Full pipeline run** (`python snowflake/warehouse.py all --bronze`, from a laptop):

| Step | What it does | Time |
|---|---|---|
| `staging-ddl` | create STAGING tables if missing | 5 s |
| `load --bronze` | read 12 bronze parquet files + 3 reference CSVs from GCS, `write_pandas` into STAGING; posting events: only part files not yet in `LOAD_AUDIT` (0 new of 549 here) | 214 s |
| `build` | STAGING → MART star schema + 3 serving views | 42 s (37 s on a second run) |
| `dq` | 109 checks | 14 s |
| **Total** | | **275 s** (293 s as one `all` command) |

Most of the time goes to the load step, which is bound by GCS download and upload. The SQL itself, build plus DQ, takes under a minute on X-Small.

**Serving queries.** These are the queries the app and the MCP server send. The result cache was off (`USE_CACHED_RESULT = FALSE`) and the warehouse was warm. "First" is the first run; "warm" is the median of the next three runs.

| Query | First | Warm | Rows |
|---|---|---|---|
| `V_EMPLOYER_SPONSOR_PROFILE` for one employer | 0.58 s | 0.56 s | 1 |
| `V_EMPLOYER_SPONSOR_PROFILE`, all employers | 1.65 s | 1.64 s | 139,249 |
| `V_OPEN_ROLES_WITH_HISTORY`, all | 1.03 s | 1.09 s | 12,601 |
| `V_OPEN_ROLES_WITH_HISTORY` for one employer | 1.02 s | 1.00 s | 742 |
| `V_DQ_RECONCILIATION` | 0.20 s | 0.20 s | 90 |
| App open-roles query (`app/queries.py` `OPEN_ROLES`, US + unclear) | 2.30 s | 2.42 s | 8,214 |
| LCA by quarter for one employer (`FACT_LCA` ⋈ `DIM_EMPLOYER`) | 0.11 s | 0.08 s | 8 |

Every query finishes in under 2.5 seconds on the smallest warehouse. The app also caches results, so a user waits for each query only once.

**Heaviest query: the app's open-roles query.** Query ID `01c8f79d-010a-6d46-0013-d42e0004e23a`. Snowsight shows its profile under Monitoring → Query History → Query Profile (kept for 14 days); the numbers below are from `GET_QUERY_OPERATOR_STATS`.
- It has 219 operators, and the time goes to aggregation, not scanning. Three aggregates over the 1,085,171 certified H-1B rows take about 47% of the time:
  - the employer profile's medians and wage-level shares;
  - the per-employer and per-SOC counts.
- The largest join (LCA rows to `DIM_GEO` for the same-state count) takes 12%.
- Every table scan reads all of its micro-partitions: `FACT_LCA` 8 of 8, and every dimension 1 of 1.
- If this query ever got slow, the fix would be to materialize the per-employer aggregates at build time, not to cluster the fact table.

**Clustering on `FACT_LCA`: not needed.**
- The table is 1.1 M rows and 58 MB compressed, stored in **8 micro-partitions**. `SYSTEM$CLUSTERING_INFORMATION` reports `total_partition_count: 8`.
- Clustering speeds up a query by letting it skip micro-partitions. Here a full scan reads only 8, and the profile shows that scanning `FACT_LCA` takes about 1.5% of the heaviest query.
- A clustering key would also add automatic re-clustering cost after every rebuild.
- Snowflake's guidance is to consider clustering for multi-terabyte tables where queries filter on the key. We would revisit this if LCA history grew to many years, or if the app filtered on one column, such as fiscal year, often enough to benefit.

**Incremental and repeatable.**
- Posting events load incrementally: `--bronze` loads only streaming part files not yet in `LOAD_AUDIT`. Each batch file is replaced by `DELETE WHERE _SOURCE_FILE = …` and then inserted again, so loading a file twice never duplicates rows.
- The build uses `INSERT OVERWRITE` and `CREATE OR REPLACE VIEW`, so it can be re-run at any time.
- We checked this with `HASH_AGG(*)` over every MART table and serving view: two consecutive builds gave identical hashes for every table and view, and a full `all --bronze` gave identical hashes for every fact table.
- While checking, we found that `MODE()` picks a random winner on a tie. About 1,700 small employers could change display name, NAICS or HQ state between rebuilds, and about 600 cities could change county or ZIP code. Every tie now goes to the smallest value, so rebuilds are byte-for-byte repeatable. Counts and facts never depended on this.

## 2. History: why no SCD Type 2 table

Two things in this project change over time: job postings and employer names.

- **Job postings** keep their full history in `FACT_JOB_POSTING_EVENT`, one row per OPENED, CLOSED or CHANGED event. Each row stores the title, location, salary and `polled_at` as they were at that moment. That gives the same information as an SCD Type 2 posting dimension: the posting's state at any time t is its latest event before t. `V_OPEN_ROLES_WITH_HISTORY` takes the latest event per posting to get the current state. Storing events also means a reopened posting needs no special handling (3 job ids at Stripe and Databricks closed and reopened).
- **`DIM_EMPLOYER` is Type 1.** The build overwrites it. Name changes and spelling variants are handled by `BRIDGE_EMPLOYER_ALIAS`, which maps every raw spelling (182,147) to one `employer_id`. Facts always point at the current employer, and the old names stay in the bridge and in `FACT_LCA.employer_name_raw`. An SCD2 employer table would split one company's filings across several versions. Our questions are all about the company today ("does this employer sponsor?"), so Type 1 is the right choice.
- The other dimensions (SOC, geography, date, wage level) are reference data that does not change within our two fiscal years.

## 3. Data profile

**LCA cases per fiscal year and quarter** (`FACT_LCA`, one row per case, counted in the quarterly file the case was kept from):

| Fiscal year | Quarter | Cases | H-1B | Certified H-1B | Also in an earlier file |
|---|---|---|---|---|---|
| 2025 | Q1 | 103,984 | 100,825 | 98,944 | 0 |
| 2025 | Q2 | 129,227 | 125,906 | 123,272 | 682 |
| 2025 | Q3 | 234,079 | 230,499 | 224,993 | 454 |
| 2025 | Q4 | 116,029 | 112,392 | 109,697 | 595 |
| **2025** | | **583,319** | **569,622** | **556,906** | **1,731** |
| 2026 | Q1 | 82,477 | 79,253 | 77,621 | 2,851 |
| 2026 | Q2 | 121,912 | 118,365 | 116,065 | 3,379 |
| 2026 | Q3 | 230,263 | 226,600 | 221,301 | 2,448 |
| 2026 | Q4 | 119,207 | 115,452 | 113,278 | 2,824 |
| **2026** | | **553,859** | **539,670** | **528,265** | **11,502** |
| **Total** | | **1,137,178** | **1,109,292** | **1,085,171** | **13,233** |

Q3 is the peak in both years: April–June, right after the H-1B lottery. FY2025 quarters are smaller than the raw files (FY2025 Q1 file: 107,414 rows), because a case that appears again in a later file is kept only there. That is the "also in an earlier file" column.

**Missing values in key columns.**

| Table | Column | Missing | Note |
|---|---|---|---|
| `FACT_LCA` | employer, geography, dates, FEIN, job title, workers, offered and prevailing wage | 0 | every case resolves to a dimension row |
| `FACT_LCA` | occupation (SOC) | 2 cases | no SOC code in the file |
| `FACT_LCA` | wage level | 9.2% of certified H-1B are `UNKNOWN` | survey-based prevailing wage; kept as level `UNKNOWN`, not null |
| `FACT_LCA` | `offered_wage_annual_to` | 68.6% | expected: only filled when the offer is a range |
| `FACT_LCA` | `original_cert_date_key` | 94.1% | expected: only filled for `Certified - Withdrawn` cases |
| `FACT_USCIS_OUTCOME` | employer | 0 | |
| `FACT_USCIS_OUTCOME` | state | 1.9% `UNKNOWN` | USCIS gives no state |
| `FACT_JOB_POSTING_EVENT` | employer | 0 | |
| `FACT_JOB_POSTING_EVENT` | occupation | 29.5% | title keyword rules match 71% of titles |
| `FACT_JOB_POSTING_EVENT` | geography | 77.4% | only "City, ST" locations are parsed here. The app classifies the rest (`app/queries.py`): 4,387 of the 12,601 open postings are outside the US |

Row counts at each step and the reconciliation with DOL are in [docs/dq_summary.md](../docs/dq_summary.md).
