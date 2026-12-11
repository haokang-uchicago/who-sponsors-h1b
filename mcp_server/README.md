# Stage 4: MCP server

**Owner:** Hao Kang. Issues #10, #19, #22.

Lets Claude answer H-1B sponsorship questions from our Snowflake warehouse. Read-only (role `WHO_SPONSORS_RO`); the SQL is shared with the app in [`app/queries.py`](../app/queries.py).

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `find_employer` | `name`, `limit` | Matching employers with `employer_id`, certified LCAs, approval rate, whether we poll their board |
| `employer_profile` | `employer_id` | LCAs by fiscal year, top occupations, wages vs prevailing, wage-level mix, USCIS approvals, open roles by signal |
| `list_open_roles` | `keyword`, `employer_id`, `state`, `min_signal`, `limit`, `include_outside_us` | Open postings as of the last poll, ranked by the employer's H-1B history for that occupation. Postings only outside the US are left out unless `include_outside_us` is true |
| `who_sponsors_role` | `role`, `state`, `city`, `limit` | Matched SOC, market totals and wage percentiles, top sponsoring employers |
| `data_status` | none | Data coverage, posting freshness, DQ results |

## Run it

```bash
source .venv/bin/activate            # pip install -r requirements.txt (works with mcp 1.x and 2.x)
python mcp_server/server.py          # stdio; normally Claude starts it for you
```

It reads the repo's `.env`, so it works from any working directory.

### Claude Desktop

Settings → Developer → Edit Config, then add (use your own absolute paths):

```json
{
  "mcpServers": {
    "who-sponsors": {
      "command": "/ABSOLUTE/PATH/who-sponsors-h1b/.venv/bin/python",
      "args": ["/ABSOLUTE/PATH/who-sponsors-h1b/mcp_server/server.py"]
    }
  }
}
```

Restart Claude Desktop, then check that **who-sponsors** shows up under the tools (hammer) icon.

## Demo prompts and expected answers

Checked on 2026-12-09 by calling the tools over stdio (`mcp` client, same as Claude Desktop), postings as of 2026-12-08 00:45 PT. Each call takes 2–3 s once connected; the first Snowflake login can take up to 2 minutes, so start Claude Desktop a few minutes before a demo.

| Prompt | Tools Claude should call | Key facts in a correct answer |
|---|---|---|
| "Which employers sponsor data scientists in Chicago, and what do they pay?" | `who_sponsors_role("data scientist", "IL", "Chicago")` | SOC 15-2051 Data Scientists; 1,656 certified H-1B LCAs from 635 employers in FY2025–26; median wage $119,558 (P25 $94,000, P75 $142,422); top sponsors TheMathCompany 52, PayPal 51, Deloitte 50, Google 41, Capital One 38; 2 open data scientist roles list Chicago (Chime, Robinhood), both STRONG |
| "Is Stripe a good bet for H-1B sponsorship for a backend engineer?" | `find_employer("stripe")`, `employer_profile("stripe")`, `list_open_roles("backend", employer_id="stripe")` | 569 certified H-1B LCAs (FY2025 271, FY2026 298), 349 of them Software Developers; median offer $163,550 vs $155,605 prevailing; 40% Level IV, 2.86 average lottery entries; USCIS initial approval 100% (96 of 96, FY2021–23); 372 open roles in the US (370 more abroad); 4 US backend roles, all STRONG |
| "List open machine learning roles at companies with a strong sponsorship record." | `list_open_roles("machine learning", min_signal="STRONG")` | 187 matching US roles (the tool returns up to 100 and counts all of them per employer: Waymo 32, Reddit 20, Pinterest 17, Zoox 17...); Databricks (471 LCAs for the matched SOC, median $179,982) and Waymo (414, median $205,000) roles in San Francisco, New York and Mountain View |
| "How fresh is this data and can I trust it?" | `data_status()` | 8,214 open roles in the US or with no stated place (4,387 more only abroad); postings as of 2026-12-08; LCA FY2025–2026, USCIS FY2021–2023; 109 DQ checks: 105 pass, 4 warn, 0 fail; the 4 warnings are the FY2025 Q1 gap to DOL's statistics (+1,733 cases), at quarter and year level |

Numbers move as new postings arrive; re-run `data_status` before the demo.

Field notes, also returned by `list_open_roles`: `employer_lca_same_soc_state` counts certified H-1B LCAs for the posting's SOC in `work_state` and is null when the state is unknown (the warehouse view writes 0 there); `share_level_3_4_same_soc` is taken over LCAs with a reported wage level. A `state` filter matches any place of that state in a multi-place location.

### Claude Code

```bash
claude mcp add who-sponsors -- "$PWD/.venv/bin/python" "$PWD/mcp_server/server.py"
```

## Test

```bash
python -m pytest mcp_server/tests       # offline: tool list and argument checks, no Snowflake needed
```
