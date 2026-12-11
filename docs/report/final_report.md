# Who Sponsors?

H-1B sponsorship intelligence for international job seekers

Final Project Report | Data Engineering | University of Chicago | December 2026

**Team:** Xinyao Huang (ingestion and streaming) · Tingting Wang (operational store and batch) · Junyisun Cai (warehouse and data quality) · Hao Kang (analytics and serving)

**Repository:** https://github.com/haokang-uchicago/who-sponsors-h1b

## 1. Summary

About 1.18 million international students studied in the US in 2024/25, and most who want to keep working here need an employer that will sponsor an H-1B. Job postings rarely say whether the employer sponsors, and since the FY2027 lottery, selection is weighted by wage level: a Level IV wage gets four entries, a Level I wage one. We built a pipeline that answers one question:

> "Which open roles, right now, are at employers that have actually sponsored H-1B for this kind of job, at what wage level, and with what approval record?"

The pipeline joins three government sources (DOL LCA disclosures, the USCIS H-1B Employer Data Hub, and OFLC prevailing wages) with job postings polled every 15 minutes from 55 Greenhouse and Lever job boards. Data lands in Google Cloud Storage, is cleaned with PySpark on Databricks, turned into posting events by Spark Structured Streaming, stored in Cloud SQL (MySQL) for operational use and in a Snowflake star schema for analytics, and served through a Streamlit app and an MCP server that lets Claude answer questions from the warehouse.

**By the numbers:** 1,137,178 LCA cases (FY2025–FY2026), 1,085,171 of them certified H-1B; 146,045 employers resolved to one id each; 18,714 posting events; 12,601 open postings, 8,214 of them in the US. Our counts match DOL's published statistics exactly for every quarter of FY2026, and 109 automated checks run after every build (105 pass, 4 warn, 0 fail).

**What we found:**
- 99% of open US postings on the boards we poll are at employers with certified H-1B LCAs, but only 39% are at employers with ten or more certified LCAs for the same occupation.
- Among the 15 largest sponsors, the average lottery weight ranges from 2.16 entries (Amazon) to 3.44 (NVIDIA).
- For the same occupation, Software Developers, the median certified H-1B wage is 72% higher in San Francisco ($197,101) than in Irving, Texas ($114,754).
- Only 9 of the top 100 H-1B sponsors have a public Greenhouse or Lever board, so job-board coverage of the biggest sponsors is low. We measured this and report it as a finding.

## 2. Data sources

| Source | What it gives us | Coverage in this project | Volume |
|---|---|---|---|
| DOL LCA disclosure data (OFLC) | Every Labor Condition Application: employer, job title, SOC code, worksite, offered and prevailing wage, wage level, status | FY2025 Q1 – FY2026 Q4 (8 quarterly files) | 1,150,411 rows, 1,137,178 distinct cases |
| USCIS H-1B Employer Data Hub | Initial and continuing approvals and denials per employer, fiscal year and state | FY2021 – FY2023 (latest published) | 154,121 rows, 317,890 initial approvals |
| OFLC prevailing wage data | Level I–IV wages per area and SOC | Wage year 2025–26 | 449,440 rows |
| Greenhouse and Lever public job APIs | Open postings: title, location, salary range, posting text | 55 boards, polled every 15 minutes from 2026-12-06 to 2026-12-08 (Section 5) | 18,714 events, 12,601 open postings |
| DOL LCA Selected Statistics | Published totals per quarter, used only to check our counts | FY2025, FY2026 | 105 reference rows |

An LCA is a filing, not a hire: an employer files one before it petitions for an H-1B worker. Certified LCAs are therefore the best public signal of intent to sponsor for a given job, place and wage.

