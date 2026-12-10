# Who Sponsors?

[![CI](https://github.com/haokang-uchicago/who-sponsors-h1b/actions/workflows/ci.yml/badge.svg)](https://github.com/haokang-uchicago/who-sponsors-h1b/actions/workflows/ci.yml)

Live H-1B sponsorship intelligence for international job seekers. Final project, Data Engineering, University of Chicago.

**Team:** Xinyao Huang · Tingting Wang · Junyisun Cai · Hao Kang

> "Which open roles, right now, are at employers that have actually sponsored H-1B for this kind of job, at what wage level, and with what approval record?"

**Deliverables:** [final report (PDF)](docs/report/final_report.pdf) · [slides](docs/slides/who_sponsors_final.pptx) · [insight charts](docs/figures/README.md) · [demo and submission checklist](docs/demo_and_submission.md)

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
| `ingestion/` | downloaders, job-board poller, coverage check | Xinyao |
| `databricks/` | PySpark batch + Structured Streaming notebooks | Xinyao (streaming) / Tingting (batch) |
| `batch/` | employer crosswalk builder (`python -m batch.crosswalk`), shared batch logic | Tingting |
| `sql/cloudsql/` | MySQL DDL + loaders | Tingting |
| `snowflake/` | DDL, loads, star schema, DQ checks | Junyisun |
| `app/` | Streamlit app | Hao |
| `mcp_server/` | MCP server for Claude | Hao |
| `docs/` | plan, data contracts, final report | everyone |
| `proposal/` | the approved proposal | — |

See [docs/PLAN.md](docs/PLAN.md) for the one-week plan, [docs/data_contracts.md](docs/data_contracts.md) for the interfaces between stages, and [docs/DECISIONS.md](docs/DECISIONS.md) for team decisions and why we made them.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in credentials — never commit .env
```

Checks (GitHub Actions runs the same three on every push and pull request, see [`.github/workflows/ci.yml`](.github/workflows/ci.yml)):

```bash
python -m pytest -q ingestion/tests batch/tests/test_crosswalk.py batch/tests/test_load_cloudsql.py snowflake/tests mcp_server/tests
ruff check --select E9,F63,F7,F82 --config "builtins = ['spark', 'dbutils', 'display']" .
python scripts/make_submission_zip.py --check-only   # secrets check; without the flag it also writes the submission zip to dist/
```

## Working rules

- Never commit data or credentials. Data lives in GCS; secrets in `.env`.
- One personal branch per person (`xinyao`, `tingting`, `junyisun`, `hao`). Push only to your own branch; open a PR into `main` at least once a day. Full workflow: [CONTRIBUTING.md](CONTRIBUTING.md).
- Changing a contract in `docs/data_contracts.md`? Say so in the group chat first.
