"""Read-only queries against the Snowflake serving layer (WHO_SPONSORS.MART).

Shared by the Streamlit app (app/) and the MCP server (mcp_server/), so both always show the same numbers.
Every function returns a pandas DataFrame (or a dict) with lower-case column names.

Connection settings come from the repo's .env (see .env.example). Use role WHO_SPONSORS_RO.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import logging

import pandas as pd

logging.getLogger("snowflake").setLevel(logging.WARNING)  # the connector logs every query at INFO

REPO = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
except ImportError:
    pass

# Sponsorship signals from MART.V_OPEN_ROLES_WITH_HISTORY, strongest first.
SIGNALS = ["STRONG", "SOME", "WEAK", "NONE", "SAYS_NO_SPONSORSHIP"]
SIGNAL_HELP = {
    "STRONG": "10+ certified H-1B LCAs at this employer for the same occupation (SOC)",
    "SOME": "some certified H-1B LCAs for the same SOC, or 10+ overall",
    "WEAK": "at least one certified H-1B LCA, but not for this kind of role",
    "NONE": "no certified H-1B LCA in FY2025-FY2026",
    "SAYS_NO_SPONSORSHIP": "the posting text says the employer will not sponsor",
}

_conn = None
_lock = threading.Lock()


def _path(value: str | None) -> str | None:
    return os.path.expanduser(os.path.expandvars(value)) if value else value


def connect():
    """Open (once) and return a Snowflake connection using key-pair auth when a key file is set."""
    global _conn
    with _lock:
        if _conn is not None and not _conn.is_closed():
            return _conn
        import snowflake.connector

        env = os.environ.get
        params = dict(
            account=env("SNOWFLAKE_ACCOUNT"),
            user=env("SNOWFLAKE_USER"),
            role=env("SNOWFLAKE_ROLE", "WHO_SPONSORS_RO"),
            warehouse=env("SNOWFLAKE_WAREHOUSE", "WHO_SPONSORS_WH"),
            database=env("SNOWFLAKE_DATABASE", "WHO_SPONSORS"),
            schema=env("SNOWFLAKE_SCHEMA", "MART"),
            client_session_keep_alive=True,
            application="who_sponsors_app",
        )
        key_file = _path(env("SNOWFLAKE_PRIVATE_KEY_FILE"))
        if key_file:
            params.update(authenticator="SNOWFLAKE_JWT", private_key_file=key_file)
        else:
            params["password"] = env("SNOWFLAKE_PASSWORD")
        missing = [k for k in ("account", "user") if not params.get(k)]
        if missing:
            raise RuntimeError(f"Missing Snowflake settings in .env: {', '.join('SNOWFLAKE_' + m.upper() for m in missing)}")
        _conn = snowflake.connector.connect(**params)
        return _conn


def run(sql: str, params: dict | None = None) -> pd.DataFrame:
    """Run a query with pyformat parameters (%(name)s) and return a DataFrame with lower-case columns."""
    cur = connect().cursor()
    try:
        cur.execute(sql, params or {})
        cols = [d[0].lower() for d in cur.description]
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    finally:
        cur.close()
    for c in df.columns:  # Snowflake NUMBER(scale>0) arrives as Decimal
        if df[c].dtype == object and len(df) and df[c].map(lambda v: type(v).__name__ == "Decimal").any():
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def _json(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    return json.loads(value) if isinstance(value, str) else value


def _like(text: str | None) -> str | None:
    text = (text or "").strip()
    return f"%{text}%" if text else None


# ---------------------------------------------------------------- employers

def search_employers(text: str = "", limit: int = 20, only_with_board: bool = False) -> pd.DataFrame:
    """Employers whose name or id contains `text`, biggest H-1B sponsors first."""
    return run(
        """
        SELECT employer_id, employer_name, hq_state, has_job_board, platform, slug,
               lca_certified_total, initial_approval_rate
        FROM V_EMPLOYER_SPONSOR_PROFILE
        WHERE (%(like)s IS NULL OR employer_name ILIKE %(like)s OR employer_id ILIKE %(like)s)
          AND (NOT %(board)s OR has_job_board)
        ORDER BY lca_certified_total DESC NULLS LAST, employer_name
        LIMIT %(limit)s
        """,
        {"like": _like(text), "board": only_with_board, "limit": int(limit)},
    )


def employer_profile(employer_id: str) -> dict | None:
    """One row of V_EMPLOYER_SPONSOR_PROFILE as a dict, with lca_by_fy and top_soc_codes parsed."""
    df = run("SELECT * FROM V_EMPLOYER_SPONSOR_PROFILE WHERE employer_id = %(id)s", {"id": employer_id})
    if df.empty:
        return None
    row = df.iloc[0].to_dict()
    row["lca_by_fy"] = {int(k): v for k, v in (_json(row.get("lca_by_fy")) or {}).items()}
    row["top_soc_codes"] = _json(row.get("top_soc_codes")) or []
    return {k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in row.items()}


def employer_lca_by_quarter(employer_id: str) -> pd.DataFrame:
    """Certified H-1B LCAs per fiscal quarter, split by wage level."""
    return run(
        """
        SELECT f.fiscal_year, f.fiscal_quarter, COALESCE(f.wage_level, 'Unknown') AS wage_level, COUNT(*) AS lcas
        FROM FACT_LCA f JOIN DIM_EMPLOYER e ON e.employer_key = f.employer_key
        WHERE e.employer_id = %(id)s AND f.visa_class = 'H-1B' AND f.is_certified
        GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
        """,
        {"id": employer_id},
    )


# ---------------------------------------------------------------- open roles

def open_roles(
    keyword: str = "",
    employer_id: str | None = None,
    state: str | None = None,
    signals: list[str] | None = None,
    limit: int = 500,
) -> pd.DataFrame:
    """Open postings with the employer's H-1B history for that kind of role."""
    signals = signals or SIGNALS
    return run(
        f"""
        SELECT employer_id, employer_name, title, location_raw, posting_city, posting_state,
               sponsorship_signal, mapped_soc_title, employer_lca_same_soc, employer_lca_same_soc_state,
               employer_lca_total, median_wage_same_soc, share_level_3_4_same_soc, initial_approval_rate,
               salary_min, salary_max, mentions_no_sponsorship, first_seen_at, source, slug, job_id
        FROM V_OPEN_ROLES_WITH_HISTORY
        WHERE (%(kw)s IS NULL OR title ILIKE %(kw)s)
          AND (%(emp)s IS NULL OR employer_id = %(emp)s)
          AND (%(state)s IS NULL OR posting_state = %(state)s)
          AND sponsorship_signal IN ({", ".join(f"%(s{i})s" for i in range(len(signals)))})
        ORDER BY DECODE(sponsorship_signal, 'STRONG', 1, 'SOME', 2, 'WEAK', 3, 'NONE', 4, 5),
                 employer_lca_same_soc DESC NULLS LAST, first_seen_at DESC
        LIMIT %(limit)s
        """,
        {"kw": _like(keyword), "emp": employer_id or None, "state": state or None, "limit": int(limit),
         **{f"s{i}": s for i, s in enumerate(signals)}},
    )