**How we got the data, and whether we may use it.** The three government sources are public data published by US federal agencies, which are in the public domain (17 U.S.C. 105). dol.gov and uscis.gov refuse scripted downloads (HTTP 403), so the files were downloaded in a browser from the DOL performance-data page, the USCIS H-1B Employer Data Hub and flag.dol.gov, and uploaded to the bucket by a script that checks names and paths. DOL publishes LCA files every quarter and USCIS and OFLC once a year. The postings come from the public Greenhouse and Lever board APIs that employers' own career pages are built on: no account or key, read-only requests, 55 boards every 15 minutes (5,280 requests a day). They return only postings anyone can see on the web. We did not review the vendors' full terms of service, so the postings are used for this course project only, and no data of any kind is committed to git. URLs and file names for every source are in `ingestion/EDA.md`.

**Big data.** The postings are processed as a stream with Spark Structured Streaming on Databricks (Section 5), and the 1.15 million LCA rows are cleaned with PySpark (Section 6).

## 3. Exploratory data analysis

Each stage profiled the data it owns before building on it. The full write-ups, with every number, are `ingestion/EDA.md` (sources and job postings), `batch/EDA.md` (the raw LCA and USCIS files) and `snowflake/EDA.md` (warehouse profile and missing values per column). This section collects what we found and what it changed in the design.

**Shape.** 8 LCA files with 97–98 columns hold 1,150,411 rows and 1,137,178 distinct cases; Q3 (April–June, right after the lottery) is the peak quarter in both fiscal years. 3 USCIS files with 11 columns hold 154,121 rows, where a row is one employer at one city in one year. The OFLC table has 449,440 prevailing wages. The postings produced 18,714 events for 12,896 postings over 1.9 days (2026-12-06 02:09 to 2026-12-08 00:45 Pacific time).

| Area | What we found | What the pipeline does about it |
|---|---|---|
| Missing values | The LCA files are nearly complete: SOC code, worksite state, wages and FEIN are never blank. The one gap is the wage level, blank for 9.2% of certified H-1B cases, almost all because the prevailing wage came from a private salary survey (80,042) or a union contract (14,029), which have no Level I–IV. | The level stays null (`UNKNOWN` in the warehouse) and is never guessed. Lottery-weight averages leave these cases out and say so. |
| Wage outliers | 1,792 certified H-1B offers annualize above $1M, 1,731 of them more than 5 times their own prevailing wage: mostly annual salaries entered with an hourly or weekly pay unit. 60 are below $30K, but all of them pay at least their (low) prevailing wage. The mean of every level is above $260,000. | Rows are kept unchanged and the filed unit is stored, so every outlier can be traced to the form. Every wage statistic is a median. A DQ check warns if either group grows above 0.5% of cases. |
| Repeated cases | 13,233 cases appear in two quarterly files, almost all going from Certified to Certified - Withdrawn. | One row per case, and the latest file wins. Counting raw rows would overstate FY2025 by 13,233 cases. |
| Schema drift | FY2025 Q1 has 97 columns and calls a column `H-1B_DEPENDENT`; later files have 98 and call it `H_1B_DEPENDENT`. | Bronze is read with `mergeSchema` and both names are accepted. A missing column becomes null instead of failing the job. |
| Employer identity | 200,373 raw employer names, and 39,972 employer ids have more than one (warehouse bridge table; the batch output counts 39,929 over a slightly smaller set of ids) (Amazon: 55 names and 16 FEINs). DOL gives a full FEIN, USCIS only the last 4 digits of the tax ID (4,065 of them missing leading zeros), and job boards neither. `12-3456789` is used as a placeholder FEIN. | The hand-checked crosswalk and alias bridge (Sections 6 and 7). Tax-ID suffixes are padded back to 4 digits, and placeholder FEINs are ignored. |
| Concentration | 90,400 employers filed certified H-1B LCAs: the top 1% filed 54% of them, and 47% filed only one. The top 1% of USCIS names hold 39–48% of initial approvals each year. | The app shows counts next to every rate, so a 100% approval rate on three petitions is visibly thin. |
| USCIS recency | FY2023 has 10,242 employers with an initial approval, against 25,000–29,000 in earlier years, and nothing after FY2023 is published. | Yearly USCIS totals are not compared; employer profiles sum FY2021–FY2023. |
| Posting location | 4,387 of the 12,601 open postings (35%) are only outside the US. The warehouse view parsed a state for about a quarter of postings and read "Pune, IN" as Indiana. | The query layer classifies every location and hides outside-US postings by default (Section 8). |
| Posting pay | 98.1% of open postings have no salary range: our parser does not read pay from Greenhouse, and 66.5% of Lever postings have none. | The product never ranks or filters on posted pay. Wages come from the LCAs and the OFLC table, which are complete. |
| Posting titles | Postings have no SOC code. Keyword rules map 71% of titles; most of the rest are sales and operations roles. | An unmapped posting falls back to the employer's overall H-1B record, and the report calls the mapping approximate. |
| Event churn | CHANGED is 29% of events, and three boards (Okta, Airbnb, Waymo) produce 87% of them. | Whether a posting is open depends only on OPENED and CLOSED events, so a noisy board cannot distort the counts. |

