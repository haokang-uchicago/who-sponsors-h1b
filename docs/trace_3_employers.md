# Trace of 3 employers (issue #20)

Goal: the same employer gives matching numbers at every stage. Stage 1 columns are filled by running
`databricks/trace_employers.py`. The other stages fill their own column and open an issue for any mismatch.

Employers: **Stripe**, **Databricks** (both have a polled job board), **Cognizant Technology Solutions** (large consulting firm, no board).
Name pattern used everywhere (on upper-cased `EMPLOYER_NAME`): `^STRIPE\b`, `^DATABRICKS\b`, `^COGNIZANT TECHNOLOGY SOLUTIONS\b`.

## LCA filings, FY2025 Q1 - FY2026 Q4 (8 quarters)
| Employer | Raw xlsx (Stage 1) | Bronze (Stage 1) | Cloud SQL (Tingting) | Snowflake FACT_LCA (Sun) | App (Hao) | Match? |
|---|---|---|---|---|---|---|
| Stripe | | | | | | |
| Databricks | | | | | | |
| Cognizant | | | | | | |

## Job events (Stage 1 -> Snowflake / app)
| Employer | OPENED | CLOSED | CHANGED | Open now (state) | Snowflake events (Sun) | App shows (Hao) | Match? |
|---|---|---|---|---|---|---|---|
| Stripe | | | | | | | |
| Databricks | | | | | | | |
| Cognizant | n/a (no board) | | | | | | |

## Known reasons numbers can legitimately differ
- Silver/Cloud SQL may drop or merge rows (cleaning, crosswalk): list the rule that explains each gap.
- Name variants ("STRIPE, INC." vs "Stripe, LLC"): the crosswalk should merge them; raw and bronze never do.
- FY2025 Q1 has 97 columns instead of 98; this does not change row counts.
- Open postings in state = OPENED - CLOSED only while no job id is reopened.

## Mismatches found
(none yet; add issue links here)
