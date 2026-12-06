# Who Sponsors? One-Week Work Plan

> Timeline: Day 1 = Sat 12/5 … Day 7 = Fri 12/11 (submission). If the actual deadline differs, shift everything accordingly.
> Principle: **get a thin end-to-end pipeline working first, then add data volume and features.** By the evening of Day 5 we must be able to go from raw files all the way to results in the app.
> Tasks are tracked as GitHub Issues, grouped by milestone (M1–M4) and labeled by stage.

---

## 1. Ownership (each member owns and presents one pipeline stage)

| Member | GitHub | Stage | Responsibilities | Deliverables |
|---|---|---|---|---|
| **Xinyao Huang** | `xh8866-art` | 1. Ingestion & streaming | GCP project and GCS bucket; download DOL / USCIS / OFLC files and convert to parquet in GCS; run `check_coverage.py` to pick the employers we poll; Greenhouse/Lever poller every 15 minutes; Spark Structured Streaming that emits OPENED / CLOSED / CHANGED events; README runbook | `ingestion/`, `databricks/streaming_*`, `ref/target_employers.csv` |
| **Tingting Wang** | `TeresaWww` | 2. Operational store & batch processing | Cloud SQL (MySQL) schema; Databricks PySpark batch cleaning of LCA / USCIS / wage data (annualized wages, wage level, SOC, location normalization); **employer name crosswalk** (the hardest part of the project); load into Cloud SQL | `databricks/batch_*`, `sql/cloudsql/`, `ref/employer_crosswalk.csv` |
| **Junyisun Cai** | `Joey-Suncai` | 3. Warehouse & data quality | Snowflake database, STAGING → MART star schema (3 facts + 5 dimensions); loads from GCS/Databricks; data quality checks (nulls, duplicates, row counts, reconciliation with DOL Selected Statistics); three serving views | `snowflake/`, `MART.V_*` views, DQ report |
| **Hao Kang** | `haokang-uchicago` | 4. Analytics & serving + coordination | Streamlit app (employer profile, open roles with sponsorship history, wage level / lottery weight); MCP server (3–4 tools for Claude); insight charts; **lead editor of the final slides and report**; repo admin, PR merges, daily stand-up | `app/`, `mcp_server/`, slides, report |

> Ingestion gets lighter after Day 3; Xinyao then helps whichever stage is furthest behind.

### Why this split
- Stages hand off only through the **table schemas and file paths** in [`data_contracts.md`](data_contracts.md). Downstream does not wait for upstream: **Days 1–3 are built against sample/mock data**, and Day 4 switches to real data.
- Employer name matching is the riskiest piece, so it sits with batch processing and starts on Day 2.

---

## 2. MVP vs. stretch (cut stretch goals first if time runs short)

| | MVP (must ship) | Stretch (if time allows) |
|---|---|---|
| DOL LCA | FY2024 – FY2026 Q3 | Full FY2020 – FY2026 (7 years, as in the proposal) |
| USCIS | FY2024 – FY2026 | Earlier years |
| Polled employers | Top 50–100 from the coverage check (Greenhouse + Lever) | More employers, hand-found slugs |
| Employer matching | `normalize()` auto-match + manual check of top 100 | Fuzzy matching |
| Streaming | Structured Streaming (`trigger(availableNow=True)` on a schedule counts) | Continuous trigger |
| App | 3 pages: employer profile / open roles + sponsorship history / data quality | Lottery weight calculator, map |
| MCP | 3 tools: look up employer, list open roles, sponsorship for a role in a city | More tools |

---

## 3. Daily schedule

### Day 1 (Sat 12/5) Kickoff & interfaces — 🎯 by tonight: all accounts working, contracts frozen
| Who | Task |
|---|---|
| All | 30-min kickoff: walk through this plan and `data_contracts.md`, fix disagreements on the spot; accept the GitHub invite; clone the repo, install `requirements.txt` |
| Xinyao | Create GCP project + bucket, grant access to all three; start downloading DOL LCA FY2024–26 (large files, start early) |
| Tingting | Spin up the Cloud SQL instance; confirm Databricks can read from GCS |
| Junyisun | Set up Snowflake account/warehouse, create `WHO_SPONSORS` with `STAGING` / `MART` schemas; share connection info privately (never in git) |
| Hao | Streamlit skeleton (3 empty pages) with mock-data layouts; draft the 3 core questions the demo will answer |

