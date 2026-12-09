# Stage 3: Warehouse & data quality (Snowflake)

**Owner:** Junyisun Cai (`Joey-Suncai`). Issues #7, #8, #16, #17, #24.

```
GCS bronze/ + silver/job_posting_event/ + ref/*.csv
        │  load_staging.py (all strings, LOAD_AUDIT row counts)
        ▼
WHO_SPONSORS.STAGING   LCA_RAW · USCIS_RAW · OFLC_WAGE_RAW · JOB_POSTING_EVENT · TARGET_EMPLOYERS · EMPLOYER_CROSSWALK · DOL_SELECTED_STATISTICS · LOAD_AUDIT
        │  03_mart_build.sql (typing, dedupe, employer resolution, title → SOC)
        ▼
WHO_SPONSORS.MART      DIM_EMPLOYER · DIM_OCCUPATION · DIM_GEO · DIM_DATE · DIM_WAGE_LEVEL
                       FACT_LCA · FACT_USCIS_OUTCOME · FACT_JOB_POSTING_EVENT
                       BRIDGE_EMPLOYER_ALIAS · REF_PREVAILING_WAGE · REF_TITLE_SOC_RULE · REF_DOL_SELECTED_STATISTICS
        │  04_views.sql                                   05_dq.sql
        ▼                                                    ▼
V_EMPLOYER_SPONSOR_PROFILE · V_OPEN_ROLES_WITH_HISTORY    DQ_CHECK_RESULT · V_DQ_CHECKS_LATEST · V_DQ_RECONCILIATION
```

## Files

| File | What |
|---|---|
| `sql/00_setup.sql` | One-off, run as ACCOUNTADMIN in Snowsight: warehouse, database, schemas, roles `WHO_SPONSORS_RW` / `WHO_SPONSORS_RO` |
| `sql/01_staging.sql` | STAGING tables (`CREATE IF NOT EXISTS`, never drops data) |
| `sql/02_mart_ddl.sql` | MART tables, rebuilt every build |
| `sql/03_mart_build.sql` | STAGING → MART: dedupe, wage annualization, employer resolution, title → SOC |
| `sql/04_views.sql` | The serving views the app and MCP server read |
| `sql/05_dq.sql` | Data quality checks → `DQ_CHECK_RESULT` |
| `load_staging.py` | Loads bronze/silver parquet, ad-hoc files, the hand-made sample and `ref/` CSVs into STAGING |
| `warehouse.py` | One command for everything (below) |
| `sample/sample_*.csv` | Hand-made sample (12 LCAs, 6 USCIS rows, 8 posting events) with the tricky cases on purpose |
| `tests/` | Offline tests: `python -m pytest snowflake/tests` |

## Run it

```bash
pip install -r requirements.txt
# .env: SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_PRIVATE_KEY_FILE (or SNOWFLAKE_PASSWORD),
#       SNOWFLAKE_ROLE=WHO_SPONSORS_RW, SNOWFLAKE_WAREHOUSE=WHO_SPONSORS_WH, GCS_BUCKET=who-sponsors-raw
python snowflake/warehouse.py all --sample      # sample data end to end (~1 min)
python snowflake/warehouse.py all --bronze      # real data from GCS end to end
python snowflake/warehouse.py dq                # checks only; exit code 1 if anything FAILs
```

Step by step: `staging-ddl`, `load <load_staging args>`, `build`, `dq`. Loading the same file twice replaces it (rows are keyed by `_SOURCE_FILE`).
Useful load flags: `--only dol_lca job_events` (some sources only), `--truncate` (empty those tables first),
`--files <paths> --source dol_lca` (local files; fiscal year and quarter are read from names like `FY2026_Q3`).
Posting events load incrementally (only part files not yet in `LOAD_AUDIT`), so refreshing the app's data is
`python snowflake/warehouse.py all --bronze --only job_events`, about a minute.
Switching a source from local files to bronze? Add `--truncate`, because the two loads use different `_SOURCE_FILE` names:
`python snowflake/warehouse.py all --bronze --only dol_lca uscis_hub oflc_wage --truncate`.

Account setup is in `sql/00_setup.sql`. Snowflake requires MFA for password logins, so scripts and the app should use key-pair auth (instructions in that file).

## Modelling decisions

