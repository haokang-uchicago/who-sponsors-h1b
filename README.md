# Who Sponsors?

[![CI](https://github.com/haokang-uchicago/who-sponsors-h1b/actions/workflows/ci.yml/badge.svg)](https://github.com/haokang-uchicago/who-sponsors-h1b/actions/workflows/ci.yml)

**A cloud data pipeline that tells international job seekers which open roles are at employers that have actually sponsored H-1B visas for that kind of job, at what wage level, and with what approval record. Four public sources go through GCS, Databricks, Cloud SQL and Snowflake into a Streamlit app and an MCP server that Claude can query.**

> "Which open roles, right now, are at employers that have actually sponsored H-1B for this kind of job, at what wage level, and with what approval record?"

Job postings rarely say whether an employer sponsors. The government data that does (every Labor Condition Application an employer files) is public, but it is spread over quarterly spreadsheets, filed under hundreds of thousands of employer name spellings, and never linked to job postings. This project links them.

Final project for Cloud-Native Data Engineering (ADSP 31011), University of Chicago, Autumn 2026.
**Team:** Xinyao Huang · Tingting Wang · Junyisun Cai · Hao Kang

**Deliverables:** [final report (PDF)](docs/report/final_report.pdf) · [slides](docs/slides/who_sponsors_final.pptx) · [insight charts](docs/figures/README.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/numbers-dark.png">
  <img alt="1.14M LCA cases FY2025-26; 146K employers from 200K raw names; 12,601 open postings, 8,214 in the US; 99% of US postings at H-1B filers, 39% with a strong record for that job; 105 of 109 data checks pass" src="docs/readme/numbers-light.png" width="100%">
</picture>

## The idea in one picture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/overview-dark.png">
  <img alt="Four sources (DOL LCA, USCIS Employer Data Hub, OFLC wages, Greenhouse and Lever job boards) flow through four stages, one per team member: ingest and stream on GCS and Databricks, clean and match with PySpark into Cloud SQL, a Snowflake star schema with 109 checks, and a serving layer that feeds a Streamlit app and an MCP server for Claude" src="docs/readme/overview-light.png" width="100%">
</picture>

- **Every stage hands off through a written contract.** Table schemas and GCS paths are fixed in [docs/data_contracts.md](docs/data_contracts.md), so the four stages were built in parallel against sample data and switched to real data together.
- **One employer, one id.** DOL, USCIS and the job boards share no key, and Amazon alone files under 55 names. A crosswalk and a bridge table resolve 200,373 raw names to 146,045 employer ids, so an employer's filings, approvals and open roles all join.
- **Numbers that reconcile.** Our LCA counts match DOL's published statistics for every quarter of FY2026, and 109 checks run after every warehouse build ([DQ summary](docs/dq_summary.md)). Three employers are traced by hand from raw file to app ([trace](docs/trace_3_employers.md)).
- **One read-only query layer.** The app and the MCP server share the same SQL in [`app/queries.py`](app/queries.py) and connect as a read-only Snowflake role.

## How a question gets answered

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/answer-dark.png">
  <img alt="A job seeker asks whether Stripe is a good bet for H-1B as a backend engineer. Claude calls find_employer, employer_profile and list_open_roles; each runs one parameterized query on the Snowflake serving views. Results: 569 certified LCAs, 40% at wage Level IV, 2.86 lottery entries per LCA, 96 of 96 first petitions approved, 4 open US backend roles, all STRONG" src="docs/readme/answer-light.png" width="100%">
</picture>

The MCP server ([`mcp_server/`](mcp_server/)) gives Claude five bounded, read-only tools instead of free-form SQL. Each tool returns the fiscal years behind its numbers, and the server's instructions tell Claude that an LCA is a filing, not a hire.

## The app

| Open roles with sponsorship history | Employer profile |
|---|---|
| <img src="docs/readme/app-open-roles.png" alt="Open Roles page: 7,873 matching US roles at 53 employers, each with a sponsorship signal, the employer's certified LCAs for the same occupation, the median H-1B wage and the Level III-IV share"> | <img src="docs/readme/app-employer-profile.png" alt="Employer Profile for Stripe: 569 certified H-1B LCAs, 182 for new employment, median offered wage $163,550 (5% above prevailing), 2.86 average lottery entries, 100% USCIS initial approval rate, and LCAs by quarter and wage level"> |
| **Home** | **Who sponsors this role** |
| <img src="docs/readme/app-home.png" alt="Home page: 8,214 open US roles tracked, 1,085,171 certified H-1B LCAs, 90,400 employers that sponsored, open roles by sponsorship signal and the polled employers"> | <img src="docs/readme/app-who-sponsors-role.png" alt="Who Sponsors This Role for data scientists in California: 12,703 certified LCAs from 3,015 employers, median wage $164,403, 41% at Level III-IV, top sponsors Google, Walmart, Meta and Amazon"> |

A fifth page, **Data Quality**, shows our counts next to DOL's published statistics and the result of every pipeline check. Run it with `streamlit run app/Home.py` ([app README](app/README.md)).

## What we found

| | |
|---|---|
| <img src="docs/figures/insight_2_open_roles.png" alt="Open US roles by sponsorship signal" width="460"> | **99% of open US postings are at employers with H-1B filings, but only 39% are at employers with 10+ certified LCAs for that same job.** "This company sponsors" is not the same as "this company sponsors this role." |
| <img src="docs/figures/insight_1_wage_levels.png" alt="Wage-level mix of the 15 largest sponsors" width="460"> | **The wage-weighted lottery favors some sponsors.** Since FY2027 a Level IV wage gets four lottery entries and a Level I wage one. Among the 15 largest sponsors, the average ranges from 2.16 entries (Amazon) to 3.44 (NVIDIA). |
| <img src="docs/figures/insight_3_cities.png" alt="Median H-1B wage for Software Developers by city" width="460"> | **Location moves pay as much as the employer does.** For Software Developers, the median certified H-1B wage is 72% higher in San Francisco ($197,101) than in Irving, Texas ($114,754). |

Only 9 of the top 100 H-1B sponsors post jobs on a public Greenhouse or Lever board, so job-board coverage of the biggest sponsors is low. We measured it and report it as a finding.

## Data sources

| Source | What it gives us | How we get it | Volume |
|---|---|---|---|
| [DOL LCA disclosure data](https://www.dol.gov/agencies/eta/foreign-labor/performance) | Every H-1B wage filing: employer, occupation (SOC), worksite, offered and prevailing wage, wage level | Quarterly Excel files from DOL; public domain | 8 files, 1,150,411 rows, FY2025–FY2026 |
| [USCIS H-1B Employer Data Hub](https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub) | Approvals and denials per employer | Annual CSV files; public domain | 154,121 rows, FY2021–FY2023 (latest published) |
| [OFLC prevailing wages](https://flag.dol.gov/wage-data/wage-data-downloads) | Wage level thresholds per occupation and area | Annual CSV; public domain | 449,440 rows, wage year 2025–26 |
| Greenhouse and Lever job boards | Open postings at 55 employers | Public job-board APIs, no key; a poller on a GCE VM every 15 minutes | 18,714 posting events |

Each stage profiled its data before designing around it: [ingestion EDA](ingestion/EDA.md), [batch EDA](batch/EDA.md), [warehouse EDA](snowflake/EDA.md). The posting stream ran from 2026-12-06 until 2026-12-08, when Databricks Free Edition stopped allowing job runs; the app, MCP server and report use that snapshot.

## What's in here

| Stage | Owner | Folder | What it does |
|---|---|---|---|
| 1 · Ingest + stream | Xinyao Huang | [`ingestion/`](ingestion/), [`databricks/`](databricks/) | Download the government files to GCS and convert them to parquet; poll the job boards; Spark Structured Streaming turns each poll into OPENED / CHANGED / CLOSED events |
| 2 · Clean + match | Tingting Wang | [`batch/`](batch/), [`sql/cloudsql/`](sql/cloudsql/) | PySpark cleaning (annual wage, wage level, SOC, worksite); the employer crosswalk; an 8-table Cloud SQL (MySQL) operational store |
| 3 · Warehouse + DQ | Junyisun Cai | [`snowflake/`](snowflake/) | Snowflake staging and a star schema (3 facts, 5 dimensions), serving views, 109 data quality checks and the DOL reconciliation |
| 4 · Serve | Hao Kang | [`app/`](app/), [`mcp_server/`](mcp_server/) | The shared query layer, the Streamlit app, the MCP server, the insight charts, the report and slides |
| Docs | everyone | [`docs/`](docs/) | [Report](docs/report/final_report.pdf), [work plan](docs/PLAN.md), [decision log](docs/DECISIONS.md), [data contracts](docs/data_contracts.md), [DQ summary](docs/dq_summary.md), [three-employer trace](docs/trace_3_employers.md) |

Each stage folder has its own README with a runbook. The approved proposal is in [`proposal/`](proposal/).

## Things that were not obvious

- **13,233 LCA cases appear in two quarterly files.** A case can be published again in a later quarter, so every count is per `CASE_NUMBER`, keeping the row from the latest file.
- **DOL renames columns between files.** FY2025 Q1 calls a column `H-1B_DEPENDENT`; later files call it `H_1B_DEPENDENT`. Bronze is read with `mergeSchema` and both names are accepted.
- **Amazon files under 55 names and 16 FEINs.** `normalize()` alone cannot merge pairs like "Cognizant … US Corp" and "… U.S. Corporation", so the crosswalk is checked by hand for the top 100 sponsors and every match records its method.
- **A third of the postings are outside the US.** 4,387 of 12,601 open postings are only abroad, so the app and MCP leave them out by default, and a posting matches a state if any of its listed locations is in that state.
- **Rebuilds were not repeatable at first.** `MODE()` picks arbitrarily among ties, so about 1,700 small employers changed display name between builds. Breaking ties explicitly made two builds hash-identical.
- **Free tiers end.** Databricks Free Edition stopped allowing job runs on 2026-12-08, which froze the stream. The design (scheduled `availableNow` micro-batches) restarts unchanged in a workspace that allows jobs.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in credentials; never commit .env
```

Then, in order: [ingestion](ingestion/README.md) (downloads, poller, streaming job), [batch](batch/README.md) (cleaning, crosswalk, Cloud SQL), [warehouse](snowflake/README.md) (`python snowflake/warehouse.py all`), and the [app](app/README.md) and [MCP server](mcp_server/README.md).

Checks (GitHub Actions runs the same three on every push and pull request, see [`.github/workflows/ci.yml`](.github/workflows/ci.yml)):

```bash
python -m pytest -q ingestion/tests batch/tests/test_crosswalk.py batch/tests/test_load_cloudsql.py snowflake/tests mcp_server/tests
ruff check --select E9,F63,F7,F82 --config "builtins = ['spark', 'dbutils', 'display']" .
python scripts/make_submission_zip.py --check-only   # secrets check; without the flag it also writes the submission zip to dist/
```

## How we worked

**Timeline:** proposal submitted 2026-10-27; built in December 2026 in five phases ending in submission on 2026-12-11 ([work plan](docs/PLAN.md)). Every decision and its reason is dated in the [decision log](docs/DECISIONS.md).

- One personal branch per person; owners merge their own folders, and shared files need one review ([CONTRIBUTING.md](CONTRIBUTING.md)).
- No data or credentials in git: data lives in GCS, secrets in `.env`, and the secrets check runs in CI.
- Changes to [docs/data_contracts.md](docs/data_contracts.md) are announced to the team first.
- We used Claude Code throughout; [docs/AI_USE.md](docs/AI_USE.md) says what it did, how we checked it, and where it was wrong.