### 3.1 Wages: four levels and a long right tail

![Offered wage by prevailing-wage level](../../batch/figures/eda_wage_by_level.png)

*Annualized offered wage of certified H-1B cases by wage level, log scale (`batch/EDA.md`). Medians: Level I $83,928, II $110,000, III $137,914, IV $167,024.*

### 3.2 Repeated cases and many names for one employer

![Rows per file and cases kept](../../batch/figures/eda_lca_files.png) ![Raw names per employer](../../batch/figures/eda_employer_names.png)

*Left: rows per LCA file and the cases kept after removing repeats; all repeats sit in FY2025 files. Right: the employers with the most raw spellings in the DOL and USCIS files (`batch/EDA.md`).*

### 3.3 A few employers hold most approvals and postings

![USCIS approvals per employer](../../batch/figures/eda_uscis_rank.png) ![Open postings by employer](../../ingestion/figures/eda_open_postings_by_employer.png)

*Left: USCIS initial approvals per employer by rank, log-log; the near-straight line is a power law, and FY2023 is much smaller (`batch/EDA.md`). Right: open postings per board as of the last poll, 2026-12-08 00:45 Pacific time; the largest board holds 6.7% and the 10 largest 43% (`ingestion/EDA.md`).*

## 4. Architecture

![Pipeline architecture](../figures/architecture.png)

Each team member owned one stage and presents it. Stages hand off only through the table schemas and file paths frozen in `docs/data_contracts.md`, so all four stages were built in parallel against sample data from the first day and switched to real data on day four.

| Stage | Owner | Technology | Output |
|---|---|---|---|
| 1. Ingestion and streaming | Xinyao Huang | Python, GCS, GCE cron, Spark Structured Streaming on Databricks | `raw/`, `bronze/`, `silver/job_posting_event/` in GCS |
| 2. Operational store and batch | Tingting Wang | PySpark on Databricks, MySQL 8.0 on Cloud SQL | `silver/` tables, employer crosswalk, 8 Cloud SQL tables |
| 3. Warehouse and data quality | Junyisun Cai | Snowflake | `STAGING`, `MART` star schema, 3 serving views, 109 DQ checks |
| 4. Analytics and serving | Hao Kang | Streamlit, MCP (Python SDK), matplotlib | 4-page app, 5 MCP tools, 3 insight charts |

## 5. Stage 1: Ingestion and streaming (Xinyao Huang)

The ingestion stage lands all source data in a single Google Cloud Storage bucket using a raw / bronze / silver layout. Static sources (DOL LCA disclosures for FY2025–FY2026, the USCIS Employer Data Hub for FY2021–FY2023, and the OFLC wage file) are stored exactly as published and then converted to parquet with every column kept as a string, deferring type decisions to the batch stage. dol.gov and uscis.gov return HTTP 403 to scripts, so those files were downloaded in a browser and uploaded with a script that validates names and paths. Conversion reads from and writes to the bucket, so nothing large touches a laptop.

