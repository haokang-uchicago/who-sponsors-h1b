# How we used AI

All four of us used Claude Code (Anthropic) as a coding and writing assistant. This page says what it did, how we checked it, and where it was wrong. The git history shows it too: commits written with Claude Code end with a `Co-Authored-By: Claude` line, and 28 ingestion commits made from Claude Code cloud sessions are authored as `Claude`.

| Stage | Owner | Commits with Claude Code | What Claude Code did |
|---|---|---|---|
| 1 · Ingest + stream | Xinyao Huang | 28 of 54 | Downloader, bronze converter, job-board poller, the event diff and the Structured Streaming notebook; the ingestion log and EDA script |
| 2 · Clean + match | Tingting Wang | 15 of 17 | PySpark cleaning, the crosswalk builder, the Cloud SQL schema and loader, the batch EDA |
| 3 · Warehouse + DQ | Junyisun Cai | 11 of 20 | Snowflake DDL, the star-schema build, serving views, the 109 data quality checks, the warehouse EDA |
| 4 · Serve | Hao Kang | 20 of 29 | The query layer, Streamlit app, MCP server, insight charts, report and slide generators, CI and the submission script |

## What we decided ourselves

The question, the audience, the choice of sources, the stage split and the data contracts between stages, the sponsorship signal's thresholds, and which findings to report. Each owner reviewed and merged their own stage; shared files needed a second person's review.

## How we checked AI output

We did not take a number on trust because Claude produced it. Every number in the report and slides traces to one of these:

- **Published totals.** LCA counts are reconciled with DOL's own statistics; FY2026 matches in every quarter ([dq_summary.md](dq_summary.md)).
- **A hand trace.** Three employers followed from raw file to Cloud SQL, Snowflake and the app ([trace_3_employers.md](trace_3_employers.md)).
- **Automated checks.** 57 unit tests run in CI on every push, and 109 data quality checks run after every warehouse build.
- **Answers checked against the warehouse.** We asked Claude Desktop the demo questions through our MCP server and compared every number with a direct Snowflake query before using a screenshot.

## Where it was wrong, and how we caught it

- **A state filter that dropped postings.** The first version of the location parser kept only the first state of a multi-city posting, so a Chicago role listed after Bellevue was missed. Found by checking a Claude answer against Snowflake; now a posting matches any state it lists.
- **Zero instead of unknown.** When a posting's state could not be parsed, the same-state LCA count came back as 0, which read as "never sponsored here". Found the same way; it is now recomputed from the parsed state and left empty when the state is unknown.
- **Guessing instead of saying it didn't know.** Asked which data quality checks were warnings, Claude guessed from the SQL file because the tool returned only counts. The tool now returns the check names.
- **Edge cases a reviewer found.** "Washington, D.C." was parsed as Washington State, and "Remote - TX" matched nothing because of a word-boundary regex. Junyisun found both in code review.
- **A headline that disagreed with the text.** A chart title said 96% where the report said 99%, because the two used different definitions. Fixed to one definition.
- **Non-repeatable rebuilds.** `MODE()` broke ties arbitrarily, so about 1,700 employers could change display name between builds. Found by hashing two consecutive builds.

## What we did not use AI for

No data was generated or altered by AI. Every row comes from the published sources or the job-board APIs, and outliers are kept as filed. Credentials stay in `.env` and `~/.snowflake/`, outside git; the app and MCP server use a read-only key-pair user, and a secrets check runs in CI.
