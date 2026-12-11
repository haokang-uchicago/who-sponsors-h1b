"""Who Sponsors? MCP server: lets Claude answer H-1B sponsorship questions from our Snowflake warehouse.

Tools (all read-only, role WHO_SPONSORS_RO):
  find_employer           - look up employers by name
  employer_profile        - one employer's H-1B record (LCAs, wage levels, USCIS approvals, open roles)
  list_open_roles         - open postings (as of the last poll) ranked by the employer's H-1B history for that kind of role
  who_sponsors_role       - which employers sponsor an occupation in a state/city, and at what wage
  data_status             - data coverage, freshness and data-quality results

Run (stdio):  python mcp_server/server.py
"""
from __future__ import annotations

import math
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import queries as q  # noqa: E402  (shared with the Streamlit app)

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

mcp = _Server(
    "who-sponsors",
    instructions=(
        "H-1B sponsorship data: DOL LCA filings FY2025-FY2026, USCIS approvals FY2021-FY2023, and open job postings "
        "from ~55 Greenhouse/Lever boards as of the last poll (a snapshot; data_status gives its date). An LCA is a filing, not a hire. Start with find_employer to get an "
        "employer_id, or who_sponsors_role for an occupation in a place. Always say which fiscal years a number covers."
    ),
)

SIGNAL_RANK = {s: i for i, s in enumerate(q.SIGNALS)}


def _clean(v):
    if v is None:
        return None
    if isinstance(v, Decimal):
        v = float(v)
    if isinstance(v, float):
        if math.isnan(v):
            return None
        return int(v) if v.is_integer() else round(v, 4)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if hasattr(v, "item"):  # numpy scalar
        return _clean(v.item())
    if hasattr(v, "isoformat"):  # pandas Timestamp
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    return v


def _records(df, cols=None) -> list[dict]:
    if cols:
        df = df[cols]
    return [{k: _clean(v) for k, v in r.items()} for r in df.to_dict("records")]


@mcp.tool()
def find_employer(name: str, limit: int = 10) -> list[dict]:
    """Find employers whose name contains `name` (case-insensitive), biggest H-1B sponsors first.

    Returns employer_id (use it in the other tools), name, HQ state, whether we poll its job board,
    certified H-1B LCAs (FY2025-FY2026) and USCIS initial approval rate (FY2021-FY2023).
    """
    return _records(q.search_employers(name, min(max(limit, 1), 50)))


@mcp.tool()
def employer_profile(employer_id: str) -> dict:
    """One employer's H-1B sponsorship record.

    Includes certified LCAs by fiscal year, new-employment LCAs, top 3 occupations, median offered vs prevailing
    wage, wage-level shares (Level I-IV; under wage-weighted selection Level I = 1 lottery entry, IV = 4),
    USCIS approvals/denials, and, if we poll its job board, how many roles are open now by sponsorship signal.
    Get employer_id from find_employer.
    """
    p = q.employer_profile(employer_id)
    if p is None:
        hits = q.search_employers(employer_id, 5)
        return {"error": f"No employer with id '{employer_id}'.", "did_you_mean": _records(hits, ["employer_id", "employer_name"])}
    p.pop("employer_key", None)
    if p.get("has_job_board"):
        roles = q.open_roles(employer_id=employer_id, limit=5000, scopes=q.LOCATION_SCOPES)
        us = roles[roles["location_scope"] != "OUTSIDE_US"]
        p["open_roles_now"] = int(len(us))
        p["open_roles_outside_us"] = int(len(roles) - len(us))
        p["open_roles_by_signal"] = us["sponsorship_signal"].value_counts().to_dict()
        p["open_roles_note"] = "open_roles_now counts postings in the US or with no stated place; outside-US ones are separate."
    return _clean(p)