Job postings are collected by a poller on a GCE e2-micro VM that queries the public Greenhouse and Lever APIs for 55 employers every 15 minutes and stores each response as JSON in `raw/jobs/`. The employer list came from a coverage check of the top 300 H-1B sponsors: only 9 of the top 100 (31 of the top 300) have a findable board, covering 3.6% of the top 100's filings. Hand-picked boards were added, and 7 slug matches that pointed to the wrong company were removed.

A Spark Structured Streaming job, run every 15 minutes as a scheduled Databricks job on serverless compute (about one minute per run), compares each new snapshot with the previous state of the same board and appends OPENED, CLOSED and CHANGED events while keeping a state table of currently open postings. Because snapshots are immutable and event ids are deterministic (`sha1(source, job_id, event_type, polled_at)`), the job can be replayed from its checkpoint without creating duplicates. A pure-Python diff with unit tests prevents false CHANGED events (a NaN-versus-None comparison inside pandas had flagged unchanged jobs). Serverless limits (no cache or RDD, lazy paths, memory) required an explicit schema, one poll round per batch, and a probe-then-fallback for the first run. The first full run produced 12,629 OPENED, 2 CLOSED and 3 CHANGED events; by 2026-12-08 the stream had produced 18,714 events. After the run at 00:45 Pacific time on December 8, Databricks Free Edition stopped allowing new job runs in the workspace, so the events, the warehouse and the app hold the postings as of that time. Restarting the stream needs a workspace that allows job runs; the steps are in `ingestion/README.md`. A separate script upserts the open postings into Cloud SQL `job_posting` (12,601 rows on 2026-12-09).

## 6. Stage 2: Operational store and batch processing (Tingting Wang)

The batch stage cleans the bronze files into typed tables and keeps an operational copy in Cloud SQL (MySQL 8.0). A PySpark notebook (`databricks/batch_clean.py`, rules in `batch/clean.py`) writes one parquet folder per Cloud SQL table to `silver/`: occupation, employer, employer alias, job board, LCA filing (partitioned by fiscal year), USCIS outcome and prevailing wage. The rules mirror the Snowflake build so that the two stores reconcile: one row per `CASE_NUMBER` with the latest quarterly file winning; wages annualized (hour ×2080, week ×52, bi-weekly ×26, month ×12); SOC codes normalized to `NN-NNNN`; DOL's renamed `H-1B_DEPENDENT` column read under both names; and bad values turned into nulls rather than failing the job, because Databricks serverless runs in ANSI mode. The last cells fail the run if a row count differs from the distinct bronze cases, a primary key is duplicated, or a foreign key is missing. Databricks Free Edition cannot read GCS directly, so the notebook takes a `base` path and was run on a Unity Catalog Volume copy of bronze; a local run gave identical output row for row. The EDA behind these rules (missing wage levels, wage outliers, repeated cases, renamed columns, employer spellings) is in `batch/EDA.md`.

The hardest part of the project sits in this stage: the **employer crosswalk**. The same company files under many names, and DOL, USCIS and the job boards share no key. `batch/crosswalk.py suggest` groups spellings that normalize to the same name or share a FEIN (or USCIS tax-ID suffix) and leading words, ignoring placeholder FEINs; every group is then checked by hand in `ref/crosswalk_manual.csv` (744 rows, one per raw spelling), and `build` produces `ref/employer_crosswalk.csv` (613 rows). The team chose brand level: all entities of one brand share an `employer_id`, so 16 Amazon entities become `amazon`. The crosswalk also maps job boards to the legal names their companies file under (Instacart → Maplebear Inc., SoFi → Social Finance), which gave 12 of 13 such boards an H-1B history.

