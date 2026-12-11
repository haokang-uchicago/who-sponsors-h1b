# Recording and submission checklist (issue #27)

Deck: [`docs/slides/who_sponsors_final.pptx`](slides/who_sponsors_final.pptx), 16 slides with speaker notes (rebuild with
`node docs/slides/make_slides.js`). Each speaker's script: [`docs/slides/script.md`](slides/script.md), generated from the same notes.
Report: [`docs/report/final_report.pdf`](report/final_report.pdf) (source `final_report.md`; rebuild with `python docs/report/make_report.py`).

The course asks for one recording of at most 15 minutes in which every member speaks. There is no in-class presentation.

## 1. Running order (about 11 minutes)

| Slides | Who | Time | Content |
|---|---|---|---|
| 1–6 | Xinyao | 3:47 | Opening: problem, architecture, sources; Stage 1 ingestion and streaming; posting EDA |
| 7–9 | Tingting | 2:10 | Stage 2: cleaning, employer crosswalk, raw LCA EDA, Cloud SQL |
| 10–12 | Junyisun | 2:05 | Stage 3: star schema, DOL reconciliation and 109 checks, performance and repeatability |
| 13–16 | Hao | 3:15 | Stage 4: query layer and app demo (slide 13), Claude demo (slide 14), three findings (slide 15), validation, limits and thank you (slide 16) |

The script gives a start time for every slide. Read it in your own words; keep the numbers as they are on the slides.

## 2. Before recording

- [ ] **Do not rebuild Snowflake.** The job-board stream stopped on 2026-12-08, so a rebuild adds nothing, and it empties the MART tables for about a minute. The app and Claude show the snapshot from the last poll (12,601 postings, DQ 105 pass / 4 warn / 0 fail).
- [ ] Start the app: `streamlit run app/Home.py`, open Home, and wait for the first Snowflake login (up to 2 minutes).
- [ ] Start Claude Desktop with the `who-sponsors` MCP server and ask "How fresh is this data?" once, so the connection is warm. Use the English interface.
- [ ] Never show `.env`, `~/.snowflake/`, a terminal with credentials, or Snowflake account settings on screen. Close other tabs and windows, turn on Do Not Disturb, and set browser zoom to 125%.

## 3. Recording

- One Zoom meeting with all four of us. Record to the cloud or to the computer; the presenter shares the screen.
- Hao shares the deck in presenter view; each speaker talks over their slides, and Hao advances on their cue ("next slide").
- **Slide 13, app demo (about 50 s).** Switch to the browser. On Open Roles, type `data scientist` in *Title contains*, keep signal Strong + Some and location US. Point at the signal column and "LCAs, same SOC". Then open Employer Profile for Stripe: 569 certified LCAs, the wage-level chart, 2.86 average lottery entries.
- **Slide 14, Claude demo (about 50 s).** Switch to Claude Desktop and ask: *"Is Stripe a good bet for H-1B sponsorship for a backend engineer?"* Expand the tool calls so the viewer sees `find_employer`, `employer_profile` and `list_open_roles`. Expected answer and other tested prompts: [`mcp_server/README.md`](../mcp_server/README.md).
- If a demo hangs for more than 20 seconds, go back to the slide (it has a screenshot of the same page) and keep talking.
- Watch the recording once end to end. It must be under 15:00 and every member must be heard. Re-record a section rather than editing numbers out.
- Export as MP4 (or share the Zoom cloud link). Keep it out of git.

## 4. Submission (due Friday 2026-12-11, 11:59 PM CT; one per team)

- [ ] All PRs merged and CI green on `main` (GitHub Actions runs the tests, lint and secrets check on every push).
- [ ] Make the zip: `python scripts/make_submission_zip.py` checks for secrets, then writes `dist/who_sponsors_h1b_<commit>.zip` from the last commit (code, SQL, notebooks, slides, report and app; no data).
- [ ] Tag the release:
  ```bash
  git checkout main && git pull
  git tag -a v1.0 -m "Final submission"
  git push origin v1.0
  ```
- [ ] On Canvas: the repository link (https://github.com/haokang-uchicago/who-sponsors-h1b), the zip, and the recording (MP4 or Zoom link). Check the submission page for any other required field before submitting.

## 5. After grading

Stop the Cloud SQL instance (`gcloud sql instances patch who-sponsors-mysql --activation-policy NEVER`), pause the Databricks job and the poller VM, and suspend the Snowflake warehouse.
