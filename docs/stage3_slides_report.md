# Stage 3: Warehouse and data quality (Junyisun Cai)

Draft text for the slides (3 slides) and the report section. Numbers come from `docs/dq_summary.md` and the Snowflake run of 2026-12-08
(DQ: 109 checks, 105 pass, 4 warn, 0 fail).

## Slide 1: What I built
- **Goal:** one trusted copy of the data that the app and the MCP server can query directly, with numbers we can defend.
- **Snowflake, three layers:**
  - `STAGING`: bronze/silver from GCS loaded as plain strings, nothing lost. `LOAD_AUDIT` records the row count of every file.
  - `MART` star schema: 3 facts (`FACT_LCA` one row per case, `FACT_USCIS_OUTCOME` employer × FY × state, `FACT_JOB_POSTING_EVENT` one row per streaming event) and 5 dimensions (employer, occupation/SOC, geography, date, wage level).
  - 3 serving views: `V_EMPLOYER_SPONSOR_PROFILE` (employer page), `V_OPEN_ROLES_WITH_HISTORY` (each open job with its employer's H-1B record and a sponsorship signal), `V_DQ_RECONCILIATION` (our counts vs DOL's).
- **One command:** `python snowflake/warehouse.py all` loads, builds and checks. Postings load incrementally (only new part files).
- **Access:** key-pair auth only. A read-write role for the build and a read-only service user (`WS_APP`) for the app and MCP server. Future grants keep the app working after every rebuild.

Speaker notes: the warehouse is where three sources (DOL, USCIS, live postings) meet on one employer id.

## Slide 2: What was hard and how I solved it
| Problem | Fix |
|---|---|
| Our certified/withdrawn counts were off from DOL's by thousands in every quarter | Worked out DOL's rule for `Certified - Withdrawn` from the data (same fiscal year = certified, earlier year = withdrawn); now all 8 quarters match DOL exactly except one |
| The same company appears under many names (146,045 employer ids, 39,972 with more than one spelling) | A bridge table maps every raw name to one `employer_id` (crosswalk > target list > normalized name). Tingting's 613-row crosswalk puts the top 100 sponsors at brand level (16 Amazon entities become one) |
| 13 job boards had no H-1B history because the company files under a legal name (Instacart = Maplebear Inc.) | Crosswalk maps 12 of them. GitLab really has no filings |
| One USCIS name, two companies (Lucid Motors vs Lucid Holdings, New Orleans) | Small override on the USCIS tax ID; a strict tax-ID join was rejected because typos would split 7 real employers |
| Job postings have no occupation code | Whole-word keyword rules map 71% of titles to a SOC code ("Sweden" no longer matches `swe`) |
| A case can appear in two quarterly files (13,233 cases) | `FACT_LCA` keeps the latest row: 1,150,411 rows become 1,137,178 cases |

Speaker notes: the DOL rule is the one I'd pick to talk about. Nothing in the documentation says it; the data showed it.

## Slide 3: Results, volume and data quality
- **Volume:** 1,137,178 LCA cases (FY2025–26), 128,853 USCIS outcome rows (FY2021–23, 317,890 initial approvals), 18,714 posting events and 146,045 employers in `MART`; 449,440 OFLC prevailing-wage rows loaded to `STAGING`.
- **Data quality, 109 automated checks after every build:** row counts, duplicate keys, nulls, foreign keys, wage sanity, file-to-table counts, DOL reconciliation. Result: 105 pass, 4 warn, 0 fail.
- **Matches DOL's published statistics:** FY2026 exact on every count. FY2025 exact except Q1: the file has 1,733 more certified cases than DOL's report (1.6%), a DOL timing gap kept as a warning.
- **End-to-end trace:** Stripe 619, Databricks 1,051, Cognizant 18,203 LCA cases, the same in Cloud SQL and Snowflake.
- **What the app gets:** 12,601 open roles. 98% are at employers with certified H-1B filings, and 4,956 have a `STRONG` signal (10+ certified LCAs for the same occupation). 221 postings say they won't sponsor.

Speaker notes: "0 fail" means every row we loaded is accounted for. The 4 warnings are one known DOL issue, counted at four levels (quarter and full year, certified and determinations).