- **Grain.** `FACT_LCA` = one LCA case. A case can appear in two quarterly files (certified in one quarter, withdrawn in a later one); we keep the row from the latest file and record `n_source_files`. `FACT_USCIS_OUTCOME` = employer × fiscal year × state. `FACT_JOB_POSTING_EVENT` = one event from the streaming job.
- **Fiscal year** of an LCA = the fiscal year of the DOL file it came from, which is the quarter the case was decided in. That matches how DOL publishes its Selected Statistics.
- **Wages** are annualized: Year ×1, Month ×12, Bi-Weekly ×26, Week ×52, Hour ×2080.
- **Employer resolution** (`BRIDGE_EMPLOYER_ALIAS`), first rule that applies: (1) the hand-checked crosswalk from the batch stage (`ref/employer_crosswalk.csv`: the top 100 sponsors at brand level plus the polled boards that file under a legal name; read from the repo, or from GCS `ref/` if the file is not in the checkout); (2) `ref/target_employers.csv`, so a polled board and its DOL filings share one `employer_id` (boards with no `employer_name` are matched on their `employer_id`); (3) the normalized name, using the same `normalize()` as the coverage check. A USCIS name that equals a DOL name inherits the DOL id. When one normalized USCIS name covers an unrelated company, `USCIS_TAX_ID_OVERRIDE` in `03_mart_build.sql` gives the rows with that tax ID (last 4) their own employer (today only `lucid` 8992 → `lucid_holdings`). We do not join on tax ID everywhere, because other unlisted tax IDs under crosswalk names are typos of the same company (e.g. Riot Games 8567 vs 8564). Spellings normalize() cannot merge (e.g. "Cognizant ... US Corp" vs "Cognizant ... U.S. Corporation", "The University of Chicago" vs "University of Chicago") stay separate unless the crosswalk covers them.
- **Surrogate keys** are `HASH(natural key)`, so they are stable across rebuilds.
- **Title → SOC** for postings uses keyword rules in `REF_TITLE_SOC_RULE` (first match by priority). Keywords match whole words, with an optional plural or -ing/-ure ending, so `swe` does not match "Sweden" and `sales` does not match "Salesforce". `occupation_key` stays null when nothing matches.
- **Sponsorship history** in the views = certified H-1B LCAs (`visa_class = 'H-1B'`, Certified or Certified - Withdrawn). Other visa classes (H-1B1, E-3) are kept in `FACT_LCA` for reconciliation but not served.

## Serving views (stable columns for `app/` and `mcp_server/`)

Read them with role `WHO_SPONSORS_RO`.

### `MART.V_EMPLOYER_SPONSOR_PROFILE`: one row per employer
`employer_key, employer_id, employer_name, naics, hq_state, platform, slug, has_job_board, lca_certified_total, lca_new_employment, lca_by_fy` (object, e.g. `{"2025": 120, "2026": 98}`), `lca_fy_min, lca_fy_max, top_soc_codes` (array of up to 3 `{soc_code, soc_title, lca_count}`), `median_offered_wage, median_prevailing_wage, share_level_i, share_level_ii, share_level_iii, share_level_iv, share_level_unknown, avg_lottery_entries` (1–4, known levels only), `uscis_initial_approvals, uscis_initial_denials, uscis_continuing_approvals, uscis_continuing_denials, initial_approval_rate, uscis_fy_min, uscis_fy_max`.
Includes every employer with a certified H-1B LCA, a USCIS row or a polled board.

### `MART.V_OPEN_ROLES_WITH_HISTORY`: one row per open posting
Open = the latest event for `(source, slug, job_id)` is not `CLOSED`.
`source, slug, job_id, title, location_raw, posting_city, posting_state, salary_min, salary_max, mentions_no_sponsorship, first_seen_at, last_event_at, last_event_type, employer_key, employer_id, employer_name, mapped_soc_code, mapped_soc_title, employer_lca_total, employer_lca_same_soc, employer_lca_same_soc_state, median_wage_same_soc, share_level_3_4_same_soc, initial_approval_rate, sponsorship_signal`.
`sponsorship_signal`: `SAYS_NO_SPONSORSHIP` (the posting text says so), `STRONG` (≥ 10 certified H-1B LCAs for the same SOC), `SOME` (any for the same SOC, or ≥ 10 overall), `WEAK` (any H-1B LCA), `NONE`.

### `MART.V_DQ_RECONCILIATION`: our LCA counts vs DOL Selected Statistics
`fiscal_year, fiscal_quarter` (0 = full year), `metric` (determinations, certified, denied, withdrawn, positions_requested, positions_certified), `dol_published, staging_value` (rows in the quarterly files), `mart_value` (after cross-quarter dedupe), `diff_staging_vs_dol, pct_diff_staging_vs_dol, removed_as_cross_quarter_duplicates, status` (MATCH / WITHIN_2PCT / MISMATCH / NOT_LOADED / PARTIAL_YEAR / SAMPLE_DATA), `source_url`.
DOL's figures are in `ref/dol_selected_statistics.csv`, copied from the FY2024–FY2026 LCA Selected Statistics PDFs.
DOL counts a `Certified - Withdrawn` case as **certified** if it was certified in the same fiscal year it was withdrawn, and as **withdrawn** if it was certified in an earlier fiscal year (`ORIGINAL_CERT_DATE`). The view applies the same rule; it reproduces DOL's certified/withdrawn split exactly for all 8 quarters of FY2025–FY2026.

### `MART.V_DQ_CHECKS_LATEST`: results of the latest DQ run
`check_group, check_name, object_name, expected, actual, status` (PASS / WARN / FAIL), `detail`.

## Data quality checks (`sql/05_dq.sql`)

| Group | What it checks | Fails when |
|---|---|---|
| row_count | every STAGING/MART table and view has rows | a table is empty |
| duplicates | primary and natural keys are unique (facts, dims, bridge, views) | any duplicate |
| nulls | required columns (employer, status, dates); share of unknown SOC, geo, wage level | above the threshold |
| referential | every fact foreign key exists in its dimension | any orphan |
| distribution | LCA cases per fiscal year; decision date inside the file's quarter | year outside 2020–2027 |
| wage | offered < prevailing, > $1M, < $30K (certified H-1B) | WARN only |
| reconciliation | file rows = STAGING rows (LOAD_AUDIT; one check per file, but all streaming part files in `silver/job_posting_event/` form one check that names any file that doesn't match); distinct cases STAGING = FACT_LCA; USCIS approvals STAGING = fact; STAGING vs DOL Selected Statistics | any lost row; DOL gap > 2% |