def open_role_states() -> list[str]:
    df = run("SELECT DISTINCT posting_state FROM V_OPEN_ROLES_WITH_HISTORY WHERE posting_state IS NOT NULL ORDER BY 1")
    return df["posting_state"].tolist()


def open_roles_by_signal() -> pd.DataFrame:
    return run("SELECT sponsorship_signal, COUNT(*) AS roles FROM V_OPEN_ROLES_WITH_HISTORY GROUP BY 1")


def open_roles_by_employer() -> pd.DataFrame:
    """Per polled employer: open roles, and how many have a STRONG or SOME signal."""
    return run(
        """
        SELECT employer_id, employer_name, COUNT(*) AS open_roles,
               COUNT_IF(sponsorship_signal IN ('STRONG', 'SOME')) AS roles_with_history,
               COUNT_IF(sponsorship_signal = 'SAYS_NO_SPONSORSHIP') AS says_no_sponsorship,
               MAX(employer_lca_total) AS employer_lca_total
        FROM V_OPEN_ROLES_WITH_HISTORY GROUP BY 1, 2 ORDER BY open_roles DESC
        """
    )


# ---------------------------------------------------------------- role x place

def find_occupations(text: str = "", limit: int = 15) -> pd.DataFrame:
    """SOC occupations matching `text` (in the SOC title or in LCA job titles), most H-1B LCAs first."""
    return run(
        """
        WITH m AS (
          SELECT o.soc_code, o.soc_title, COUNT(*) AS certified_lcas,
                 COUNT_IF(f.job_title ILIKE %(like)s) AS title_matches,
                 MAX(IFF(o.soc_title ILIKE %(like)s OR o.soc_code = %(raw)s, 1, 0)) AS soc_match
          FROM FACT_LCA f JOIN DIM_OCCUPATION o ON o.occupation_key = f.occupation_key
          WHERE f.visa_class = 'H-1B' AND f.is_certified
          GROUP BY 1, 2
        )
        SELECT soc_code, soc_title, certified_lcas, title_matches FROM m
        WHERE %(like)s IS NULL OR soc_match = 1 OR title_matches >= 20
        ORDER BY IFF(%(like)s IS NULL, certified_lcas, title_matches + soc_match * certified_lcas) DESC, certified_lcas DESC
        LIMIT %(limit)s
        """,
        {"like": _like(text), "raw": (text or "").strip(), "limit": int(limit)},
    )