The Cloud SQL schema has 8 tables keyed on the same `employer_id` as Snowflake. `batch/load_cloudsql.py` loads them in foreign-key order: `occupation`, `employer` and `job_board` are upserted, and after a full load only rows nothing refers to are deleted, so rows the live `job_posting` table points at always stay; the other tables are emptied and refilled in one transaction each, so readers see the old rows until commit and a failed load rolls back. It checks column names and lengths before writing and row counts after. The instance (MySQL 8.0, db-g1-small, us-central1) is created by `sql/cloudsql/provision.sh` and reached through the Cloud SQL Auth Proxy. The full run on 2026-12-08 took about 11 minutes and loaded 1,137,178 LCA cases, 146,041 employers, 182,061 aliases, 128,850 USCIS rows, 449,440 prevailing wages and 915 SOC codes, every count equal to silver; the posting sync then added 12,601 open postings. On the instance the three traced employers have the same LCA counts as Snowflake (Stripe 619, Databricks 1,051, Cognizant 18,203).

![Cloud SQL ER diagram](../../batch/figures/cloudsql_er.png)

*The Cloud SQL schema in third normal form: each fact is stored once, for example an employer's name only in `employer` and not on 1.1 million filings (`batch/EDA.md` maps each table to the Snowflake star schema).*

Snowflake is not loaded from Cloud SQL. Both are built from the same bronze files with the same rules and the same crosswalk, so they share `employer_id`. LCA counts and the traced employers agree exactly; employer, alias and USCIS row counts differ by a few rows (for example 146,041 employers in Cloud SQL and 146,045 in Snowflake). Cloud SQL holds the current state with foreign-key integrity for lookups and the posting upserts, and the star schema answers the aggregate questions.

## 7. Stage 3: Warehouse and data quality (Junyisun Cai)

The warehouse stage turns the files in the bucket into one Snowflake database that the app and the MCP server query directly. `STAGING` holds the bronze files, the streaming events and the reference CSVs as plain strings, and every load writes the file's row count to `LOAD_AUDIT`. `MART` is a star schema with three facts at clearly defined grains: `FACT_LCA` (one row per case, 1,137,178), `FACT_USCIS_OUTCOME` (employer × fiscal year × state) and `FACT_JOB_POSTING_EVENT` (one row per event), sharing five dimensions: employer, occupation, geography, date and wage level. Three serving views sit on top: `V_EMPLOYER_SPONSOR_PROFILE`, `V_OPEN_ROLES_WITH_HISTORY` (each open posting with its employer's H-1B record for the same occupation and a sponsorship signal) and `V_DQ_RECONCILIATION`. The stage runs with one command (`python snowflake/warehouse.py all`), posting files load incrementally, and the app connects as a separate read-only service user with key-pair authentication.

The hardest problem was making the warehouse agree with the government's own numbers. The first reconciliation against DOL's Selected Statistics was off by thousands of cases in every quarter: certified too high and withdrawn too low by the same amount. DOL's documentation does not explain this; the rule was found in the data. A `Certified - Withdrawn` case counts as certified when it was certified in the same fiscal year it was withdrawn, and as withdrawn when the certification came in an earlier year. With that rule our counts match DOL exactly for every quarter of FY2026 and three of four quarters of FY2025. FY2025 Q1 has 1,733 more certified cases in the disclosure file than in DOL's report (1.6%), all decided inside the quarter, most likely because DOL published the statistics before the final file; it is kept as a warning. 13,233 cases appear in two quarterly files; `FACT_LCA` keeps the latest row.

Identity was the second problem. 39,972 of the 146,045 employer ids are spelled more than one way. `BRIDGE_EMPLOYER_ALIAS` maps every raw name to one `employer_id`, using the crosswalk first, then the job-board target list, then the normalized name; with it, 80% of USCIS initial approvals match a DOL employer (76% on exact names alone). One USCIS name covered two unrelated companies (Lucid Motors and Lucid Holdings), so a small tax-ID override separates them; a strict tax-ID join was rejected because mistyped tax IDs would split real employers. Postings carry no occupation code, so whole-word keyword rules map 71% of titles to a SOC code ("Sweden" no longer matches `swe`).

