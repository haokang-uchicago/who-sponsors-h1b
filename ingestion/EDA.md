# Ingestion: data sources and job-posting EDA (Stage 1)

Author: Xinyao Huang (`xh8866-art`). Numbers come from the pipeline's own outputs (`docs/ingestion_log.md`, `docs/dq_summary.md`) and from
`python3 -m ingestion.eda_job_postings`, run on the posting state and events as of the last event in the data (2026-12-08 00:45 UTC, all
timestamps below are UTC). The posting data keeps growing, so counts will move if the script is rerun.

## 1. Data sources

| Source | How we got it | May we use it? | Format | Volume and frequency |
|---|---|---|---|---|
| **DOL LCA disclosure data** (OFLC), FY2025 Q1 - FY2026 Q4 | Downloaded in a browser from the DOL performance-data page (https://www.dol.gov/agencies/eta/foreign-labor/performance); dol.gov returns 403 to scripts, so the files were uploaded to the bucket with `ingestion/batch/upload_local.py` | Yes. Public data published by a US federal agency; works of the US government are in the public domain (17 U.S.C. 105) | One `.xlsx` per fiscal-year quarter (`LCA_Disclosure_Data_FY{fy}_Q{q}.xlsx`) | Updated quarterly. 8 files of 58-137 MB, 1,150,411 rows (1,137,178 distinct cases) |
| **USCIS H-1B Employer Data Hub**, FY2021 - FY2023 | Downloaded in a browser from https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub (also 403 to scripts); uploaded with `upload_local.py`. FY2024 and later are not published there (checked 2026-12-06) | Yes. Public USCIS data, public domain | One `.csv` per fiscal year | Updated once a year. 3 files of 2-4 MB, 154,121 rows |
| **OFLC prevailing wage data**, wage year 2025-26 | Downloaded in a browser from https://flag.dol.gov/wage-data/wage-data-downloads and uploaded the same way | Yes. Public DOL data, public domain | `.csv` (`ALC_Export`, from a zip) | Updated once a year (July). 29 MB, 449,440 rows |
| **Greenhouse and Lever public job-board APIs** | Polled by our own script (`ingestion/poller/poll_jobs.py`): `https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true` and `https://api.lever.co/v0/postings/{slug}?mode=json`. No account, API key or login | These are the public endpoints that employers' own career pages are built on; they return only postings that anyone can see on the web. We read them only (GET), at a low rate, and keep no data in git. We did not review the vendors' full terms of service, so the data is used for this course project only | JSON, one file per board per poll | **55 boards, every 15 minutes = 55 x 96 = 5,280 requests a day.** A poll round is about 150 MB of raw JSON (sizing used in the streaming notebook), roughly 14 GB a day |

**Events produced from the postings:** 18,714 events so far (12,908 OPENED, 5,499 CHANGED, 307 CLOSED) between the first poll
(2026-12-06 02:09) and the last event (2026-12-08 00:45), about 1.9 days:

| Day (UTC) | OPENED | CHANGED | CLOSED | What it contains |
|---|---|---|---|---|
| 2026-12-06 | 12,648 | 86 | 13 | The first poll of each board: every posting is OPENED once as the baseline |
| 2026-12-07 | 244 | 5,390 | 284 | The first full day after the baseline. Real churn is about 250 new postings and 280 closed postings a day; CHANGED is dominated by three boards (see 2.5) |
| 2026-12-08 (to 00:45) | 16 | 23 | 10 | A partial day |

**Big data requirement.** We process the postings as a stream with Spark Structured Streaming on Databricks (`databricks/streaming_job_events.py`,
scheduled every 15 minutes), and the batch cleaning is PySpark on Databricks as well.

## 2. EDA of the job postings

State used: 12,601 open postings on 55 boards (11,882 from Greenhouse, 719 from Lever).

### 2.1 How the postings are spread over employers

![Open postings by employer](figures/eda_open_postings_by_employer.png)

No employer dominates: the largest board (Databricks) holds 838 postings, 6.7% of the total. But the postings are concentrated in a group of
larger employers: the 5 largest boards hold 26.4%, the 10 largest 42.7% and the 20 largest 66.8%. The median board has 179 open postings and 5
boards have fewer than 50. **Design impact:** per-employer views must work for small boards as well as large ones, and we never judge an
employer from a handful of postings; the app ranks postings by the employer's H-1B record instead of by how many postings it has.

### 2.2 Location: a third of the postings are outside the US

The boards are global. **4,387 of the 12,601 open postings (34.8%) are located only outside the US** (for example London, Bengaluru, Toronto),
where an H-1B does not apply. A further 694 are unclear ("Hybrid", "Distributed"). The warehouse view had parsed a state for only about a
quarter of the postings and read "Pune, IN" as Indiana. **Design impact:** we added a location filter in the serving layer
(`app/queries.py`, `LOCATION_SCOPE_SQL`): US place names first, then foreign places, then bare state codes. Each posting is US, OUTSIDE_US or
UNCLEAR, and OUTSIDE_US is hidden by default. That leaves 8,214 postings in the US or with no stated place. The raw events keep every
posting, so the filter can change without re-polling.

### 2.3 Salary ranges are almost always missing

12,360 of the 12,601 postings (98.1%) have no salary range. This is mostly a limit of how we collect the data, not employers keeping pay
secret: for **Greenhouse, 11,882 of 11,882 (100%)** have no range because our parser does not read pay from Greenhouse (`salary_min` and
`salary_max` are set to empty in `ingestion/common.py`); for **Lever, 478 of 719 (66.5%)** have none. Only 241 postings (1.9%), all from
Lever, carry a range. **Design impact:** the product does not rank or filter on posted pay. Wage comparisons come from the LCA offered wage and
the OFLC prevailing wage, which are complete. A possible next step (not done) is to pull pay-range text out of the Greenhouse posting body,
which the raw JSON already contains.

### 2.4 Job titles that do not map to an occupation

Job postings have no occupation code, so the warehouse maps titles to SOC codes with whole-word keyword rules. About 71% of titles map, and
**about 29% do not**, mostly sales and operations roles that rarely file H-1B (`docs/stage3_slides_report.md`). **Design impact:** the
sponsorship signal for an unmapped posting cannot use the same-occupation LCA history, so it falls back to the employer's overall record, and
the report states that the mapping is approximate. Whole-word matching also fixed "Sweden" being read as the title keyword "swe".

221 postings (1.8%) say outright that they will not sponsor (180 after the location filter); the poller flags them from the posting text.

### 2.5 Event churn, and what it means for deduplication

CHANGED is 29% of all events (5,499 of 18,714), and **three boards produce 87% of them**: Okta 3,687, Airbnb 774 and Waymo 333. A posting
counts as changed when its title, location, salary or `updated_at` differs between two polls. We have not checked the cause, but a board that
re-stamps `updated_at` on many postings at once would explain it. 12 job ids were opened more than once because the posting closed and later
reappeared. **Design impact:**
- Postings are keyed by (source, board, job id), so a re-opened posting produces a new OPENED instead of a duplicate row.
- Event ids are deterministic (`sha1(source, job id, event type, polled_at)`) and the stream is checkpointed, so a replay does not duplicate events.
- Whether a posting is open depends only on OPENED and CLOSED. CHANGED is kept as history but does not alter the open set, so a noisy board
  cannot distort the counts. Null-versus-NaN differences are normalised first, otherwise every unchanged posting would look CHANGED.
- The first poll of a board is treated as a baseline: all its postings are OPENED once on 2026-12-06.

### 2.6 Limits

The postings cover about two days, so there are no trends yet, only a snapshot and the first day of churn. Only 55 boards are polled, and
just a minority of the largest H-1B sponsors have a public Greenhouse or Lever board (9 of the top 100, see `docs/ingestion_log.md`), so the
live-job view is a sample of employers, not the whole market.
