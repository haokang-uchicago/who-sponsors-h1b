# Trace of 3 employers (issue #20)

Goal: the same employer gives matching numbers at every stage. Stage 1 columns are filled by running
`databricks/trace_employers.py`. The other stages fill their own column and open an issue for any mismatch.

Employers: **Stripe**, **Databricks** (both have a polled job board), **Cognizant Technology Solutions** (large consulting firm, no board).
Name pattern used everywhere (on upper-cased `EMPLOYER_NAME`): `^STRIPE\b`, `^DATABRICKS\b`, `^COGNIZANT TECHNOLOGY SOLUTIONS\b`.

## LCA filings, FY2025 Q1 - FY2026 Q4 (8 quarters)
| Employer | Raw xlsx (Stage 1) | Bronze (Stage 1) | Cloud SQL (Tingting) | Snowflake FACT_LCA (Sun) | App (Hao) | Match? |
|---|---|---|---|---|---|---|
| Stripe | not run | 624 | 619 | 619 | 569 certified H-1B | ✅ |
| Databricks | not run | 1,056 | 1,051 | 1,051 | 1,028 certified H-1B | ✅ |
| Cognizant | not run | 18,190 | 18,203 | 18,203 | 18,113 certified H-1B | ✅ |

Bronze total, all employers: 1,150,411 rows (equals the sum of the 8 quarters in `docs/ingestion_log.md`).

Bronze per quarter (Stage 1, from `databricks/trace_employers.py`; FY2026 Q4 is bronze_total minus the other seven quarters):

| Employer | FY25 Q1 | FY25 Q2 | FY25 Q3 | FY25 Q4 | FY26 Q1 | FY26 Q2 | FY26 Q3 | FY26 Q4 |
|---|---|---|---|---|---|---|---|---|
| Stripe | 67 | 40 | 125 | 60 | 43 | 42 | 184 | 63 |
| Databricks | 78 | 82 | 160 | 68 | 70 | 105 | 280 | 213 |
| Cognizant | 2,086 | 2,073 | 4,475 | 2,506 | 1,424 | 1,998 | 2,357 | 1,271 |

Name spellings found in bronze (the crosswalk has to merge these):
- Stripe: `Stripe, Inc.` 337, `Stripe, LLC` 282, `Stripe MALPB` 3, `Stripe Payments Company` 2
- Databricks: `Databricks, Inc.` 1,050 and a second variant of the same name 6 (probably a stray space or character)
- Cognizant: `COGNIZANT TECHNOLOGY SOLUTIONS US CORP` 18,190 (one spelling; other Cognizant entities are not matched by this pattern)

Cloud SQL column (Stage 2): `SELECT employer_id, COUNT(*) FROM lca_filing WHERE employer_id IN ('stripe', 'databricks', 'cognizant') GROUP BY employer_id`. These counts come from MySQL 8.0 with `sql/cloudsql/01_schema.sql` and the full silver output, loaded with `batch/load_cloudsql.py`. Re-checked on the Cloud SQL instance `who-sponsors-mysql` on 2026-12-08: same counts. Bronze -> Cloud SQL:
- Stripe 624 -> 619: all 624 are distinct cases. 5 are filed by other legal entities that the regex catches but that are separate employers in our data: `Stripe MALPB` 3 (FEIN 39-4871956) and `Stripe Payments Company` 2 (FEIN 80-0948598). `Stripe, Inc.` and `Stripe, LLC` share FEIN 27-0465600 and are merged.
- Databricks 1,056 -> 1,051: 1,056 rows are 1,051 distinct cases. The 5 duplicates are cases that appear in more than one quarterly file; Cloud SQL keeps one row per case, from the latest file.
- Cognizant 18,190 -> 18,203: 18,190 rows are 18,189 distinct cases (1 duplicate). The crosswalk adds 14 cases filed by `Cognizant Mobility, Inc.` (FEIN 26-0891562), which the regex does not catch.

Snowflake column (Stage 3): `SELECT e.employer_id, COUNT(*) FROM MART.FACT_LCA f JOIN MART.DIM_EMPLOYER e USING (employer_key) WHERE e.employer_id IN ('stripe', 'databricks', 'cognizant') GROUP BY 1`. Checked on 2026-12-08 after a full rebuild with the merged crosswalk (613 rows). **Equal to Cloud SQL for all 3 employers**, and `COUNT(DISTINCT case_number)` gives the same numbers (one row per case). The same gaps to bronze, seen in Snowflake:
- Stripe: the bronze regex on `EMPLOYER_NAME_RAW` in `FACT_LCA` gives 624. 5 of those sit under their own ids, `stripe malpb` (3) and `stripe payments` (2).
- Databricks: the regex gives 1,051 in Snowflake (bronze has 1,056 rows, 5 of them repeat cases). `Databricks, Inc.` 1,045 and `Databricks, Inc. ` (trailing space) 6 share FEIN 46-2972184 and resolve to `databricks`.
- Cognizant: the regex gives 18,189 (bronze has 18,190 rows, 1 repeat). `cognizant` adds the 14 `Cognizant Mobility, Inc.` cases from the crosswalk. Other Cognizant entities stay separate: `cognizant trizetto software` 55 and `cognizant worldwide` 23.

