# Who Sponsors?

Live H-1B sponsorship intelligence for international job seekers. Final project, Data Engineering, University of Chicago.

**Team:** Hao Kang · Xinyao Huang · Junyisun Cai · Tingting Wang

> "Which open roles, right now, are at employers that have actually sponsored H-1B for this kind of job, at what wage level, and with what approval record?"

## Architecture

```
DOL LCA / USCIS Hub / OFLC wages ──(batch)──┐
                                            ├─> GCS (raw → bronze) ─> Databricks/PySpark ─┬─> Cloud SQL (operational)
Greenhouse / Lever APIs ──(every 15 min)────┘                        (batch + Structured   └─> Snowflake star schema
                                                                         Streaming)                 │
                                                                                     ┌──────────────┴─────────────┐
                                                                                 Streamlit app              MCP server (Claude)
```

## Repo layout

| Path | What | Owner |
|---|---|---|
| `ingestion/` | downloaders, job-board poller, coverage check | Hao |
| `databricks/` | PySpark batch + Structured Streaming notebooks | Hao (streaming) / Xinyao (batch) |
| `sql/cloudsql/` | MySQL DDL + loaders | Xinyao |
| `snowflake/` | DDL, loads, star schema, DQ checks | Junyisun |
| `app/` | Streamlit app | Tingting |
| `mcp_server/` | MCP server for Claude | Tingting |
| `docs/` | plan, data contracts, final report | everyone |
| `proposal/` | the approved proposal | — |

See [docs/PLAN.md](docs/PLAN.md) for the one-week plan and [docs/data_contracts.md](docs/data_contracts.md) for the interfaces between stages.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in credentials — never commit .env
```

## Working rules

- Never commit data or credentials. Data lives in GCS; secrets in `.env`.
- Branch per task: `<name>/<short-topic>` (e.g. `hao/greenhouse-poller`). Open a PR into `main`; one teammate reviews.
- Changing a contract in `docs/data_contracts.md`? Say so in the group chat first.