## Report section (paragraph form)
The warehouse stage turns the files in the bucket into one Snowflake database that the app and the MCP server query directly. It has
three layers. `STAGING` holds the bronze LCA, USCIS and OFLC wage files, the streaming job's posting events, and the reference CSVs,
all as plain strings, so no value is lost or changed by type conversion on the way in. Every load writes the file's row count to
`LOAD_AUDIT`. `MART` is a star schema with three facts at clearly defined grains: `FACT_LCA` has one row per LCA case
(1,137,178 cases for FY2025–FY2026), `FACT_USCIS_OUTCOME` has one row per employer, fiscal year and state (FY2021–FY2023), and
`FACT_JOB_POSTING_EVENT` has one row per OPENED, CLOSED or CHANGED event. They share five dimensions: employer, occupation (SOC),
geography, date and wage level. Three serving views sit on top. `V_EMPLOYER_SPONSOR_PROFILE` summarizes each employer's
certified H-1B filings, wage levels and USCIS approval rate. `V_OPEN_ROLES_WITH_HISTORY` attaches that history to every open posting,
plus a sponsorship signal from `STRONG` to `NONE`. `V_DQ_RECONCILIATION` compares our counts with DOL's published statistics. The
whole stage runs with one command (`python snowflake/warehouse.py all`), and new posting files load incrementally. The build uses a
read-write role. The app connects as a separate read-only service user with key-pair authentication, and future grants keep its
access in place after every rebuild.

The hardest problem was making the warehouse agree with the government's own numbers. Our first reconciliation against DOL's LCA
Selected Statistics was off by thousands of cases in every quarter: certified was too high and withdrawn too low, by the same
amount. DOL's documentation does not explain this. We found the rule in the data. A `Certified - Withdrawn` case counts as
certified when it was certified in the same fiscal year as it was withdrawn, and as withdrawn when the certification came in an
earlier year. With that rule our counts match DOL exactly for every quarter of FY2026 and for three of the four quarters of
FY2025. The remaining quarter, FY2025 Q1, has 1,733 more certified cases in the disclosure file than in DOL's report (1.6%). All
of those decisions fall inside the quarter, so the most likely cause is that DOL published the statistics before the final file. We
keep this as a warning rather than adjusting the data. A related issue is that 13,233 cases appear in two quarterly files, usually
certified in one and withdrawn in a later one. `FACT_LCA` keeps the latest row for each case, while the per-quarter reconciliation
uses the raw file rows, because that is what DOL counts.

The second problem was identity: the same employer appears under many names, and the three sources do not share a key. 39,972
of the 146,045 employer ids are spelled more than one way in the filings. A bridge table maps every raw name to one `employer_id`.
It uses the batch stage's hand-checked crosswalk first, then the job-board target list, then a normalized name. The crosswalk
groups the top 100 sponsors at brand level (for example, 16 Amazon entities become one employer). It also connects job boards
to the legal names companies file under, such as Instacart to Maplebear Inc., which gave 12 of 13 such boards an H-1B history.
With it, 80% of USCIS initial approvals match a DOL employer. One USCIS name covered two unrelated companies (Lucid Motors and
Lucid Holdings), so a small override on the USCIS tax ID separates them. A strict tax-ID join was tested and rejected because
mistyped tax IDs would split real employers. Job postings carry no occupation code, so whole-word keyword rules map job titles
to SOC codes. That covers 71% of postings, and most of the unmapped ones are sales and operations roles that rarely get H-1B.

Data quality is checked automatically after every build: 109 checks cover row counts, duplicate keys, nulls, foreign keys, wage
sanity, file-to-table counts and the DOL reconciliation. Any failure makes the run exit with an error. On 2026-12-08, 105 checks passed, 4 warned
(the FY2025 Q1 gap, counted at quarter and year level), and none failed. The team traced three employers through the pipeline,
and Snowflake and Cloud SQL agree exactly: Stripe 619, Databricks 1,051 and Cognizant 18,203 LCA cases. Outliers are kept rather
than deleted: 1,792 certified offers above $1M are likely unit errors, but they are under the 0.5% threshold and the views use
medians. At the time of the run, 12,601 postings were open. 98% of them are at employers with certified H-1B filings, and 4,956 have a
`STRONG` signal (ten or more certified LCAs for the same occupation).

Limitations: USCIS data ends in FY2023, so approval rates lag the LCA data by two years. 9.2% of certified LCAs have no wage level
and are left out of the lottery-weight average. The title-to-SOC rules are approximate. Employers outside the top 100 rely on
normalized names, so some spellings of smaller employers remain separate. A rebuild empties the `MART` tables for about a minute,
so it should not run during a demo.