def cities_for(soc_code: str, state: str | None = None, limit: int = 40) -> pd.DataFrame:
    return run(
        """
        SELECT g.state, g.city, COUNT(*) AS certified_lcas
        FROM FACT_LCA f JOIN DIM_OCCUPATION o ON o.occupation_key = f.occupation_key
                        JOIN DIM_GEO g ON g.geo_key = f.geo_key
        WHERE f.visa_class = 'H-1B' AND f.is_certified AND o.soc_code = %(soc)s
          AND (%(state)s IS NULL OR g.state = %(state)s)
        GROUP BY 1, 2 ORDER BY 3 DESC LIMIT %(limit)s
        """,
        {"soc": soc_code, "state": state or None, "limit": int(limit)},
    )


def _place_filter() -> str:
    return """f.visa_class = 'H-1B' AND f.is_certified AND o.soc_code = %(soc)s
          AND (%(state)s IS NULL OR g.state = %(state)s)
          AND (%(city)s IS NULL OR UPPER(g.city) = UPPER(%(city)s))"""


def sponsors_for_role(soc_code: str, state: str | None = None, city: str | None = None, limit: int = 25) -> pd.DataFrame:
    """Employers with the most certified H-1B LCAs for one SOC in a state/city, with wages and open roles."""
    return run(
        f"""
        WITH lca AS (
          SELECT e.employer_id, e.name AS employer_name, e.platform, f.offered_wage_annual, f.wage_level
          FROM FACT_LCA f
          JOIN DIM_EMPLOYER e ON e.employer_key = f.employer_key
          JOIN DIM_OCCUPATION o ON o.occupation_key = f.occupation_key
          LEFT JOIN DIM_GEO g ON g.geo_key = f.geo_key
          WHERE {_place_filter()}
        ), roles AS (
          SELECT employer_id, COUNT(*) AS open_roles_same_soc
          FROM V_OPEN_ROLES_WITH_HISTORY WHERE mapped_soc_code = %(soc)s GROUP BY 1
        )
        SELECT l.employer_id, ANY_VALUE(l.employer_name) AS employer_name, COUNT(*) AS certified_lcas,
               MEDIAN(l.offered_wage_annual) AS median_wage,
               AVG(IFF(l.wage_level IN ('III', 'IV'), 1, 0)) AS share_level_3_4,
               ANY_VALUE(l.platform) IS NOT NULL AS has_job_board,
               COALESCE(ANY_VALUE(r.open_roles_same_soc), 0) AS open_roles_same_soc
        FROM lca l LEFT JOIN roles r ON r.employer_id = l.employer_id
        GROUP BY l.employer_id ORDER BY certified_lcas DESC LIMIT %(limit)s
        """,
        {"soc": soc_code, "state": state or None, "city": city or None, "limit": int(limit)},
    )