For the App column: `V_EMPLOYER_SPONSOR_PROFILE.LCA_CERTIFIED_TOTAL` counts only certified H-1B cases, so it is lower than the numbers above: Stripe 569, Databricks 1,028, Cognizant 18,113. All cases, by visa class and status: Stripe 573 H-1B (569 certified), Databricks 1,031 (1,028), Cognizant 18,162 (18,113). The rest are E-3 / H-1B1 cases.

App column (Stage 4), checked on 2026-12-08 on the Employer Profile page (`?employer=stripe`, `databricks`, `cognizant`), metric **Certified H-1B LCAs**: Stripe 569, Databricks 1,028, Cognizant 18,113, **equal to the Snowflake certified H-1B counts above**. The quarterly chart on the same page sums to the same totals (Stripe FY2025 271 + FY2026 298; Databricks 380 + 648; Cognizant 11,073 + 7,040). The step from 619 / 1,051 / 18,203 is only the filter: `FACT_LCA` total → H-1B (573 / 1,031 / 18,162) → certified H-1B (569 / 1,028 / 18,113).

Raw xlsx column was not run (`CHECK_RAW = False`). Bronze is a straight conversion of raw, and the 8 quarterly totals match DOL Selected Statistics.

## Job events (Stage 1 -> Snowflake / app)
| Employer | OPENED | CLOSED | CHANGED | Open now (state) | Snowflake events (Sun) | App shows (Hao) | Match? |
|---|---|---|---|---|---|---|---|
| Stripe | 750 | 0 | 0 | 750 | 750 / 0 / 0 | see below | ✅ |
| Databricks | 847 | 1 | 0 | 846 | 847 / 1 / 0 | see below | ✅ |
| Cognizant | n/a (no board) | | | | | "no polled job board" | ✅ |

Snowflake column (Stage 3), shown as OPENED / CLOSED / CHANGED from `MART.FACT_JOB_POSTING_EVENT`, cut at the Stage 1 snapshot (`polled_at <= 2026-12-06 03:30:13 -08:00`). At that cut-off the team-wide totals are 12,629 / 2 / 3, the same as Stage 1, so **both employers match**.

The events keep coming, so the numbers above are a snapshot. After the refresh on 2026-12-08 (last poll 2026-12-08 00:45 -08:00), Snowflake has 18,714 events in total (12,908 / 307 / 5,499):

| Employer | OPENED | CLOSED | CHANGED | Distinct job ids | Open now (`V_OPEN_ROLES_WITH_HISTORY`) | App shows (Hao) | Match? |
|---|---|---|---|---|---|---|---|
| Stripe | 763 | 21 | 7 | 761 | 742 | 742 | ✅ |
| Databricks | 854 | 16 | 20 | 853 | 838 | 838 | ✅ |

Open now = OPENED - CLOSED here (Stripe 763 - 21 = 742; Databricks 854 - 16 = 838). Some job ids were opened twice because they closed and reopened (Stripe 2, Databricks 1). Check the App column against this view on the same day, because the numbers move every 15 minutes.

App column (Stage 4), checked on 2026-12-08 against the same refresh: the Employer Profile page shows "742 open postings" for Stripe and "838 open postings" for Databricks, one row per job id. The app reads the live view, so it cannot show the 2026-12-06 snapshot; it matches the refreshed numbers instead. Cognizant has no polled board, and the app says so instead of listing roles. Team-wide, the app shows 12,601 open roles, the same as the Cloud SQL `job_posting` sync (12,601 rows = streaming state, `docs/ingestion_log.md`).

Update 2026-12-09: the boards are global, and many postings are outside the US, where H-1B does not apply. The app and the MCP server now classify each posting's location text as US, OUTSIDE_US or UNCLEAR (`app/queries.py`, `LOCATION_SCOPE_SQL`) and hide OUTSIDE_US by default. The totals still match: Stripe 742 = 372 shown (US or no stated place) + 370 only outside the US; Databricks 838 = 430 + 408; team-wide 12,601 = 8,214 + 4,387.

## Known reasons numbers can legitimately differ
- Silver/Cloud SQL may drop or merge rows (cleaning, crosswalk): list the rule that explains each gap.
- Name variants ("STRIPE, INC." vs "Stripe, LLC"): the crosswalk should merge them; raw and bronze never do.
- FY2025 Q1 has 97 columns instead of 98; this does not change row counts.
- Open postings in state = OPENED - CLOSED only while no job id is reopened (Stripe 750 - 0 = 750; Databricks 847 - 1 = 846).
- Team-wide event totals: 12,629 OPENED / 2 CLOSED / 3 CHANGED = 12,634, which Snowflake has confirmed (loaded 12,634).

## Mismatches found
None. All 3 employers match at every stage, once each gap above is explained by its rule (2026-12-08).
