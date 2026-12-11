# Decision Log

Team decisions and the reasons behind them, so everyone has the same information. Newest first. If you make a decision that affects others, add an entry here in your PR.

---

### 2026-12-06: Owners merge their own PRs; only shared files need review
- **Decision:** A PR that touches only the author's own folder (see the table in [CONTRIBUTING.md](../CONTRIBUTING.md)) can be merged by the author once it works and its tests pass. A PR that touches a shared file (`docs/data_contracts.md`, `README.md`, `CONTRIBUTING.md`, `requirements.txt`, `.env.example`, `.gitignore`) needs one teammate's review, normally Hao. A data contract change needs approval from every affected downstream owner. This replaces "Hao reviews and merges every PR."
- **Why:** Close to integration, routing every PR through one person makes that person a bottleneck. Stages live in separate folders, so a stage-only change rarely affects anyone else. Shared files and contracts do, so they still get a second pair of eyes.
- **Note:** Refreshing data (e.g. reloading posting events into Snowflake) is not a code change and needs no approval. Just tell the team before a demo.

### 2026-12-06: LCA MVP is FY2025 Q1 - FY2026 Q4 (two full fiscal years); FY2024 is stretch
- **Decision:** The DOL LCA MVP covers FY2025 Q1 through FY2026 Q4 (8 quarters). FY2024 moves to stretch.
- **Why:** FY2024 files were not available to us, FY2026 Q4 is now published, and two full fiscal years are enough for the MVP. Row counts match DOL Selected Statistics per Junyisun's check.
- **Impact:** `ingestion/batch/sources.py` `MVP_LCA`. Batch cleaning and the Snowflake load use these 8 quarters.

### 2026-12-06: USCIS Hub MVP uses FY2021-FY2023 (latest published), not FY2024-FY2026
- **Decision:** The USCIS H-1B Employer Data Hub download page only lists files up to FY2023, so the MVP USCIS data is FY2021-FY2023. DOL LCA stays FY2024-FY2026 Q3.
- **Why:** FY2024+ USCIS files are not published there. Approval-rate history is therefore a few years behind the LCA filings; the app and report should say so.
- **Impact:** Batch cleaning and the Snowflake `FACT_USCIS_OUTCOME` load FY2021-2023. If USCIS later publishes FY2024+, add them to `ingestion/batch/sources.py`.

### 2026-12-05: One personal branch per person, merged into `main` daily
- **Decision:** Branches `xinyao`, `tingting`, `junyisun`, `hao`. Everyone pushes only to their own branch and opens a PR into `main` at least once a day, before stand-up. (Review rule updated 2026-12-06, see above.)
- **Why:** Each person owns different folders, so conflicts will be rare, and one branch per person is simpler than one branch per task for a short build window. Merging daily rather than at the end prevents a painful big merge at integration (Phase 4), and downstream stages need upstream code by Phase 3.
- **Details:** [CONTRIBUTING.md](../CONTRIBUTING.md)

### 2026-12-05: Stage ownership in data-flow order
- **Decision:**
  1. **Xinyao Huang**: ingestion & streaming (GCS, DOL/USCIS/OFLC downloads, job-board poller, Structured Streaming, README runbook)
  2. **Tingting Wang**: operational store & batch (PySpark cleaning, employer name crosswalk, Cloud SQL)
  3. **Junyisun Cai**: warehouse & data quality (Snowflake star schema, DQ checks, serving views)
  4. **Hao Kang**: analytics & serving (Streamlit app, MCP server, lead editor of final slides/report), plus coordination (repo admin, PR review, daily stand-up)
- **Why:** Xinyao starts first because everything downstream depends on raw data landing in GCS. Ingestion gets lighter after Phase 2, so Xinyao then helps whichever stage is furthest behind.
- **Backups if someone is unavailable:** Xinyao ↔ Tingting (Spark), Junyisun ↔ Hao (SQL / serving).

### 2026-12-05: Ownership shown with labels and "Owner:" lines, not bulk assignments
- **Decision:** Every issue starts with an `Owner:` line and carries a `stage:*` label. Each person assigns their own issues to themselves.
- **Why:** GitHub sends an email for every assignment by someone else, and bulk assignment flooded inboxes. Self-assigning sends no notification.
- **Related:** avoid `@`-mentions unless needed. If you want to turn down GitHub emails, go to GitHub → Settings → Notifications, or set this repo's **Watch** to *Participating and @mentions*.

### 2026-12-05: Work tracked as GitHub Issues under 4 milestones
- **Decision:** 30 issues, one per task in [PLAN.md](PLAN.md):
  - **M1: Raw data landed** (end of Phase 2, due 2026-12-06)
  - **M2: Each stage on real data** (end of Phase 3, due 2026-12-08)
  - **M3: End-to-end demo** (end of Phase 4, due 2026-12-09)
  - **M4: Submission** (end of Phase 5, due 2026-12-11)

  Labels: `stage:ingestion`, `stage:batch`, `stage:warehouse`, `stage:serving`, `team`, `docs`, `stretch`.
- **Why:** One place to see who is doing what and what is late.

### 2026-12-05: MVP scope first, stretch goals only if time allows
- **Decision:** MVP is FY2024–FY2026 LCA and USCIS data, 50–100 polled employers, a hand-verified crosswalk for the top 100, 3 app pages and 3 MCP tools. The full FY2020–FY2026 history, fuzzy matching and a lottery calculator are stretch goals (issues #28–#30).
- **Why:** The build window was short. A thin end-to-end pipeline that works beats a wide one that doesn't.

### 2026-12-05: Stages hand off through fixed data contracts
- **Decision:** Table schemas and GCS paths are defined in [data_contracts.md](data_contracts.md) and frozen at the end of Phase 1. Downstream stages build against sample data in Phases 1–2 and switch to real data in Phase 3.
- **Why:** This lets all four of us work in parallel from the start instead of waiting on each other.

### 2026-12-05: Repo conventions
- **English only** in the repo: code, comments, docs, commits, issues, PRs.
- **Public repo**, all four members have write access. Anything pushed is visible to everyone, which is one more reason never to commit secrets or data.
- **No data or secrets in git.** Data lives in GCS and credentials in a local `.env` (template: `.env.example`).
