# Trace of 3 employers (issue #20)

Goal: the same employer gives matching numbers at every stage. Stage 1 columns are filled by running
`databricks/trace_employers.py`. The other stages fill their own column and open an issue for any mismatch.

Employers: **Stripe**, **Databricks** (both have a polled job board), **Cognizant Technology Solutions** (large consulting firm, no board).
Name pattern used everywhere (on upper-cased `EMPLOYER_NAME`): `^STRIPE\b`, `^DATABRICKS\b`, `^COGNIZANT TECHNOLOGY SOLUTIONS\b`.

## LCA filings, FY2025 Q1 - FY2026 Q4 (8 quarters)
| Employer | Raw xlsx (Stage 1) | Bronze (Stage 1) | Cloud SQL (Tingting) | Snowflake FACT_LCA (Sun) | App (Hao) | Match? |
|---|---|---|---|---|---|---|
| Stripe | not run | 624 | 619 | | | |
| Databricks | not run | 1,056 | 1,051 | | | |
| Cognizant | not run | 18,190 | 18,203 | | | |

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

Raw xlsx column was not run (`CHECK_RAW = False`). Bronze is a straight conversion of raw, and the 8 quarterly totals match DOL Selected Statistics.

## Job events (Stage 1 -> Snowflake / app)
| Employer | OPENED | CLOSED | CHANGED | Open now (state) | Snowflake events (Sun) | App shows (Hao) | Match? |
|---|---|---|---|---|---|---|---|
| Stripe | 750 | 0 | 0 | 750 | | | |
| Databricks | 847 | 1 | 0 | 846 | | | |
| Cognizant | n/a (no board) | | | | | | |

## Known reasons numbers can legitimately differ
- Silver/Cloud SQL may drop or merge rows (cleaning, crosswalk): list the rule that explains each gap.
- Name variants ("STRIPE, INC." vs "Stripe, LLC"): the crosswalk should merge them; raw and bronze never do.
- FY2025 Q1 has 97 columns instead of 98; this does not change row counts.
- Open postings in state = OPENED - CLOSED only while no job id is reopened (Stripe 750 - 0 = 750; Databricks 847 - 1 = 846).
- Team-wide event totals: 12,629 OPENED / 2 CLOSED / 3 CHANGED = 12,634, which Snowflake has confirmed (loaded 12,634).

## Mismatches found
(none yet; add issue links here)