### Day 2 (Sun 12/6) Raw data landed — 🎯 M1: all raw data in GCS
| Who | Task |
|---|---|
| Xinyao | All three historical sources in GCS `raw/`, converted to parquet in `bronze/`; run `check_coverage.py` and produce `ref/target_employers.csv` |
| Tingting | Cloud SQL DDL; start cleaning logic on a sample from bronze; **start the employer crosswalk** |
| Junyisun | Star schema DDL (all tables + shells of the 3 views); load a small sample so Hao can connect |
| Hao | Connect the app to the sample views; MCP server skeleton with one working hello-world tool |

### Day 3 (Mon 12/7) Each stage runs
| Who | Task |
|---|---|
| Xinyao | Poller writing to `raw/jobs/` every 15 min (Cloud Scheduler / Databricks Job / VM cron, pick one); start the Structured Streaming event logic |
| Tingting | Full batch cleaning for FY2024–26; crosswalk v1 with the top 100 checked by hand |
| Junyisun | Load STAGING from GCS/Databricks; write DQ checks (row counts, nulls, PK duplicates, year distribution) |
| Hao | Query logic for all three pages against the view schemas; 3 MCP tools wired to sample views |

### Day 4 (Tue 12/8) Switch to real data — 🎯 M2: each stage runs on real data
| Who | Task |
|---|---|
| Xinyao | Streaming produces `job_posting_event`, written to Snowflake and Cloud SQL `job_posting` |
| Tingting | Cleaned data + crosswalk loaded into Cloud SQL; hand cleaned parquet in GCS to Junyisun |
| Junyisun | Full MART load; three serving views return real numbers; reconcile against DOL Selected Statistics |
| Hao | Switch to real views; flag any data issue to the owning stage immediately |

### Day 5 (Wed 12/9) Integration day — 🎯 M3: full demo runs
| Who | Task |
|---|---|
| All | Afternoon integration session: pick 3 employers (e.g. Stripe, Databricks, a large consulting firm) and trace them from raw to app; numbers must match at every step |
| Xinyao | README runbook (how to run everything); tidy Databricks job scheduling |
| Tingting / Junyisun | Fix matching and data quality issues found during integration |
| Hao | Test the MCP server in Claude Desktop; start the slide deck skeleton |

### Day 6 (Thu 12/10) Analysis & documentation
| Who | Task |
|---|---|
| Everyone | 2–3 slides on your own stage (what you built, what was hard, how you solved it, data volume) and the matching report section |
| Junyisun | One-page DQ summary (reconciliation table + issues found) |
| Hao | 3 key insight charts (e.g. wage-level mix of top sponsors, share of open roles with sponsorship history, city comparison); assemble the report |
| Hao | Code review, repo cleanup, confirm no secrets were ever committed |

### Day 7 (Fri 12/11) Rehearsal & submission
| Who | Task |
|---|---|
| All | Morning: full timed rehearsal; record a demo video as backup in case the live demo fails |
| All | 12:00 code freeze → tag `v1.0` → submit |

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
| Many large sponsors don't use Greenhouse/Lever | Run the coverage check on Day 2 and report the real coverage as a finding, not a defect |
| Cloud credits / permission issues | Get every account working on Day 1; keep a small local sample per service so the demo can run offline |
| Databricks free tier can't run long streaming jobs | `trigger(availableNow=True)` + scheduled job, one micro-batch every 15 min, still Structured Streaming |
| Someone becomes unavailable | Each stage has a backup: Xinyao ↔ Tingting (Spark), Junyisun ↔ Hao (SQL / serving) |
