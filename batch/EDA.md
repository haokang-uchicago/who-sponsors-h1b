# Stage 2: EDA of the raw data, and the operational store

Tingting Wang, batch stage. This page covers what the raw DOL LCA and USCIS files look like, what we found in them, and what the cleaning in `batch/clean.py` does about each finding. The last section shows the Cloud SQL schema that the cleaned data is loaded into, and how it relates to the Snowflake star schema.

All numbers come from the bronze files in `gs://who-sponsors-raw/bronze/`, which hold every column as a string, exactly as published. Unless a line says otherwise, cases are counted once per `CASE_NUMBER`, keeping the row from the latest quarterly file. "Certified" means `Certified` or `Certified - Withdrawn`.

To reproduce the numbers and figures:

```bash
python -m batch.eda --bronze <local copy of bronze/> --silver <local copy of silver/>   # needs pandas, pyarrow, matplotlib
python -m batch.er_diagram
```

## 1. DOL LCA disclosure files

### Shape

| File | Rows | Columns |
|---|---|---|
| FY2025 Q1 | 107,414 | 97 |
| FY2025 Q2 | 132,133 | 98 |
| FY2025 Q3 | 238,425 | 98 |
| FY2025 Q4 | 118,580 | 98 |
| FY2026 Q1 | 82,477 | 98 |
| FY2026 Q2 | 121,912 | 98 |
| FY2026 Q3 | 230,263 | 98 |
| FY2026 Q4 | 119,207 | 98 |
| **Total** | **1,150,411** rows, **1,137,178** distinct cases | |

- **Case status:** Certified 1,044,117 · Certified - Withdrawn 67,514 · Withdrawn 18,659 · Denied 6,888.
- **Visa class:** H-1B 1,109,292 · E-3 Australian 20,319 · H-1B1 Chile 4,417 · H-1B1 Singapore 3,150.
- **Certified H-1B cases:** 1,085,171. The app and the wage statistics use this subset.

**What the cleaning does:** it keeps every status and visa class, and stores `case_status` and `visa_class` on each row. Filtering to certified H-1B happens in the queries, not in the cleaning, so the per-quarter counts can still be reconciled with DOL's published totals.

### Missing values in the key columns

| Column | Blank, all cases | Blank, certified H-1B |
|---|---|---|
| `SOC_CODE` | 0 | 0 |
| `WORKSITE_STATE` | 0 | 0 |
| `WAGE_RATE_OF_PAY_FROM`, `WAGE_UNIT_OF_PAY` | 0 | 0 |
| `PREVAILING_WAGE` | 0 | 0 |
| `EMPLOYER_FEIN` | 0 | 0 |
| **`PW_WAGE_LEVEL`** | **104,112 (9.2%)** | **99,987 (9.2%)** |

The files are nearly complete. The one real gap is the wage level, and it has a reason. Of the 99,987 certified H-1B cases with no level, 94,208 took their prevailing wage from another source: a private salary survey (80,042) or a union contract (CBA, 14,029). Those sources do not use OFLC's Level I–IV scale. Every case that does have a level used the OFLC wage data.

A blank also does not mean the value is valid:
- **SOC codes:** 8,613 are written without `.00`. Seventeen are malformed, for example `541211`, `29-12121` and `19-3094.000`.
- **FEINs:** the placeholder `12-3456789` appears, for example on 39 Amazon cases.

**What the cleaning does:**
- **Wage level:** it stays null and is never guessed. The schema allows only `I`–`IV` or null. Anything computed per level, such as the lottery weight, leaves these cases out, and the warehouse shows their share as `UNKNOWN`.
- **SOC codes:** the first `NN-NNNN` is extracted, so `15-1252.00` and `15-1252` both become `15-1252`. A code with no `NN-NNNN` in it becomes null. A few malformed codes are cut to a wrong 6-digit code, for example `29-12121` to `29-1212`. That affects at most 17 cases.
- **Placeholder FEINs:** they are ignored when the crosswalk groups spellings by FEIN.

