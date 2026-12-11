# Who Sponsors? Work Plan

> Phases: proposal and scoping (proposal submitted 2026-10-27), then five build phases ending in submission on 2026-12-11 (Section 3).
> Principle: **get a thin end-to-end pipeline working first, then add data volume and features.** By the end of Phase 4 we must be able to go from raw files all the way to results in the app.
> Tasks are tracked as GitHub Issues, grouped by milestone (M1–M4) and labeled by stage.

---

## 1. Ownership (each member owns and presents one pipeline stage)

| Member | GitHub | Stage | Responsibilities | Deliverables |
|---|---|---|---|---|
| **Xinyao Huang** | `xh8866-art` | 1. Ingestion & streaming | GCP project and GCS bucket; download DOL / USCIS / OFLC files and convert to parquet in GCS; run `check_coverage.py` to pick the employers we poll; Greenhouse/Lever poller every 15 minutes; Spark Structured Streaming that emits OPENED / CLOSED / CHANGED events; README runbook | `ingestion/`, `databricks/streaming_*`, `ref/target_employers.csv` |
| **Tingting Wang** | `TeresaWww` | 2. Operational store & batch processing | Cloud SQL (MySQL) schema; Databricks PySpark batch cleaning of LCA / USCIS / wage data (annualized wages, wage level, SOC, location normalization); **employer name crosswalk** (the hardest part of the project); load into Cloud SQL | `databricks/batch_*`, `sql/cloudsql/`, `ref/employer_crosswalk.csv` |
| **Junyisun Cai** | `Joey-Suncai` | 3. Warehouse & data quality | Snowflake database, STAGING → MART star schema (3 facts + 5 dimensions); loads from GCS/Databricks; data quality checks (nulls, duplicates, row counts, reconciliation with DOL Selected Statistics); three serving views | `snowflake/`, `MART.V_*` views, DQ report |
| **Hao Kang** | `haokang-uchicago` | 4. Analytics & serving + coordination | Streamlit app (employer profile, open roles with sponsorship history, wage level / lottery weight); MCP server (3–4 tools for Claude); insight charts; **lead editor of the final slides and report**; repo admin, PR merges, daily stand-up | `app/`, `mcp_server/`, slides, report |

> Ingestion gets lighter after Phase 2; Xinyao then helps whichever stage is furthest behind.

### Why this split
- Stages hand off only through the **table schemas and file paths** in [`data_contracts.md`](data_contracts.md). Downstream does not wait for upstream: **Phases 1–2 are built against sample/mock data**, and Phase 3 switches to real data.
- Employer name matching is the riskiest piece, so it sits with batch processing and starts in Phase 2.

---

## 2. MVP vs. stretch (cut stretch goals first if time runs short)

| | MVP (must ship) | Stretch (if time allows) |
|---|---|---|
| DOL LCA | FY2025 Q1 – FY2026 Q4 (two full fiscal years) | Back to FY2020 (as in the proposal) |
| USCIS | FY2021 – FY2023 (latest published) | Earlier years |
| Polled employers | Top 50–100 from the coverage check (Greenhouse + Lever) | More employers, hand-found slugs |
| Employer matching | `normalize()` auto-match + manual check of top 100 | Fuzzy matching |
| Streaming | Structured Streaming (`trigger(availableNow=True)` on a schedule counts) | Continuous trigger |
| App | 3 pages: employer profile / open roles + sponsorship history / data quality | Lottery weight calculator, map |
| MCP | 3 tools: look up employer, list open roles, sponsorship for a role in a city | More tools |

---

## 3. Phases

Each phase ends at a milestone (M1–M4), tracked as GitHub milestones. The dated decisions behind each phase are in [DECISIONS.md](DECISIONS.md).

### Phase 0: Proposal and scoping
| Who | Task |
|---|---|
| All | Pick the question and the audience (international job seekers); choose the sources (DOL LCA, USCIS Employer Data Hub, OFLC wages, Greenhouse/Lever job boards); submit the proposal (2026-10-27) |
| Hao | Coverage check: how many top H-1B sponsors have a public Greenhouse or Lever board (`check_coverage.py`) |

**Exit:** proposal accepted; sources and scope fixed.