def role_place_summary(soc_code: str, state: str | None = None, city: str | None = None) -> dict:
    """Market-wide numbers for one SOC in a place: LCAs, employers, wage percentiles, wage level mix."""
    df = run(
        f"""
        SELECT COUNT(*) AS certified_lcas, COUNT(DISTINCT f.employer_key) AS employers,
               PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY f.offered_wage_annual) AS wage_p25,
               MEDIAN(f.offered_wage_annual) AS wage_median,
               PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY f.offered_wage_annual) AS wage_p75,
               AVG(IFF(f.wage_level = 'I', 1, 0)) AS share_level_i,
               AVG(IFF(f.wage_level = 'II', 1, 0)) AS share_level_ii,
               AVG(IFF(f.wage_level = 'III', 1, 0)) AS share_level_iii,
               AVG(IFF(f.wage_level = 'IV', 1, 0)) AS share_level_iv
        FROM FACT_LCA f
        JOIN DIM_OCCUPATION o ON o.occupation_key = f.occupation_key
        LEFT JOIN DIM_GEO g ON g.geo_key = f.geo_key
        WHERE {_place_filter()}
        """,
        {"soc": soc_code, "state": state or None, "city": city or None},
    )
    row = df.iloc[0].to_dict()
    return {k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in row.items()}


# ---------------------------------------------------------------- data quality & freshness

def dq_checks() -> pd.DataFrame:
    return run("SELECT * FROM V_DQ_CHECKS_LATEST ORDER BY status DESC, check_group, check_name")


def dq_reconciliation() -> pd.DataFrame:
    return run(
        """
        SELECT fiscal_year, fiscal_quarter, metric, dol_published, staging_value, mart_value,
               diff_staging_vs_dol, pct_diff_staging_vs_dol, status
        FROM V_DQ_RECONCILIATION
        WHERE status <> 'NOT_LOADED'
        ORDER BY fiscal_year, fiscal_quarter, metric
        """
    )


def overview() -> dict:
    """Headline numbers and data freshness for the home page and the MCP data_status tool."""
    df = run(
        """
        SELECT
          (SELECT COUNT(*) FROM V_OPEN_ROLES_WITH_HISTORY) AS open_roles,
          (SELECT COUNT(DISTINCT employer_id) FROM V_OPEN_ROLES_WITH_HISTORY) AS polled_employers,
          (SELECT COUNT_IF(sponsorship_signal IN ('STRONG', 'SOME')) FROM V_OPEN_ROLES_WITH_HISTORY) AS roles_with_history,
          (SELECT MAX(last_event_at) FROM V_OPEN_ROLES_WITH_HISTORY) AS postings_as_of,
          (SELECT COUNT(*) FROM FACT_LCA WHERE visa_class = 'H-1B' AND is_certified) AS certified_h1b_lcas,
          (SELECT COUNT_IF(lca_certified_total > 0) FROM V_EMPLOYER_SPONSOR_PROFILE) AS sponsoring_employers,
          (SELECT MIN(fiscal_year) || '-' || MAX(fiscal_year) FROM FACT_LCA) AS lca_fiscal_years,
          (SELECT MIN(fiscal_year) || '-' || MAX(fiscal_year) FROM FACT_USCIS_OUTCOME) AS uscis_fiscal_years,
          (SELECT COUNT_IF(status = 'PASS') FROM V_DQ_CHECKS_LATEST) AS dq_pass,
          (SELECT COUNT_IF(status = 'WARN') FROM V_DQ_CHECKS_LATEST) AS dq_warn,
          (SELECT COUNT_IF(status = 'FAIL') FROM V_DQ_CHECKS_LATEST) AS dq_fail
        """
    )
    return df.iloc[0].to_dict()