### Wage distribution

Offered wages are annualized from the pay unit stated on the form: Year ×1, Month ×12, Bi-Weekly ×26, Week ×52, Hour ×2080. Among certified H-1B cases, the pay unit is Year for 1,007,365, Hour for 75,367, Month for 1,544, Week for 506 and Bi-Weekly for 389.

![Offered wage by level](figures/eda_wage_by_level.png)

| Level | Cases | 10th percentile | Median | 90th percentile |
|---|---|---|---|---|
| I | 195,244 | $58,843 | $83,928 | $140,000 |
| II | 404,366 | $80,038 | $110,000 | $176,400 |
| III | 202,368 | $100,000 | $137,914 | $206,393 |
| IV | 183,206 | $122,595 | $167,024 | $250,000 |

The four levels form clearly separate peaks on a log scale, and Level II is the most common. The median offer is 1.05 times the prevailing wage, so most employers pay close to the legal minimum. The means are useless here: every level has a mean above $260,000, pulled up by a few hundred values in the millions. That is why every wage statistic in the warehouse and the app is a median.

### Outliers

1,792 certified H-1B offers come out above $1M a year and 60 below $30K. Together that is 0.17% of cases. The two groups have different causes:

- **Above $1M: almost all are unit errors.**
  - **Pay unit:** Hour 767, Week 418, Month 326, Bi-Weekly 209 and Year 72. Nearly all of these use a pay unit shorter than a year.
  - **Against the prevailing wage:** 1,731 of the 1,792 are more than 5 times the case's own prevailing wage.
  - **Typical mistake:** an annual salary typed into a shorter pay unit. For 756 cases the unit is Hour but the amount is at least 1,000. One example is $105,997 "per hour" on a case whose prevailing wage is $105,997 a year.
- **Below $30K: these are real low wages, not errors.** All 60 pay at least the prevailing wage, and the prevailing wage itself is under $30K. One example is $12.65 an hour against a prevailing wage of $26,312 a year.

**What the cleaning does:** it keeps every row and does not change any amount.
- Rather than correct the unit, we keep the outliers. Guessing the "right" unit would invent data, and medians are not moved by 0.17% of values.
- `lca_filing.wage_unit_raw` stores the unit as filed, so every outlier can be traced back to the form.
- The warehouse data quality checks (`snowflake/sql/05_dq.sql`, wage sanity) warn if either group grows above 0.5% of cases.

### Surprises

**1. The same case appears in two quarterly files.** 13,233 cases appear twice; none appear more than twice. In 13,223 of them the status goes from `Certified` in an earlier file to `Certified - Withdrawn` in a later one. The earlier copy is always in an FY2025 file, so all the dropped rows come from FY2025 files (figure).

![Rows per file vs cases kept](figures/eda_lca_files.png)

**What the cleaning does:**
- It keeps one row per `CASE_NUMBER`, from the latest file (by fiscal year, then quarter), so a withdrawal is not lost.
- `lca_filing.source_file` records which file the kept row came from.
- Counting the raw rows would overstate FY2025 by 13,233 cases.

**2. Column names change between files.**
- FY2025 Q1 has 97 columns and calls a column `H-1B_DEPENDENT`.
- From Q2 on, the files have 98 columns: that column is renamed `H_1B_DEPENDENT`, and `LAWFIRM_BUSINESS_FEIN` is new.

**What the cleaning does:**
- Bronze is read with `mergeSchema`, so all the columns survive.
- `is_h1b_dependent` is taken from whichever of the two names a file has.
- Any column a file lacks is read as null rather than failing, so a future rename shows up as nulls in one quarter instead of a crash.