**Performance and repeatability.** Everything runs on one X-Small warehouse that suspends after 60 idle seconds, so an idle day costs nothing. A full run (`warehouse.py all --bronze`) takes about 5 minutes (275 s summed step by step, 293 s as one `all` command); the build and the 109 checks take under a minute, and the rest is loading from GCS. The serving views answer in 0.2–1.6 seconds with the result cache off. `FACT_LCA` (1.1 million rows, 58 MB compressed) fits in 8 micro-partitions, and scanning it is about 1.5% of the heaviest query, so a clustering key would add re-clustering cost without making anything faster. The build uses `INSERT OVERWRITE` and `CREATE OR REPLACE VIEW`, and each posting file loads only once (`LOAD_AUDIT`), so it can be re-run at any time. Two consecutive builds give identical `HASH_AGG` hashes for every table and view. Getting there meant breaking ties in `MODE()`, which had let about 1,700 small employers change display name between builds.

**History.** Job postings keep their full history as events in `FACT_JOB_POSTING_EVENT`, one row per OPENED, CHANGED or CLOSED with the title, location and salary at that moment. That gives what an SCD Type 2 posting dimension would: a posting's state at any time is its latest event before that time. `DIM_EMPLOYER` is Type 1 on purpose. Name changes and spellings live in `BRIDGE_EMPLOYER_ALIAS`, and every question is about the company today, so versioned employer rows would only split one company's filings. Details: `snowflake/EDA.md`.

## 8. Stage 4: Analytics and serving (Hao Kang)

All SQL for serving lives in one module, `app/queries.py`, which connects as the read-only user and keeps one connection per process. The Streamlit app and the MCP server both import it, so a number in the app and a number Claude quotes come from the same query. The app has four pages: an employer profile (certified LCAs by year and quarter, Level I–IV mix and average lottery weight, top occupations, offered versus prevailing wage, USCIS approvals, open roles); open roles with sponsorship history; who sponsors a given role in a city; and data quality. Results are cached for 15 minutes, the streaming interval. The MCP server exposes five tools (`find_employer`, `employer_profile`, `list_open_roles`, `who_sponsors_role`, `data_status`) whose descriptions tell Claude which fiscal years each number covers and that an LCA is a filing, not a hire. All five were tested end to end over stdio with the demo prompts in `mcp_server/README.md`.

![Claude Desktop answering the Chicago data-scientist prompt](../figures/mcp_demo_1.png) ![Claude Desktop calling three tools for the Stripe prompt](../figures/mcp_demo_2.png)

*Claude Desktop with the `who-sponsors` server, December 9, 2026. Left: the Chicago data-scientist question, answered with two tool calls. Right: for Stripe, Claude chains `find_employer`, `employer_profile` and `list_open_roles`. Every number shown matches the app and Snowflake.*

Performance was measured with Snowflake's result cache off, on the XS warehouse. Most app pages and MCP tools answer in 0.1 to 3 seconds, and the slowest, the first Open Roles listing, in 2.4 to 5.6 seconds; the first connection takes 0.8 seconds and is reused. Two changes mattered: the home page's headline query used to recompute the postings view six times (12 seconds) and now reads each source once (under 2 seconds, same numbers), and count-only queries skip the extra join to `FACT_LCA` that the row listings need. MCP's `data_status` went from 22 seconds to about 2. Clustering keys were left out on purpose (Section 7). Timings per query are in `app/README.md`.

The hardest problem here was a data issue that only appeared when real answers were read: the polled boards are global, and 4,387 of the 12,601 open postings are located only outside the US, where an H-1B does not apply. The view parsed a state for only 3,349 postings and read "Pune, IN" as Indiana. The query layer now classifies each posting's location text (US place names first, then foreign ones, then bare state codes; any US place makes it US), hides outside-US postings by default, and parses a state for 6,319 US postings. A second problem was mapping a free-text role to an occupation: "software engineer" first matched a small SOC code, so occupations are now ranked by how many LCA job titles match, weighted by volume.

