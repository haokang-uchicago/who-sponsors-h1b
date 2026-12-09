# Data quality summary (Stage 3: warehouse)

**Owner:** Junyisun Cai. **Run:** 2026-12-08, `python snowflake/warehouse.py dq`. Result: **109 checks: 105 pass, 4 warn, 0 fail.** The count stays the same as more events arrive: all streaming part files are one landing check.
Live results: `SELECT * FROM WHO_SPONSORS.MART.V_DQ_CHECKS_LATEST` and `MART.V_DQ_RECONCILIATION`. Check definitions: [snowflake/README.md](../snowflake/README.md).

**Data in this run:** all from GCS bronze: DOL LCA FY2025 Q1 – FY2026 Q4 (8 quarterly files, 1,150,411 rows), USCIS Employer Data Hub FY2021–2023, OFLC wages 2025-26. Job postings: the live Structured Streaming output in `silver/job_posting_event/` (18,714 events from the 55 target boards in 549 part files, polled 2026-12-06 to 2026-12-08: 12,908 OPENED, 5,499 CHANGED, 307 CLOSED; loaded incrementally, new part files only).

## 1. Reconciliation with DOL's published Selected Statistics

Source: OFLC *LCA Selected Statistics* FY2025 Q4 and FY2026 Q4 PDFs ([ref/dol_selected_statistics.csv](../ref/dol_selected_statistics.csv)). "Ours" = rows in the quarterly disclosure files we loaded.

| Fiscal year | Quarter | Determinations (DOL / ours) | Certified (DOL / ours) | Denied | Withdrawn | Status |
|---|---|---|---|---|---|---|
| FY2025 | Q1 | 105,681 / 107,414 | 98,041 / 99,774 | 441 / 441 | 7,199 / 7,199 | +1,733 (1.6%), see issue 2 |
| FY2025 | Q2 | 132,133 / 132,133 | 124,440 / 124,440 | 797 / 797 | 6,896 / 6,896 | exact |
| FY2025 | Q3 | 238,425 / 238,425 | 228,249 / 228,249 | 1,642 / 1,642 | 8,534 / 8,534 | exact |
| FY2025 | Q4 | 118,580 / 118,580 | 110,775 / 110,775 | 1,041 / 1,041 | 6,764 / 6,764 | exact |
| FY2026 | Q1 | 82,477 / 82,477 | 74,849 / 74,849 | 392 / 392 | 7,236 / 7,236 | exact |
| FY2026 | Q2 | 121,912 / 121,912 | 112,465 / 112,465 | 585 / 585 | 8,862 / 8,862 | exact |
| FY2026 | Q3 | 230,263 / 230,263 | 219,510 / 219,510 | 1,580 / 1,580 | 9,173 / 9,173 | exact |
| FY2026 | Q4 | 119,207 / 119,207 | 111,032 / 111,032 | 410 / 410 | 7,765 / 7,765 | exact |
| **FY2026** | **year** | **553,859 / 553,859** | **517,856 / 517,856** | **2,967 / 2,967** | **33,036 / 33,036** | **exact** |

Positions certified also match DOL exactly for every quarter except FY2025 Q1 (161,494 vs 153,796, the same 1,733 extra cases).