**3. One employer, many names.**
- **Raw spellings:** the DOL and USCIS files contain 200,373 distinct raw employer names.
- **Employers with more than one:** after resolution, 39,929 employer ids have more than one raw name. The warehouse bridge table counts 39,972, over a slightly larger set of ids.
- **Case and spacing are not the main cause:** ignoring case and spaces still leaves 29,163 employer ids with more than one name.
- **Amazon:** 55 raw names and 16 real FEINs, plus the placeholder one.
- **No shared key:** DOL gives a full FEIN, USCIS gives only the last 4 digits of the tax ID, and the job boards give neither.

![Employer names](figures/eda_employer_names.png)

**What the cleaning does:**
- **`normalize()`:** every name goes through the same `normalize()` used by the coverage check and the warehouse, which handles case, punctuation, and suffixes such as Inc and LLC.
- **Crosswalk:** for the top 100 sponsors, plus the polled boards that file under a legal name, a hand-checked crosswalk (`ref/crosswalk_manual.csv` → `ref/employer_crosswalk.csv`, 613 rows) maps every spelling to one brand-level `employer_id`.
  - `batch/crosswalk.py suggest` proposes groups from names that normalize the same, or that share a FEIN (or USCIS tax-ID suffix) and leading words.
  - Every group is then checked by hand.
- **`employer_alias`:** maps every normalized spelling to its `employer_id`.

## 2. USCIS H-1B Employer Data Hub

### Shape

| File | Rows |
|---|---|
| FY2021 | 60,806 |
| FY2022 | 59,983 |
| FY2023 | 33,332 |
| **Total** | **154,121** rows, 11 columns |

- **Columns:** Fiscal Year, Employer, Initial Approval, Initial Denial, Continuing Approval, Continuing Denial, NAICS, Tax ID, State, City, ZIP.
- **Totals:** 317,890 initial approvals, 11,231 initial denials, 800,374 continuing approvals and 18,172 continuing denials.
- **Grain:** a row is one employer at one city/ZIP in one year, not one employer per year. 21,485 employer names have more than one row in the same year.

**What the cleaning does:** it sums the rows into `uscis_outcome`, one row per employer × fiscal year × state. `n_source_rows` records how many Data Hub rows went into each one.

### Missing values

| Column | Blank rows |
|---|---|
| Employer | 9 |
| Tax ID | 396 |
| State / City / ZIP | 2,486 / 2,484 / 2,496 |
| The four counts, NAICS, Fiscal Year | 0 |

**What the cleaning does:**
- **Blank employer name:** becomes the placeholder `(blank name)`, the same one the warehouse uses.
- **Blank state:** becomes `'XX'`, because `state` is part of the primary key. The warehouse uses `'UNKNOWN'`; see `docs/data_contracts.md` section 4.
- **Blank tax ID:** becomes null.

### Distribution

![USCIS approvals per employer](figures/eda_uscis_rank.png)

Approvals are extremely concentrated. The top 1% of employer names hold 47.7% (FY2021), 46.8% (FY2022) and 38.5% (FY2023) of initial approvals, while the median employer has one or none. On a log-log plot the curve is close to a straight line, the shape of a power law. 79,831 rows (52%) have zero initial approvals; they record only continuing petitions, which are extensions and changes of status.

**What this means for the analysis:** an employer's approval rate comes from very small numbers for most employers. The app's employer profile therefore shows the approved and denied counts next to the rate. Initial and continuing petitions are kept in separate columns, because only initial approvals reflect new hires entering the cap.

### Surprises

**1. Tax ID has only 4 digits, and some have lost their leading zeros.**
- 149,660 rows have 4 digits.
- 4,065 rows have 1–3 digits, because the value was stored as a number at some point and the leading zeros were dropped (e.g. `612` for `0612`).

**What the cleaning does:** `last4()` pads the value back to 4 digits, so the crosswalk can match it against the last 4 digits of the DOL FEIN. A strict tax-ID join was rejected: other typos would split real employers, for example Riot Games 8567 vs 8564.

