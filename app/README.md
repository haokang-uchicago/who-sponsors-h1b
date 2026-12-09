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