**Employer spot check** (DOL's top-10 employer table, positions certified, by FEIN): Apple FY2026 18,253 / 18,253 and Databricks FY2026 16,400 / 16,400 (exact); Amazon.com Services FY2025 60,036 / 60,031; NVIDIA FY2025 45,712 / 45,716. Microsoft FY2025 is 20,686 / 26,686. Microsoft filed 86 blanket LCAs of 100 positions each that were certified and then withdrawn in FY2025 Q4, and DOL's employer table seems to leave most of them out.

## 2. Row counts through the pipeline

| Hop | Check | Result |
|---|---|---|
| file → STAGING | rows in each file = rows landed (`LOAD_AUDIT`): 15 batch and reference files checked one by one, plus the 549 streaming part files as one check | all equal |
| STAGING → FACT_LCA | 1,150,411 rows → 1,137,178 cases = distinct `CASE_NUMBER` | equal; 13,233 repeats removed |
| STAGING → FACT_USCIS_OUTCOME | initial approvals 317,890 = 317,890 | equal |
| events → FACT_JOB_POSTING_EVENT | 18,714 = 18,714 across 549 part files; every event has an employer; open roles (`V_OPEN_ROLES_WITH_HISTORY`) = 12,601 postings whose last event is not CLOSED | equal |
| keys | no duplicate PK / natural key in any fact, dimension, bridge or view; no orphan foreign keys | pass |

## 3. Issues found and how they were handled

| # | Issue | Handling |
|---|---|---|
| 1 | **DOL counts `Certified - Withdrawn` in two different ways.** Our first reconciliation was off by thousands in every quarter: certified too high, withdrawn too low by exactly the same amount. | We worked out DOL's rule from the data: a `Certified - Withdrawn` case counts as *certified* if it was certified in the same fiscal year it was withdrawn, and as *withdrawn* if the certification (`ORIGINAL_CERT_DATE`) was in an earlier fiscal year. With this rule our counts reproduce DOL's split exactly in all 8 quarters. For the app, both statuses still count as sponsorship history, because the employer did get a certified LCA. |
| 2 | **FY2025 Q1 file has 1,733 more cases than DOL's statistics** (all Certified; every decision date is inside Oct–Dec 2024). | Not caused by our pipeline: the file itself has 107,414 rows. Most likely DOL's Q1 statistics were produced before the final Q1 file. Kept as a WARN (1.6% for the quarter, 0.3% for the year) and reported. |
| 3 | **The same case appears in two quarterly files** (13,233 cases, almost all certified in one quarter and withdrawn in a later one). | `FACT_LCA` keeps the row from the latest file and stores `n_source_files`. Per-quarter reconciliation uses the raw file rows, because that is what DOL counts. |
| 4 | **Column drift:** FY2025 Q1 uses `H-1B_DEPENDENT`, later files use `H_1B_DEPENDENT`; USCIS has changed its column names over time. | The loader canonicalizes column names and maps known aliases; columns missing from a file are recorded in `LOAD_AUDIT`. |
| 5 | **One employer, many spellings:** 146,045 employer ids, 39,972 of them filed under more than one raw name (up to 10). normalize() cannot merge some pairs ("Cognizant … US Corp" vs "… U.S. Corporation", "The University of Chicago" vs "University of Chicago"). | `BRIDGE_EMPLOYER_ALIAS` maps every raw name to one `employer_id` (crosswalk, then target list, then normalized name). The batch stage's hand-checked crosswalk (`ref/employer_crosswalk.csv`, 613 rows) groups the top 100 sponsors at brand level, e.g. 16 Amazon entities become one `amazon` (47,966 certified LCAs), and the many Deloitte and TCS spellings each become one employer. Every name in it exists in our data. 86,464 of 154,121 USCIS rows (80% of initial approvals) now match a DOL employer, up from 76% on exact normalized names alone. |
| 6 | **Boards whose company files under a different legal name:** 13 of 55 polled boards have no H-1B history under their board name (e.g. Instacart = Maplebear Inc., Chime = Chime Financial, Palantir = Palantir Technologies, Elastic = Elasticsearch). | The crosswalk maps 12 of them to their filing name, so their postings now get an H-1B history (e.g. Lucid Motors 1,172 certified LCAs, SoFi as Social Finance 419, Palantir 297). Only GitLab remains: it has no H-1B filings (the only match is the unrelated GitLab Foundation), so `NONE` is correct. 41 hand-picked boards had no `employer_name`; they are matched on `employer_id`. |
| 7 | **Wage outliers** (certified H-1B): 1,792 offers above $1M and 60 below $30K, likely unit errors (e.g. an hourly rate entered with unit Year). 0 offers below the prevailing wage. | Kept, not deleted: below the 0.5% threshold. The views use medians, so the outliers do not move the numbers. |
| 8 | **9.2% of certified H-1B LCAs have no wage level** (survey-based prevailing wage). | Mapped to `UNKNOWN` (`wage_level_key = 0`, no lottery weight). `avg_lottery_entries` is averaged over known levels only. |
| 9 | **Postings have no SOC code.** | Keyword rules (`REF_TITLE_SOC_RULE`) map 71% of posting titles. Keywords match whole words only, so "Sweden", "Roswell", "Salesforce" and "Basic" no longer pick up `swe`, `sales` or `asic`. Most unmapped titles are sales and operations roles, which rarely get H-1B. |
| 10 | **USCIS data lags:** the Data Hub publishes only up to FY2023 (see DECISIONS.md). | Profiles show `uscis_fy_min/max`, so the app can say which years the approval rate covers. |
| 11 | **9 USCIS rows with a blank employer name** (4 approvals) were dropped by the employer join. | Blank names now map to one shared `(blank name)` employer, so no approvals are lost. |
| 12 | **One USCIS name, two companies:** the normalized name `lucid` covers Lucid Motors (Newark, CA) and the unrelated Lucid Holdings LLC (New Orleans, tax ID ending 8992, 35 approvals). Under crosswalk names, 7 other tax IDs are not in the crosswalk, but they are the same company with a mistyped tax ID (24 approvals). | A small tax-ID override in the build gives Lucid Holdings its own employer, so Lucid Motors' USCIS numbers no longer include it (initial approval rate 99.4%). A strict tax-ID join was rejected because it would split the 7 real employers. |

## 4. Coverage of the live signal

Of 12,627 open postings, 12,396 (98%) are at employers with certified H-1B LCAs in FY2025–26 (82% before the crosswalk), and 4,975 have a `STRONG` signal (10+ certified H-1B LCAs for the same SOC). 232 posting texts say they will not sponsor. Coverage of big sponsors is limited because most of them do not use Greenhouse or Lever (see ingestion/README.md).