**2. FY2023 is much smaller.** It has 33,332 rows and 10,242 employers with an initial approval, against about 60,000 rows and 25,000–29,000 employers in each earlier year. The Data Hub publishes only up to FY2023, two years behind the LCA data. We therefore don't compare yearly totals across FY2023. The app's employer profile sums FY2021–FY2023.

## 3. Operational store (Cloud SQL, OLTP)

The cleaned data is loaded into Cloud SQL, MySQL 8.0, as eight tables in third normal form. Each fact is stored once:
- an employer's name and NAICS code live only in `employer`, not on 1.1 million filings;
- each spelling of a name lives only in `employer_alias`;
- each SOC title lives only in `occupation`.

![Cloud SQL ER diagram](figures/cloudsql_er.png)

| Table | Primary key | Foreign keys | Rows | Written by |
|---|---|---|---|---|
| `occupation` | `soc_code` | | 915 | batch loader |
| `employer` | `employer_id` | | 146,041 | batch loader |
| `employer_alias` | `source_system, name_normalized` | `employer_id` → employer | 182,061 | batch loader |
| `job_board` | `platform, slug` | `employer_id` → employer | 55 | batch loader |
| `lca_filing` | `case_number` | `employer_id` → employer, `soc_code` → occupation | 1,137,178 | batch loader |
| `uscis_outcome` | `employer_id, fiscal_year, state` | `employer_id` → employer | 128,850 | batch loader |
| `prevailing_wage` | `area_code, soc_code, wage_year` | `soc_code` → occupation | 449,440 | batch loader |
| `job_posting` | `source, slug, job_id` | `(source, slug)` → job_board, `employer_id` → employer | 12,601 | posting sync (Stage 1) |

Row counts are from the team instance `who-sponsors-h1b-516901:us-central1:who-sponsors-mysql`. The batch tables were loaded on 2026-12-08 and the posting sync ran on 2026-12-09; every count matches silver. `lca_filing` also keeps `employer_name_raw` and `employer_fein` as they appear on each filing. They describe the filing, not the employer, and they let any row be checked against the source.

**How it is loaded:** `batch/load_cloudsql.py` loads the tables in foreign-key order.
- The three dimension tables (`occupation`, `employer`, `job_board`) are upserted. After a full load, rows nothing refers to any more are deleted. Rows that `job_posting` still points at are kept, because the live sync writes into that table between batch runs.
- The fact tables are deleted and re-inserted in one transaction each, so a failed load rolls back.

**Dimensional model.** The Snowflake star schema (`snowflake/sql/02_mart_ddl.sql`) models the same data for analytics:

| Cloud SQL (normalized) | Snowflake (star) |
|---|---|
| `employer` + `employer_alias` | `DIM_EMPLOYER` (surrogate `employer_key`, plus name-variant and FEIN counts) + `BRIDGE_EMPLOYER_ALIAS` |
| `occupation` | `DIM_OCCUPATION` (plus SOC major group) |
| `lca_filing` worksite columns, dates, `pw_wage_level` | `DIM_GEO`, `DIM_DATE`, `DIM_WAGE_LEVEL` |
| `lca_filing` | `FACT_LCA`, one row per case |
| `uscis_outcome` | `FACT_USCIS_OUTCOME`, employer × fiscal year × state |
| `prevailing_wage` | `REF_PREVAILING_WAGE` |
| `job_posting` (current open postings) | `FACT_JOB_POSTING_EVENT` (the full OPENED / CLOSED / CHANGED history) |

Both models are built from the same bronze files with the same rules and the same crosswalk, so they share `employer_id` and reconcile exactly. In both stores:
- Stripe has 619 LCA cases, Databricks 1,051 and Cognizant 18,203 (`docs/trace_3_employers.md`).
- Stripe has 742 open postings and Databricks 838.

The split matches the workload:
- Cloud SQL holds the current state, with foreign-key integrity for row lookups and the posting upserts.
- The star schema serves the aggregate questions (median wage by city, lottery weight by employer) that the app and the MCP server ask.