## 9. Findings

The three charts below are produced by `app/make_insight_charts.py` from the same queries as the app; the data tables behind them are in `docs/figures/README.md`.

### 9.1 Lottery weight differs widely among the largest sponsors

![Wage-level mix of the 15 largest sponsors](../figures/insight_1_wage_levels.png)

Under wage-weighted selection, a registration gets one entry per wage level. Averaged over certified H-1B LCAs with a reported level, NVIDIA (3.44), JPMorgan Chase (3.40) and Apple (3.28) file mostly at Levels III–IV, while Amazon (2.16) and TCS (2.19) file mostly at Levels I–II. The outsourcing firms Infosys and TCS file 70% and 84% of their LCAs at Level II and almost none at Level I. For a student, the same job title can carry very different lottery odds depending on the employer's wage policy. Note that 9.2% of certified LCAs report no wage level (survey-based prevailing wages) and are left out of the average.

### 9.2 Most open US roles are at sponsors, fewer at sponsors of that job

![Open roles by sponsorship signal](../figures/insight_2_open_roles.png)

Of 8,214 open postings in the US (or with no stated place), 99% (8,099) are at employers with certified H-1B LCAs in FY2025–FY2026. That is partly selection: many of the boards we poll were picked from a coverage check of the top 300 sponsors. The more useful signal is occupation-specific: only 39% (3,208) are at employers with ten or more certified LCAs for the posting's own occupation, and 180 postings say outright that the employer will not sponsor. Half of Stripe's and Databricks' postings are outside the US (Stripe 370 of 742), which is why the app filters by location.

### 9.3 The same job pays very differently by city

![Median H-1B wage for Software Developers by city](../figures/insight_3_cities.png)

For Software Developers (SOC 15-1252), the occupation with the most H-1B filings, the median certified wage is $197,101 in San Francisco and $114,754 in Irving, Texas, 72% more. Because wage levels are set against local prevailing wages, the same offer can be a higher level, and so more lottery entries, in a lower-wage area.

## 10. Validation

**Reconciliation with DOL.** FY2026 matches DOL's Selected Statistics exactly on determinations (553,859), certified (517,856), denied (2,967) and withdrawn (33,036), and on every quarter. FY2025 matches exactly except Q1 (+1,733 certified, 1.6%, a DOL timing gap kept as a warning). Employer spot checks against DOL's top-10 table: Apple FY2026 18,253 positions and Databricks FY2026 16,400 match exactly.

**Automated checks.** 109 checks run after every warehouse build: row counts per file, duplicate keys, nulls, foreign keys, wage sanity, file-to-table counts and the DOL reconciliation. On 2026-12-08: 105 pass, 4 warn (the FY2025 Q1 gap at four levels), 0 fail. Any failure makes the build exit with an error.

**End-to-end trace.** Three employers were traced through every stage:

| Employer | Bronze rows | Cloud SQL cases | Snowflake cases | App: certified H-1B | Open postings (Snowflake = app) |
|---|---|---|---|---|---|
| Stripe | 624 | 619 | 619 | 569 | 742 (372 US + 370 abroad) |
| Databricks | 1,056 | 1,051 | 1,051 | 1,028 | 838 (430 US + 408 abroad) |
| Cognizant | 18,190 | 18,203 | 18,203 | 18,113 | no polled board |

Every gap has a rule: other legal entities caught by the name pattern (Stripe), cases repeated across quarterly files (Databricks), a second entity added by the crosswalk (Cognizant), and the app's filter to certified H-1B. Team-wide, 12,601 open postings equal the Cloud SQL `job_posting` sync. Details: `docs/trace_3_employers.md`, `docs/dq_summary.md`.

