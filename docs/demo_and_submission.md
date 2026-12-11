# Demo script, rehearsal and submission checklist (issue #27)

Deck: [`docs/slides/who_sponsors_final.pptx`](slides/who_sponsors_final.pptx) (28 slides, speaker notes on every slide; rebuild with
`node docs/slides/make_slides.js`). Report: [`docs/report/final_report.pdf`](report/final_report.pdf) (source `final_report.md`; rebuild with
`python docs/report/make_report.py`).

## 1. Running order (about 20 minutes plus questions)

| Slides | Who | Time | Content |
|---|---|---|---|
| 1–4 | Hao | 2 min | Problem, question, architecture, headline volumes |
| 5–8 | Xinyao | 3.5 min | Stage 1: ingestion and streaming |
| 9–12 | Tingting | 3.5 min | Stage 2: batch, crosswalk, Cloud SQL |
| 13–16 | Junyisun | 3.5 min | Stage 3: warehouse and data quality |
| 17–21 | Hao | 4 min | Stage 4: app and MCP, Claude screenshots, then the live demo (slide 21) |
| 22–25 | Hao | 2 min | Three findings |
| 26–28 | Hao | 1.5 min | Validation, limitations, thank you |

Each owner may cut or reword their own slides; edit `docs/slides/make_slides.js` (or the `.pptx` directly at the very end).

## 2. Before the demo (T-30 min)

- [ ] Refresh postings so "as of" is recent: the streaming job runs every 15 min on Databricks; then reload Snowflake events (`python snowflake/warehouse.py all --bronze --only job_events`, about a minute, Junyisun) and Cloud SQL (`python -m ingestion.cloudsql.upsert_job_postings`, Xinyao). Finish by T-15 min: the rebuild empties the MART tables for about a minute, so never run it during the demo.
- [ ] `python app/make_insight_charts.py` and `node docs/slides/make_slides.js` only if the numbers changed and there is time to re-check the slides.
- [ ] T-10 min: `streamlit run app/Home.py` and open Home. The first Snowflake login can take up to 2 minutes.
- [ ] Start Claude Desktop with the `who-sponsors` MCP server and ask "How fresh is the data?" once, so the connection is warm.
- [ ] Close other tabs, turn on Do Not Disturb, set browser zoom to 125%.

## 3. Live demo (slide 21, about 2 minutes)

1. **Open Roles page.** Type `data scientist` in *Title contains*, keep signal Strong + Some and location US + Unclear. Point at the signal column and the "LCAs, same SOC" column. Say: "Every open posting, ranked by whether this employer has actually filed H-1B for this kind of job."
2. **Employer Profile.** Go to `?employer=stripe`. Point at 569 certified H-1B LCAs, the wage-level chart, 2.86 average lottery entries, USCIS initial approval 100%, and "372 open postings in the US, plus 370 only outside the US".
3. **Claude Desktop.** Ask: *"Which employers sponsor data scientists in Chicago, and what do they pay?"* Expected: SOC 15-2051, 1,656 certified LCAs from 635 employers, median $119,558; TheMathCompany, PayPal, Deloitte, Google, Capital One. Other tested prompts and their answers: [`mcp_server/README.md`](../mcp_server/README.md).

If anything hangs for more than 20 seconds, switch to the backup video and keep talking over it.

## 4. Backup demo video (record Thursday night or Friday morning)

- macOS: `Cmd+Shift+5` → *Record Selected Portion*, choose the browser + Claude window, microphone on.
- Follow section 3 exactly, about 2 minutes. Save as `who_sponsors_demo.mov` to the shared drive, **not** to git (videos are large).
- Watch it once end to end before the presentation.

## 5. Friday rehearsal (morning)

- [ ] One full timed run with the real deck and the live demo; note anyone over time.
- [ ] Each presenter checks the numbers on their own slides against their stage doc.
- [ ] Decide who answers questions on each stage (the owner) and on the overall design (Hao).

## 6. Code freeze and submission (Friday 12:00)

- [ ] All PRs merged and CI green on `main` (GitHub Actions runs the tests, lint and secrets check on every push).
- [ ] Make the zip: `python scripts/make_submission_zip.py` checks for secrets, then writes `dist/who_sponsors_h1b_<commit>.zip` from the last commit (code, SQL, notebooks, slides, report and app; no data).
- [ ] Secrets check (done 2026-12-09, repeat after the last merge):
  `git log --all -p | grep -E 'BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,}'` returns nothing, and no `.env`, `*.p8` or data files are tracked (`git ls-files | grep -E '\.env$|\.p8$|\.parquet$|\.xlsx$'`).
- [ ] Tag the release:
  ```bash
  git checkout main && git pull
  git tag -a v1.0 -m "Final submission"
  git push origin v1.0
  ```
- [ ] Submit: repository link, `docs/report/final_report.pdf`, `docs/slides/who_sponsors_final.pptx`, and the demo video link (as the course asks).
- [ ] After grading: stop the Cloud SQL instance (`gcloud sql instances patch who-sponsors-mysql --activation-policy NEVER`), pause the Databricks job and the poller VM, and suspend the Snowflake warehouse.
