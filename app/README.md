# Stage 4: Streamlit app

**Owner:** Hao Kang. Issues #9, #18.

Reads only the Snowflake serving layer (`WHO_SPONSORS.MART`) with the read-only role `WHO_SPONSORS_RO`.
All SQL lives in [`queries.py`](queries.py), which the [MCP server](../mcp_server/README.md) imports too, so the app and Claude always give the same numbers.

## Run it

```bash
source .venv/bin/activate          # pip install -r requirements.txt
streamlit run app/Home.py
```

`.env` needs `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_PRIVATE_KEY_FILE` (or `SNOWFLAKE_PASSWORD`), `SNOWFLAKE_ROLE=WHO_SPONSORS_RO`, `SNOWFLAKE_WAREHOUSE`, `SNOWFLAKE_DATABASE`. Ask Junyisun for a read-only user.
Query results are cached for 15 minutes (the streaming job's interval). **Refresh data** in the sidebar clears the cache.

## Performance

Measured on 2026-12-09 on the XS warehouse with Snowflake's result cache turned off (`USE_CACHED_RESULT = FALSE`), two runs each. These are cold numbers: inside the app, Streamlit's 15-minute cache makes a repeat view instant.

| Query in `queries.py` | Used by | Time |
|---|---|---|
| First connection (key-pair login) and `SELECT 1` | everything, once per process | 0.8 s |
| `overview()` | Home, MCP `data_status` | 1.6–1.9 s (was 11.5–12.2 s) |
| `employer_profile("stripe")` | Employer Profile, MCP `employer_profile` | 0.7–1.2 s |
| `open_roles()` (first 500) | Open Roles | 2.4–5.6 s |
| `open_roles("data scientist", state="IL")` | Open Roles, MCP `list_open_roles` | 2.6–2.7 s |
| `sponsors_for_role("15-2051", "IL", "CHICAGO")` | Who Sponsors This Role, MCP `who_sponsors_role` | 1.2–1.6 s |
| `role_place_summary("15-2051", "IL", "CHICAGO")` | Who Sponsors This Role | 0.2–0.3 s |
| `open_roles_by_signal()` | Home | 0.9–1.0 s |
| `dq_checks()` | Data Quality | 0.1–0.2 s |
| MCP `data_status` (whole tool) | Claude | 1.7–3.1 s (was 22 s) |

What keeps it fast:
- **One connection per process.** Key-pair login takes most of the first second, so `queries.py` opens it once and reuses it.
- **Scan each source once.** `overview()` used to run six subqueries that each recomputed the postings view, which joins `FACT_LCA`; it now reads the view once and each fact table once. Same 13 numbers, 12 s to under 2 s.
- **Light queries skip the heavy joins.** Counts and charts read `_SCOPED` (the view plus the location columns). Only the row listings read `OPEN_ROLES`, which joins certified H-1B LCAs again to recompute the same-state count, and that join is limited to the 54 employers that have job boards.
- **Small answers for Claude.** `list_open_roles` returns 25 rows by default and, when it hits the limit, the total and a count per employer instead of every row.
- **Cache for the streaming interval.** Results are cached for 15 minutes, the interval at which new postings arrive, so a cached answer is never older than the data behind it.

Not done, on purpose: clustering keys. `FACT_LCA` has 1.1 million rows and the heaviest LCA query takes about a second on an XS warehouse, so clustering would add cost without a visible gain.

## Pages

| Page | Question it answers | Reads |
|---|---|---|
| Home | How many live roles are at employers with H-1B history? | `V_OPEN_ROLES_WITH_HISTORY`, `V_EMPLOYER_SPONSOR_PROFILE`, `V_DQ_CHECKS_LATEST` |
| Employer Profile | Has this employer sponsored, how many, at what wage level, with what USCIS approval rate? What is open there now? | `V_EMPLOYER_SPONSOR_PROFILE`, `FACT_LCA`, `V_OPEN_ROLES_WITH_HISTORY` |
| Open Roles | Which open roles are at employers that sponsored this kind of job? | `V_OPEN_ROLES_WITH_HISTORY` |
| Who Sponsors This Role | Who files H-1B LCAs for this occupation in this city, and at what wage? | `FACT_LCA`, `DIM_OCCUPATION`, `DIM_GEO`, `DIM_EMPLOYER` |
| Data Quality | Do our numbers match DOL's? Did every pipeline check pass? | `V_DQ_RECONCILIATION`, `V_DQ_CHECKS_LATEST` |

The employer page takes URL parameters, e.g. `?employer=stripe`, so a demo can link straight to an employer.

## Definitions shown in the app

- **Sponsorship history** = certified H-1B LCAs (Certified or Certified - Withdrawn), DOL FY2025–FY2026.
- **Signal** (from the warehouse view): STRONG = 10+ certified LCAs at that employer for the posting's SOC; SOME = any for that SOC, or 10+ overall; WEAK = any H-1B LCA; NONE = none; SAYS_NO_SPONSORSHIP = the posting text says so.
- **Lottery entries**: under wage-weighted selection, Level I = 1 entry … Level IV = 4.
- **USCIS approval rate** = initial approvals / (approvals + denials), FY2021–FY2023, the latest USCIS has published.