@mcp.tool()
def list_open_roles(
    keyword: str = "",
    employer_id: str = "",
    state: str = "",
    min_signal: str = "SOME",
    limit: int = 25,
    include_outside_us: bool = False,
) -> dict:
    """Open job postings, ranked by how often the employer filed H-1B LCAs for the same occupation.

    keyword: text in the job title (e.g. "data scientist"). employer_id: from find_employer. state: 2-letter code
    (parsed from the location; "Remote - US" has no state, so leave it empty for the widest search).
    min_signal: weakest signal to include, one of STRONG, SOME, WEAK, NONE (STRONG = 10+ certified LCAs for the same
    SOC at that employer). Postings that say they will not sponsor are always excluded.
    include_outside_us: the boards are global; by default postings located only outside the US are left out,
    because H-1B applies to US jobs. location_scope is US, UNCLEAR (e.g. "Hybrid") or OUTSIDE_US.
    """
    min_signal = (min_signal or "SOME").upper()
    if min_signal not in SIGNAL_RANK or min_signal == "SAYS_NO_SPONSORSHIP":
        return {"error": "min_signal must be one of STRONG, SOME, WEAK, NONE"}
    signals = q.SIGNALS[: SIGNAL_RANK[min_signal] + 1]
    limit = min(max(limit, 1), 100)
    scopes = q.LOCATION_SCOPES if include_outside_us else q.DEFAULT_SCOPES
    state_v = (state or "").upper() or None
    df = q.open_roles(keyword, employer_id or None, state_v, signals, limit, scopes)
    cols = ["employer_id", "employer_name", "title", "location_raw", "location_scope", "work_state", "sponsorship_signal", "mapped_soc_title",
            "employer_lca_same_soc", "employer_lca_same_soc_state", "median_wage_same_soc", "share_level_3_4_same_soc",
            "initial_approval_rate", "first_seen_at", "source", "slug", "job_id"]
    out = {"count": int(len(df)), "truncated": len(df) == limit, "signal_meaning": q.SIGNAL_HELP}
    if out["truncated"]:  # say how many there are, per employer, so the answer is not limited to the first page
        by_emp = q.open_roles_by_employer_for(keyword, employer_id or None, state_v, signals, scopes)
        out["total_matching"] = int(by_emp["roles"].sum())
        out["matching_by_employer"] = _records(by_emp)
    out["field_notes"] = {
        "employer_lca_same_soc_state": "certified H-1B LCAs for this SOC in work_state; null when the state is unknown",
        "share_level_3_4_same_soc": "share of Level III-IV among this SOC's LCAs with a reported wage level",
    }
    out["roles"] = _records(df, cols)
    return out


@mcp.tool()
def who_sponsors_role(role: str, state: str = "", city: str = "", limit: int = 15) -> dict:
    """Which employers filed certified H-1B LCAs for a role in a place, with wages and wage levels.

    role: a job title or occupation, e.g. "data scientist", "software engineer", or a SOC code like "15-2051".
    state: 2-letter code (optional). city: worksite city (optional, needs no state but is clearer with one).
    Returns the matched SOC occupation, market totals (LCAs, employers, wage percentiles, Level I-IV mix),
    and the top sponsoring employers with their median wage and open roles for that SOC.
    """
    occ = q.find_occupations(role, 5)
    if occ.empty:
        return {"error": f"No occupation matches '{role}'. Try a broader word."}
    soc = occ.iloc[0]
    state_v = (state or "").upper() or None
    city_v = (city or "").strip() or None
    summary = q.role_place_summary(soc["soc_code"], state_v, city_v)
    top = q.sponsors_for_role(soc["soc_code"], state_v, city_v, min(max(limit, 1), 50))
    out = {
        "occupation": {"soc_code": soc["soc_code"], "soc_title": soc["soc_title"]},
        "other_matching_occupations": _records(occ.iloc[1:], ["soc_code", "soc_title", "certified_lcas"]),
        "place": {"state": state_v, "city": city_v},
        "fiscal_years": "FY2025-FY2026 (certified H-1B LCAs)",
        "summary": _clean(summary),
        "top_sponsors": _records(top),
    }
    if not summary.get("certified_lcas") and city_v:
        out["hint"] = "No filings for that city. Check the spelling, or try the state only."
        out["top_cities_for_role"] = _records(q.cities_for(soc["soc_code"], state_v, 10))
    return out


@mcp.tool()
def data_status() -> dict:
    """What data the warehouse holds, how fresh the job postings are, and the latest data-quality results."""
    o = q.overview()
    dq = q.dq_checks()
    not_passing = dq[dq["status"] != "PASS"]
    return _clean({
        **o,
        "dq_run_at": dq["run_at"].max() if len(dq) else None,
        "dq_not_passing": _records(not_passing, ["status", "check_group", "check_name", "object_name", "expected", "actual", "detail"]),
        "dq_rules": "FAIL stops the build: empty tables, duplicate or orphan keys, file-to-table row counts, nulls in key "
                    "columns, fiscal years out of range, and DOL reconciliation gaps over 2%. WARN: gaps up to 2%, "
                    "optional fields missing above a threshold, unknown wage levels, unmapped posting titles.",
        "note": "LCA = Labor Condition Application (a filing, not a hire). USCIS data lag the LCA data.",
    })


if __name__ == "__main__":
    mcp.run()