**Tests and CI.** 57 unit tests pass for ingestion, the crosswalk, the Cloud SQL and Snowflake loaders, the location parser and the MCP server; the PySpark cleaning tests additionally need Spark and Java 17 (`batch/README.md`). GitHub Actions (`.github/workflows/ci.yml`) runs the tests, a lint for syntax errors and undefined names, and a secrets check on every push and pull request, with no cloud credentials. `scripts/make_submission_zip.py` repeats the secrets check (including every secret value in the local `.env`) before it zips the tracked files for submission.

## 11. Limitations and future work

- **A snapshot for now, not a live feed.** The posting stream stopped on 2026-12-08 when Databricks Free Edition disabled job runs in the workspace, so open postings are as of 00:45 Pacific time that day. 1.9 days of events show churn but are too short for trends.
- **Job-board coverage of big sponsors is low.** Only 9 of the top 100 sponsors use a public Greenhouse or Lever board; Amazon, Google, Microsoft and the outsourcing firms do not. Adding Workday and company career sites would raise coverage most.
- **USCIS data lags.** The Data Hub publishes only up to FY2023, two years behind the LCA data.
- **Approximate mappings.** Title-to-SOC rules cover 71% of postings, and the location classifier leaves 694 postings unclear ("Hybrid", "Distributed").
- **Smaller employers** outside the hand-checked top 100 rely on normalized names, so some spellings remain separate.
- **LCA is not a hire.** Certified LCAs show intent to sponsor, not approved petitions; the USCIS approval rate partly fills this gap.
- **Operations.** Restarting the stream needs a Databricks workspace that allows job runs (steps in `ingestion/README.md`); a warehouse rebuild empties `MART` tables for about a minute.
- **Next steps:** pay ranges parsed from the Greenhouse posting text, which the raw JSON already holds; a lottery calculator (offered wage + SOC + area → wage level → entries) using the OFLC wage table already in the warehouse; FY2020–FY2024 LCA history; fuzzy employer matching beyond the top 100.

## 12. Team contributions

| Member | Stage | Main contributions |
|---|---|---|
| Xinyao Huang | 1. Ingestion and streaming | GCP project and bucket, downloads and bronze conversion, coverage check and target list, job-board poller, Structured Streaming events, Cloud SQL posting sync, data-source and posting EDA, runbook |
| Tingting Wang | 2. Operational store and batch | PySpark cleaning to silver, employer crosswalk tools and hand-checked crosswalk, Cloud SQL schema, provisioning and loader, raw-file EDA and ER diagram |
| Junyisun Cai | 3. Warehouse and data quality | Snowflake setup and access, STAGING → MART star schema, serving views, DOL reconciliation, 109 DQ checks, DQ summary, warehouse performance and history notes |
| Hao Kang | 4. Analytics and serving | Streamlit app, MCP server, shared query layer, location classifier, insight charts, report and slides, repo administration |

## Appendix: AI use

All four of us used Claude Code as a coding and writing assistant: it wrote most first drafts of the code, SQL and documents (74 of 120 commits carry its co-author line). The architecture, the sources, the crosswalk rules and every published number were decided or checked by us. Each number in this report was re-queried from Snowflake or reconciled against DOL's published counts, and every change went through the tests, CI and, for shared files, a teammate's review. Review and testing caught several AI mistakes, among them a state filter that missed multi-location postings, a zero shown where the state was unknown, and a non-repeatable `MODE()` tie. No data was generated by AI and no credentials were shared with it. Details by stage: `docs/AI_USE.md`.

## Appendix: how to run

```
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                      # fill in credentials; never commit .env
python snowflake/warehouse.py all         # load, build and check the warehouse
streamlit run app/Home.py                 # the app
python mcp_server/server.py               # MCP server (Claude Desktop starts it for you)
python app/make_insight_charts.py         # regenerate the charts
```

Each stage's runbook: `ingestion/README.md`, `batch/README.md`, `sql/cloudsql/README.md`, `snowflake/README.md`, `app/README.md`, `mcp_server/README.md`. Team decisions and their reasons: `docs/DECISIONS.md`.
