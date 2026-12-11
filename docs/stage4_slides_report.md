# Stage 4: Analytics and serving (Hao Kang)

Draft text for the slides (3 slides) and the report section. Numbers come from the Snowflake serving views on 2026-12-09
(postings as of 2026-12-08 00:45 PT) and from `docs/figures/README.md`.

## Slide 1: What I built
- **Goal:** answer the project question for a student in seconds, from the same numbers the warehouse checks.
- **One query layer, two front ends:** `app/queries.py` holds every SQL query. The Streamlit app and the MCP server both import it, so they can never disagree.
- **Streamlit app, 4 pages:**
  - *Employer Profile*: filings by year and quarter, wage-level mix and lottery weight, top occupations, USCIS approvals, open roles.
  - *Open Roles*: every open US posting from the last poll, ranked by the employer's H-1B record for that occupation.
  - *Who Sponsors This Role*: pick an occupation and a city, and see who files for it and at what wage.
  - *Data Quality*: our counts against DOL's, and all 109 pipeline checks.
- **MCP server, 5 tools for Claude:** `find_employer`, `employer_profile`, `list_open_roles`, `who_sponsors_role`, `data_status`. Read-only role, key-pair auth, JSON-safe output.
- **3 insight charts** for the report, made by one script from the same queries.

Speaker notes: show the Open Roles page, then ask Claude the Chicago data scientist question live.

## Slide 2: What was hard and how I solved it
| Problem | Fix |
|---|---|
| The job boards are global: 4,387 of 12,601 open postings are only outside the US (London, Bengaluru, Toronto...), and the view's state column was filled for only 3,349 postings and misread "Pune, IN" as Indiana | A location classifier on the raw text: US place names first, then foreign ones, then state codes. It labels each posting US, OUTSIDE_US or UNCLEAR and parses the state. Outside-US postings are hidden by default; 6,319 US postings now have a state, up from 3,349 |
| "Software engineer" matched a tiny SOC code first | Rank occupations by how many LCA job titles match, plus the SOC title match weighted by volume: now it picks 15-1252 Software Developers |
| The app and Claude must give the same answer | Shared query module; the trace numbers (Stripe 569, Databricks 1,028, Cognizant 18,113) are identical in both |
| Snowflake returns VARIANT as JSON text and NUMBER as Decimal | Parse in the query layer; `_clean()` turns every value into JSON-safe types for MCP |
| The MCP SDK renamed FastMCP to MCPServer in version 2 | Import with a fallback, so the server runs on mcp 1.x and 2.x |
| First Snowflake login can take up to 2 minutes | One kept-alive connection per process and a 15-minute cache (the polling interval); open the app before the demo |

## Slide 3: Results
- **The app answers the question:** 8,214 open US postings (or with no stated place) from 54 employers; 99% (8,099) are at employers with certified H-1B LCAs, but only 39% (3,208) at employers with 10+ certified LCAs for the same occupation.
- **Insight 1:** among the 15 largest sponsors, the average lottery weight ranges from 2.16 entries (Amazon) to 3.44 (NVIDIA). Infosys and TCS file 70–84% at Level II and almost none at Level I.
- **Also found:** half of Stripe's and Databricks' open postings are outside the US (Stripe 370 of 742, Databricks 408 of 838).
- **Insight 3:** the same job (Software Developers) has a median H-1B wage of $197,101 in San Francisco and $114,754 in Irving, TX: 72% more.
- **Verified:** app numbers match Snowflake and Cloud SQL for the 3 traced employers; 5 MCP tools tested over stdio with 4 demo prompts; 4 offline MCP tests pass.

## Report section (paragraph form)
The serving stage turns the warehouse into answers. All SQL lives in one module, `app/queries.py`, which connects to Snowflake as a
read-only service user with key-pair authentication and keeps one connection open per process. The Streamlit app and the MCP server
both import this module, so a number shown in the app and a number Claude quotes come from the same query. The app has four pages.
The employer profile shows certified H-1B LCAs by fiscal year and quarter, the Level I–IV wage mix and the resulting average lottery
weight, the top occupations, the median offered wage against the prevailing wage, USCIS approvals, and the employer's open roles.
The open-roles page lists every open posting with its employer's record for the same occupation and a sponsorship signal from
`STRONG` to `NONE`. A third page starts from an occupation and a place and lists who sponsors it and at what wage. The data quality
page shows the reconciliation with DOL and every automated check. Results are cached for 15 minutes, the same interval as the
streaming job.

The MCP server exposes five tools to Claude: finding an employer, an employer's full profile, open roles filtered by keyword, state
and minimum signal, sponsors for a role in a city, and a data-status tool that reports freshness, coverage and the DQ result. Tool
descriptions tell Claude which fiscal years each number covers and that an LCA is a filing, not a hire. The tools were tested
end to end over stdio with the demo prompts in `mcp_server/README.md`.

The hardest problem in this stage was a data issue that only showed up when real answers were read. The polled job boards are
global, and 4,387 of the 12,601 open postings are located only outside the US, where an H-1B does not apply. The warehouse view
parsed a state for only 3,349 postings, and it read "Pune, IN" as Indiana and "Toronto, ON, CA" as California. The query layer now
classifies each posting's raw location text: US city, state and country names first, then foreign place names, then bare state
codes. A posting that lists any US place counts as US. Outside-US postings are hidden by default in both the app and the MCP server,
and 6,319 US postings now have a state for the state filter, up from 3,349. A second problem was matching a free-text role
to an occupation code: a naive match on "software engineer" picked a small SOC code first, so occupations are now ranked by how many
LCA job titles match, weighted by volume.

Three insight charts are produced by one script from the same queries (`app/make_insight_charts.py`). Among the 15 largest sponsors,
the average lottery weight under wage-weighted selection ranges from 2.16 entries per registration (Amazon) to 3.44 (NVIDIA). Of the
8,214 open US postings, 99% are at employers with certified H-1B LCAs, but only 39% are at employers with ten or more certified LCAs
for the same occupation. For the same occupation, Software Developers, the median certified H-1B wage is $197,101 in San Francisco and
$114,754 in Irving, Texas, 72% more.

Limitations: the location classifier is rule-based and leaves 694 postings as unclear (for example "Hybrid"); the title-to-SOC mapping
is approximate; and the first Snowflake connection can take up to two minutes, so the app should be opened before a demo.
