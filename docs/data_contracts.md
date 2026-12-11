# Data Contracts (frozen at the end of Phase 1)

These are the hand-off points between stages. If you need to change one, post in the group chat and update this file in the same PR. Everyone builds against these, using sample data until the upstream stage delivers real data.

## 1. GCS layout (owner: Ingestion)

```
gs://<GCS_BUCKET>/
  raw/dol_lca/fy=2026/q=3/LCA_Disclosure_Data_FY2026_Q3.xlsx      # original file, untouched
  raw/uscis_hub/fy=2026/Employer_Information.csv
  raw/oflc_wage/year=2026/ALC_Export.csv
  raw/jobs/source=greenhouse/dt=2026-12-07/hour=14/<slug>_<epoch>.json   # one poll = one file
  raw/jobs/source=lever/dt=2026-12-07/hour=14/<slug>_<epoch>.json
  bronze/dol_lca/      fy=.../part-*.parquet   # same columns as raw, converted to parquet, all string
  bronze/uscis_hub/    ...
  bronze/oflc_wage/    ...
  ref/employer_crosswalk.csv                    # hand-checked, see section 3
  ref/target_employers.csv                      # employers we poll: employer_id, platform, slug
```

**Job poll JSON**: the raw API response, wrapped as
`{"source": "greenhouse", "slug": "stripe", "polled_at": "2026-12-07T14:15:00Z", "payload": <raw response>}`

## 2. Job-posting events (owner: Ingestion → consumed by Batch/Streaming)

Streaming job compares each poll to the previous state per `(source, slug, job_id)` and emits:

| column | type | note |
|---|---|---|
| event_id | string | `sha1(source, job_id, event_type, polled_at)` |
| source | string | greenhouse / lever |
| slug | string | board slug |
| job_id | string | platform job id |
| event_type | string | OPENED / CLOSED / CHANGED |
| title | string | |
| location_raw | string | |
| salary_min, salary_max | double | null if not shown |
| mentions_no_sponsorship | boolean | regex from `check_coverage.py` |
| updated_at | timestamp | platform's own timestamp |
| polled_at | timestamp | |

## 3. Employer crosswalk (owner: Batch, the hardest part)

`employer_id` is OUR key, used everywhere downstream.

| column | example |
|---|---|
| employer_id | `stripe` |
| employer_name_canonical | Stripe, Inc. |
| dol_name_normalized | stripe |
| uscis_name_normalized | stripe |
| uscis_tax_id_last4 | 1234 (if available) |
| platform | greenhouse |
| slug | stripe |
| match_method | exact_norm / manual / fuzzy |

MVP: auto-match with `normalize()` from `check_coverage.py`, then hand-check the top 100 employers.

## 4. Cloud SQL (MySQL) operational store (owner: Batch)

Normalized, current-state tables (3NF). DDL: `sql/cloudsql/01_schema.sql`. Batch tables are cleaned by `databricks/batch_clean.py` into `silver/<table>/` and loaded by `batch/load_cloudsql.py`.

| Table | Primary key | Written by |
|---|---|---|
| `occupation` | `soc_code` (`NN-NNNN`) | batch |
| `employer` | `employer_id` (same ids as Snowflake `DIM_EMPLOYER`) | batch |
| `employer_alias` | `source_system` (`dol`/`uscis`), `name_normalized` | batch |
| `job_board` | `platform`, `slug` | batch, from `ref/target_employers.csv` |
| `job_posting` | `source`, `slug`, `job_id`; current open postings only | ingestion (`ingestion/cloudsql/upsert_job_postings.py`) |
| `lca_filing` | `case_number`; latest quarterly file wins | batch |
| `uscis_outcome` | `employer_id`, `fiscal_year`, `state` | batch |
| `prevailing_wage` | `area_code`, `soc_code`, `wage_year` | batch |

- `employer` and `job_board` must exist before `job_posting` is written (foreign keys).
- Wages are annual USD (hour × 2080, week × 52, bi-weekly × 26, month × 12).
- `uscis_outcome.state` is `'XX'` when USCIS gives no state; Snowflake uses `'UNKNOWN'` for the same rows.

## 5. Snowflake star schema (owner: Warehouse)

Database `WHO_SPONSORS`, schemas `STAGING` (raw loads) and `MART` (star):

**Dimensions**
- `DIM_EMPLOYER` (employer_key, employer_id, name, naics, hq_state, platform, slug)
- `DIM_OCCUPATION` (occupation_key, soc_code, soc_title)
- `DIM_GEO` (geo_key, city, state, msa/area_code)
- `DIM_DATE` (date_key, date, fiscal_year, fiscal_quarter)
- `DIM_WAGE_LEVEL` (wage_level_key, level I–IV, lottery_entries 1–4)

**Facts**
- `FACT_LCA` — grain: one LCA filing. Measures: offered_wage_annual, wage_level, case_status, n_workers.
- `FACT_USCIS_OUTCOME` — grain: employer × fiscal year × state. Measures: initial/continuing approvals & denials.
- `FACT_JOB_POSTING_EVENT` — grain: one posting event (section 2).

**Serving views** (what the app and MCP server read; keep these stable):
- `MART.V_EMPLOYER_SPONSOR_PROFILE` — per employer: LCA count by year, top SOC codes, median wage, wage-level mix, approval rate.
- `MART.V_OPEN_ROLES_WITH_HISTORY` — each open posting joined to its employer's sponsorship history for a similar SOC/city.
- `MART.V_DQ_RECONCILIATION` — our totals vs. DOL Selected Statistics.
