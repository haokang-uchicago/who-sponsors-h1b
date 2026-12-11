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
| 13–16 | Hao | 3:05 | Stage 4: query layer and the app (slide 13), Claude through MCP (slide 14), three findings (slide 15), validation, limits and thank you (slide 16) |

The script gives a start time for every slide. Read it in your own words; keep the numbers as they are on the slides.

## 2. Before recording

- [ ] **Do not rebuild Snowflake.** The job-board stream stopped on 2026-12-08, so a rebuild adds nothing, and it empties the MART tables for about a minute.
- [ ] Hao opens the deck in PowerPoint (or Keynote) in presenter view, so the notes are on his screen. There is no live demo: slides 13 and 14 show the app and Claude as screenshots.
- [ ] Close other tabs and windows and turn on Do Not Disturb. Never show `.env`, `~/.snowflake/` or a terminal with credentials on screen.

## 3. Recording

- One Zoom meeting with all four of us. Record to the cloud or to the computer.
- Hao shares the PowerPoint window; each speaker talks over their slides, and Hao advances on their cue ("next slide").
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
