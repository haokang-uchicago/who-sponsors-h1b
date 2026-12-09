# Stage 4: MCP server

**Owner:** Hao Kang. Issues #10, #19, #22.

Lets Claude answer H-1B sponsorship questions from our Snowflake warehouse. Read-only (role `WHO_SPONSORS_RO`); the SQL is shared with the app in [`app/queries.py`](../app/queries.py).

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `find_employer` | `name`, `limit` | Matching employers with `employer_id`, certified LCAs, approval rate, whether we poll their board |
| `employer_profile` | `employer_id` | LCAs by fiscal year, top occupations, wages vs prevailing, wage-level mix, USCIS approvals, open roles by signal |
| `list_open_roles` | `keyword`, `employer_id`, `state`, `min_signal`, `limit` | Live postings ranked by the employer's H-1B history for that occupation |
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

Restart Claude Desktop. Try:
- "Which employers sponsor data scientists in Chicago, and what do they pay?"
- "Is Stripe a good bet for H-1B sponsorship for a backend engineer?"
- "List open ML engineer roles at companies with a strong sponsorship record."

### Claude Code

```bash
claude mcp add who-sponsors -- "$PWD/.venv/bin/python" "$PWD/mcp_server/server.py"
```

## Test

```bash
python -m pytest mcp_server/tests       # offline: tool list and argument checks, no Snowflake needed
```