### Phase 1: Accounts and interfaces
| Who | Task |
|---|---|
| All | Kickoff: walk through this plan and `data_contracts.md` and settle disagreements; accept the GitHub invite; clone the repo, install `requirements.txt` |
| Xinyao | Create the GCP project and bucket and grant access; start downloading the DOL LCA files (large, so start early) |
| Tingting | Spin up the Cloud SQL instance; confirm Databricks can read from GCS |
| Junyisun | Set up the Snowflake account and warehouse, create `WHO_SPONSORS` with `STAGING` / `MART` schemas; share connection info privately (never in git) |
| Hao | Streamlit skeleton (3 empty pages) with mock-data layouts; draft the 3 core questions the demo will answer |

**Exit:** every account works; data contracts frozen.

### Phase 2: Raw data landed (M1)
| Who | Task |
|---|---|
| Xinyao | All three historical sources in GCS `raw/`, converted to parquet in `bronze/`; produce `ref/target_employers.csv` from the coverage check |
| Tingting | Cloud SQL DDL; cleaning logic on a bronze sample; **start the employer crosswalk** |
| Junyisun | Star schema DDL (all tables plus shells of the 3 views); load a small sample so the app can connect |
| Hao | Connect the app to the sample views; MCP server skeleton with one working tool |

**Exit:** all raw data in GCS; every stage can read its input.

### Phase 3: Each stage on real data (M2)
| Who | Task |
|---|---|
| Xinyao | Poller writing to `raw/jobs/` every 15 minutes (VM cron); Structured Streaming emits `job_posting_event`, written to Snowflake and Cloud SQL `job_posting` |
| Tingting | Full batch cleaning; crosswalk v1 with the top 100 checked by hand; cleaned data and crosswalk loaded into Cloud SQL |
| Junyisun | Load STAGING from GCS; DQ checks (row counts, nulls, PK duplicates, year distribution); full MART load; serving views return real numbers; reconcile against DOL Selected Statistics |
| Hao | Query logic for all app pages and MCP tools against the real views; flag any data issue to the owning stage |

**Exit:** every stage runs on the full data.

### Phase 4: End-to-end integration (M3)
| Who | Task |
|---|---|
| All | Trace 3 employers (Stripe, Databricks, a large consulting firm) from raw files to the app; numbers must match at every step |
| Xinyao | README runbook (how to run everything); tidy the Databricks job schedule |
| Tingting / Junyisun | Fix matching and data quality issues found during integration |
| Hao | Test the MCP server in Claude Desktop; start the slide deck skeleton |

**Exit:** the full demo runs from raw files to Claude.

### Phase 5: Analysis, documentation and submission (M4)
| Who | Task |
|---|---|
| Everyone | EDA for your stage; 2–3 slides on your stage (what you built, what was hard, how you solved it, data volume) and the matching report section |
| Junyisun | One-page DQ summary (reconciliation table and issues found) |
| Hao | 3 insight charts; assemble the report; code review, repo cleanup, secrets check |
| All | Record the presentation; code freeze; tag `v1.0`; submit |

**Exit:** GitHub link and recording submitted.

---

## 4. Working agreements
- **Daily stand-up**, 15 min (suggested 10 pm, online): done yesterday / doing today / blocked on.
- **Branches**: one personal branch per person (`xinyao`, `tingting`, `junyisun`, `hao`); PR into `main` at least once a day before stand-up; merge your own-folder PRs yourself, shared files need a review. See [CONTRIBUTING.md](../CONTRIBUTING.md).
- **No data or secrets in git**: data lives in GCS, secrets in `.env` (template: `.env.example`).
- **Announce contract changes**: before changing anything in `data_contracts.md`, post in the group chat, then update the file in the same PR.
- **Stuck for more than 2 hours? Ask.**

## 5. Risks & mitigations
| Risk | Mitigation |
|---|---|
| LCA Excel files are huge and slow to read | Xinyao reads them once, converts to parquet in GCS; everyone else reads parquet |
| Employer matching is inaccurate | MVP guarantees only the top 100 are hand-verified; the rest are tagged with `match_method` and disclosed |
| Many large sponsors don't use Greenhouse/Lever | Run the coverage check in Phase 0 and report the real coverage as a finding, not a defect |
| Cloud credits / permission issues | Get every account working in Phase 1; keep a small local sample per service so the demo can run offline |
| Databricks free tier can't run long streaming jobs | `trigger(availableNow=True)` + scheduled job, one micro-batch every 15 min, still Structured Streaming |
| Someone becomes unavailable | Each stage has a backup: Xinyao ↔ Tingting (Spark), Junyisun ↔ Hao (SQL / serving) |
