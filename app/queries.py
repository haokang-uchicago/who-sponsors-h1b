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


# ---------------------------------------------------------------- posting location (US or not)
# Postings come from global job boards, so many are outside the US and irrelevant for H-1B. The view's
# POSTING_STATE is filled for only about a quarter of postings ("San Francisco, California, United States"
# has none) and misreads some foreign ones ("Pune, IN" as Indiana, "Toronto, ON, CA" as California), so we
# classify LOCATION_RAW here: US, OUTSIDE_US, or UNCLEAR ("Hybrid", "Distributed"). Order matters: US place
# names first, then foreign ones, then bare state codes. A posting that lists any US place counts as US.
# The app and MCP server hide OUTSIDE_US by default.

_STATES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas", "CA": "california", "CO": "colorado",
    "CT": "connecticut", "DE": "delaware", "DC": "district of columbia", "FL": "florida", "GA": "georgia",
    "HI": "hawaii", "ID": "idaho", "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas",
    "KY": "kentucky", "LA": "louisiana", "ME": "maine", "MD": "maryland", "MA": "massachusetts",
    "MI": "michigan", "MN": "minnesota", "MS": "mississippi", "MO": "missouri", "MT": "montana",
    "NE": "nebraska", "NV": "nevada", "NH": "new hampshire", "NJ": "new jersey", "NM": "new mexico",
    "NY": "new york", "NC": "north carolina", "ND": "north dakota", "OH": "ohio", "OK": "oklahoma",
    "OR": "oregon", "PA": "pennsylvania", "RI": "rhode island", "SC": "south carolina", "SD": "south dakota",
    "TN": "tennessee", "TX": "texas", "UT": "utah", "VT": "vermont", "VA": "virginia", "WA": "washington",
    "WV": "west virginia", "WI": "wisconsin", "WY": "wyoming",
}
_CITIES = {  # big US job markets that boards often list without a state
    "CA": "san francisco|sf bay area|bay area|los angeles|mountain view|palo alto|sunnyvale|santa clara|san jose|"
          "menlo park|san mateo|redwood city|foster city|emeryville|oakland|berkeley|san diego|irvine|santa monica|"
          "cupertino|south san francisco|san bruno|newark, ca",
    "NY": "nyc|new york city|brooklyn|manhattan",
    "WA": "seattle|redmond|bellevue|kirkland",
    "IL": "chicago",
    "TX": "austin|dallas|houston|san antonio|plano|irving",
    "MA": "boston|somerville",
    "DC": "washington,? d\\.?c\\.?",
    "CO": "denver|boulder",
    "GA": "atlanta",
    "FL": "miami|tampa|orlando",
    "PA": "pittsburgh|philadelphia",
    "AZ": "phoenix|scottsdale|tempe",
    "UT": "salt lake city|lehi",
    "NC": "raleigh|durham|charlotte",
    "MN": "minneapolis",
    "TN": "nashville",
    "OR": "portland",
    "MI": "detroit|ann arbor",
    "NJ": "jersey city|hoboken",
    "VA": "arlington|reston|mclean|herndon|tysons",
    "OH": "columbus",
    "MO": "st\\.? louis|kansas city",
}
_US_WORDS = "united states|usa|u\\.s\\.?a?\\.?|us|north america|" + "|".join(_STATES.values()) + "|" + "|".join(_CITIES.values())
_ABBR = "|".join(a for a in _STATES if a != "IN")  # ", IN" is also how boards write India
_NON_US = (
    "canada|toronto|vancouver|montreal|ontario|mexico|brazil|sao paulo|são paulo|argentina|buenos aires|colombia|"
    "bogota|chile|costa rica|latam|united kingdom|uk|england|scotland|london|manchester|edinburgh|ireland|dublin|"
    "cork|belfast|france|paris|germany|berlin|munich|netherlands|amsterdam|spain|madrid|barcelona|portugal|lisbon|"
    "italy|milan|switzerland|zurich|sweden|stockholm|denmark|copenhagen|norway|oslo|finland|helsinki|belgium|"
    "brussels|austria|vienna|poland|warsaw|krakow|czech|prague|romania|bucharest|hungary|budapest|greece|"
    "athens|turkey|istanbul|ukraine|serbia|estonia|lithuania|luxembourg|emea|europe|israel|tel aviv|"
    "india|bengaluru|bangalore|hyderabad|pune|gurugram|gurgaon|mumbai|delhi|noida|chennai|ind|singapore|japan|"
    "tokyo|osaka|korea|seoul|china|shanghai|beijing|shenzhen|hong kong|taiwan|taipei|philippines|manila|"
    "vietnam|indonesia|jakarta|malaysia|kuala lumpur|thailand|bangkok|apac|australia|sydney|melbourne|"
    "new zealand|auckland|latin america|south america|frankfurt|hamburg|zürich|croatia|zagreb|iceland|reykjavík|"
    "kuwait|saudi|king abdullah|riyadh|dubai|uae|abu dhabi|qatar|egypt|south africa|nigeria|kenya"
)


def _lit(pattern: str) -> str:
    """A regex as a Snowflake string literal."""
    return "'" + pattern.replace("\\", "\\\\").replace("'", "''") + "'"


def _rx(pattern: str) -> str:
    """A Snowflake literal for REGEXP_LIKE, matching `pattern` as a whole word anywhere in the text."""
    return _lit(".*\\b(" + pattern + ")\\b.*")


# "Washington, D.C." also contains the state name "washington", so DC is checked first and stripped before
# matching state names in the state filter.
_DC = "washington,?\\s*d\\.?\\s?c\\.?|district of columbia"
# State codes next to a dash ("Remote - TX", "TX - Austin"). A dash is not a word character, so `\\b` cannot
# anchor these; use "not a letter" instead.
_DASH_BEFORE = "(^|[^A-Za-z])(" + _ABBR + ")\\s*-"
_DASH_AFTER = "-\\s*(" + _ABBR + ")([^A-Za-z]|$)"


LOCATION_SCOPE_SQL = f"""CASE
    WHEN REGEXP_LIKE(location_raw, {_rx(_US_WORDS)}, 'i') THEN 'US'
    WHEN REGEXP_LIKE(location_raw, {_rx(_NON_US)}, 'i') THEN 'OUTSIDE_US'
    WHEN REGEXP_LIKE(location_raw, {_rx(",\\s*(" + _ABBR + ")")}, 'c') THEN 'US'
    WHEN REGEXP_LIKE(location_raw, {_lit("(.*" + _DASH_BEFORE + ".*)|(.*" + _DASH_AFTER + ".*)")}, 'c') THEN 'US'
    WHEN posting_state IS NOT NULL AND posting_state <> 'IN' THEN 'US'
    ELSE 'UNCLEAR' END"""

# First match wins: ", TX", then "TX -", then "- TX", then DC, then state names, then big cities.
_STATE_SQL = (
    "COALESCE(\n"
    f"    REGEXP_SUBSTR(location_raw, {_lit(',\\s*(' + _ABBR + ')\\b')}, 1, 1, 'ce', 1),\n"
    f"    REGEXP_SUBSTR(location_raw, {_lit(_DASH_BEFORE)}, 1, 1, 'ce', 2),\n"
    f"    REGEXP_SUBSTR(location_raw, {_lit(_DASH_AFTER)}, 1, 1, 'ce', 1),\n"
    f"    CASE WHEN REGEXP_LIKE(location_raw, {_rx(_DC)}, 'i') THEN 'DC'\n"
    + "\n".join(
        [f"    WHEN REGEXP_LIKE(location_raw, {_rx(name)}, 'i') THEN '{abbr}'" for abbr, name in _STATES.items() if abbr != "DC"]
        + [f"    WHEN REGEXP_LIKE(location_raw, {_rx(names)}, 'i') THEN '{abbr}'" for abbr, names in _CITIES.items() if abbr != "DC"]
    )
    + "\n    END, posting_state)"
)

# V_OPEN_ROLES_WITH_HISTORY plus location_scope and work_state (parsed from the text, else the view's posting_state).
# Two view columns are recomputed here:
# - employer_lca_same_soc_state: the view counts on its own posting_state and writes 0 when that is null, which
#   reads as "never sponsored this job in this state". We count on work_state and return NULL when it is unknown.
# - share_level_3_4_same_soc: the view averages over all LCAs, so UNKNOWN wage levels pull it down. We use only
#   LCAs with a reported level (I-IV), like avg_lottery_entries.
_SCOPED = f"""(
  SELECT r.*, IFF(r.location_scope = 'US', {_STATE_SQL.replace("posting_state", "r.posting_state").replace("location_raw", "r.location_raw")}, NULL) AS work_state
  FROM (SELECT v.*, {LOCATION_SCOPE_SQL} AS location_scope FROM V_OPEN_ROLES_WITH_HISTORY v) r
)"""
OPEN_ROLES = f"""(
  WITH h1b AS (
    SELECT f.employer_key, o.soc_code, g.state, f.wage_level
    FROM FACT_LCA f
    JOIN DIM_OCCUPATION o ON o.occupation_key = f.occupation_key
    LEFT JOIN DIM_GEO g ON g.geo_key = f.geo_key
    WHERE f.visa_class = 'H-1B' AND f.is_certified
      AND f.employer_key IN (SELECT DISTINCT employer_key FROM V_OPEN_ROLES_WITH_HISTORY)
  ), soc_state AS (
    SELECT employer_key, soc_code, state, COUNT(*) AS n FROM h1b GROUP BY 1, 2, 3
  ), soc_level AS (
    SELECT employer_key, soc_code,
           COUNT_IF(wage_level IN ('III', 'IV')) / NULLIF(COUNT_IF(wage_level IN ('I', 'II', 'III', 'IV')), 0) AS share_level_3_4
    FROM h1b GROUP BY 1, 2
  )
  SELECT s.* EXCLUDE (employer_lca_same_soc_state, share_level_3_4_same_soc),
         IFF(s.work_state IS NULL OR s.mapped_soc_code IS NULL, NULL, COALESCE(ss.n, 0)) AS employer_lca_same_soc_state,
         lv.share_level_3_4 AS share_level_3_4_same_soc
  FROM {_SCOPED} s
  LEFT JOIN soc_state ss ON ss.employer_key = s.employer_key AND ss.soc_code = s.mapped_soc_code AND ss.state = s.work_state
  LEFT JOIN soc_level lv ON lv.employer_key = s.employer_key AND lv.soc_code = s.mapped_soc_code
)"""
LOCATION_SCOPES = ["US", "UNCLEAR", "OUTSIDE_US"]
DEFAULT_SCOPES = ["US", "UNCLEAR"]


def _state_filter_params(state: str | None) -> dict:
    """Regexes that find a state anywhere in a multi-place location ("Bellevue, WA; Chicago, IL" matches IL)."""
    state = (state or "").upper() or None
    if state is None:
        return {"state": None, "state_code_re": None, "state_name_re": None, "state_strip_re": None}
    names = _DC if state == "DC" else "|".join(x for x in (_STATES.get(state), _CITIES.get(state)) if x)
    return {"state": state, "state_code_re": f".*(,|^|;|\\||-)\\s*{state}\\b.*",
            "state_name_re": f".*\\b({names})\\b.*" if names else None,  # NULL matches nothing
            "state_strip_re": None if state == "DC" else _DC}
LOCATION_HELP = {
    "US": "lists a US city, state or 'United States' (a posting that also lists other countries counts as US)",
    "UNCLEAR": "no place we can read, e.g. 'Hybrid', 'Distributed', 'In-Office'",
    "OUTSIDE_US": "only places outside the US; irrelevant for H-1B",
}


# ---------------------------------------------------------------- open roles

def _open_roles_where(keyword, employer_id, state, signals, scopes) -> tuple[str, dict]:
    signals = signals or SIGNALS
    scopes = scopes or DEFAULT_SCOPES
    where = f"""
        WHERE (%(kw)s IS NULL OR title ILIKE %(kw)s)
          AND (%(emp)s IS NULL OR employer_id = %(emp)s)
          AND (%(state)s IS NULL OR work_state = %(state)s
               OR (location_scope = 'US' AND (
                   REGEXP_LIKE(location_raw, %(state_code_re)s, 'c')
                   OR REGEXP_LIKE(IFF(%(state_strip_re)s IS NULL, location_raw,
                                      REGEXP_REPLACE(location_raw, %(state_strip_re)s, ' ', 1, 0, 'i')),
                                  %(state_name_re)s, 'i'))))
          AND sponsorship_signal IN ({", ".join(f"%(s{i})s" for i in range(len(signals)))})
          AND location_scope IN ({", ".join(f"%(l{i})s" for i in range(len(scopes)))})"""
    params = {"kw": _like(keyword), "emp": employer_id or None, **_state_filter_params(state),
              **{f"s{i}": x for i, x in enumerate(signals)}, **{f"l{i}": x for i, x in enumerate(scopes)}}
    return where, params


def open_roles(
    keyword: str = "",
    employer_id: str | None = None,
    state: str | None = None,
    signals: list[str] | None = None,
    limit: int = 500,
    scopes: list[str] | None = None,
) -> pd.DataFrame:
    """Open postings with the employer's H-1B history for that kind of role.

    scopes: location scopes to keep (default US and UNCLEAR, i.e. drop postings that are only outside the US).
    state: 2-letter code; matches work_state or any place of that state in a multi-place location.
    """
    where, params = _open_roles_where(keyword, employer_id, state, signals, scopes)
    return run(
        f"""
        SELECT employer_id, employer_name, title, location_raw, location_scope, work_state,
               sponsorship_signal, mapped_soc_title, employer_lca_same_soc, employer_lca_same_soc_state,
               employer_lca_total, median_wage_same_soc, share_level_3_4_same_soc, initial_approval_rate,
               salary_min, salary_max, mentions_no_sponsorship, first_seen_at, source, slug, job_id
        FROM {OPEN_ROLES}
        {where}
        ORDER BY DECODE(sponsorship_signal, 'STRONG', 1, 'SOME', 2, 'WEAK', 3, 'NONE', 4, 5),
                 employer_lca_same_soc DESC NULLS LAST, first_seen_at DESC
        LIMIT %(limit)s
        """,
        {**params, "limit": int(limit)},
    )


def open_roles_by_employer_for(
    keyword: str = "",
    employer_id: str | None = None,
    state: str | None = None,
    signals: list[str] | None = None,
    scopes: list[str] | None = None,
) -> pd.DataFrame:
    """How many postings match the same filters as open_roles(), per employer (no limit)."""
    where, params = _open_roles_where(keyword, employer_id, state, signals, scopes)
    return run(
        f"""
        SELECT employer_id, employer_name, COUNT(*) AS roles
        FROM {OPEN_ROLES}
        {where}
        GROUP BY 1, 2 ORDER BY roles DESC, employer_name
        """,
        params,
    )


def open_role_states() -> list[str]:
    df = run(f"SELECT DISTINCT work_state FROM {_SCOPED} WHERE work_state IS NOT NULL ORDER BY 1")
    return df["work_state"].tolist()


def open_roles_by_signal() -> pd.DataFrame:
    """Open roles by sponsorship signal and location scope."""
    return run(f"SELECT sponsorship_signal, location_scope, COUNT(*) AS roles FROM {_SCOPED} GROUP BY 1, 2")


def open_roles_by_employer() -> pd.DataFrame:
    """Per polled employer: open roles (all, and not outside the US), and how many of the latter have a STRONG or SOME signal."""
    return run(
        f"""
        SELECT employer_id, employer_name, COUNT(*) AS all_open_roles, COUNT_IF(location_scope <> 'OUTSIDE_US') AS open_roles,
               COUNT_IF(location_scope <> 'OUTSIDE_US' AND sponsorship_signal IN ('STRONG', 'SOME')) AS roles_with_history,
               COUNT_IF(location_scope <> 'OUTSIDE_US' AND sponsorship_signal = 'SAYS_NO_SPONSORSHIP') AS says_no_sponsorship,
               MAX(employer_lca_total) AS employer_lca_total
        FROM {_SCOPED} GROUP BY 1, 2 ORDER BY open_roles DESC, all_open_roles DESC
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
          FROM {_SCOPED} WHERE mapped_soc_code = %(soc)s AND location_scope <> 'OUTSIDE_US' GROUP BY 1
        )
        SELECT l.employer_id, ANY_VALUE(l.employer_name) AS employer_name, COUNT(*) AS certified_lcas,
               MEDIAN(l.offered_wage_annual) AS median_wage,
               COUNT_IF(l.wage_level IN ('III', 'IV')) / NULLIF(COUNT_IF(l.wage_level IN ('I', 'II', 'III', 'IV')), 0) AS share_level_3_4,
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
               AVG(IFF(f.wage_level = 'IV', 1, 0)) AS share_level_iv,
               AVG(IFF(f.wage_level IN ('I', 'II', 'III', 'IV'), 0, 1)) AS share_level_unknown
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
    """Headline numbers and data freshness for the home page and the MCP data_status tool.

    open_roles and roles_with_history leave out postings located only outside the US (see LOCATION_SCOPE_SQL).
    """
    # One pass per source: the postings view is expensive (it joins FACT_LCA), so it is scanned once, not six times.
    df = run(
        f"""
        WITH roles AS (
          SELECT COUNT(*) AS all_open_roles,
                 COUNT_IF(location_scope = 'OUTSIDE_US') AS open_roles_outside_us,
                 COUNT_IF(location_scope <> 'OUTSIDE_US') AS open_roles,
                 COUNT(DISTINCT employer_id) AS polled_employers,
                 COUNT_IF(location_scope <> 'OUTSIDE_US' AND sponsorship_signal IN ('STRONG', 'SOME')) AS roles_with_history,
                 MAX(last_event_at) AS postings_as_of
          FROM {_SCOPED}),
        lca AS (
          SELECT COUNT_IF(visa_class = 'H-1B' AND is_certified) AS certified_h1b_lcas,
                 COUNT(DISTINCT IFF(visa_class = 'H-1B' AND is_certified, employer_key, NULL)) AS sponsoring_employers,
                 MIN(fiscal_year) || '-' || MAX(fiscal_year) AS lca_fiscal_years
          FROM FACT_LCA),
        uscis AS (SELECT MIN(fiscal_year) || '-' || MAX(fiscal_year) AS uscis_fiscal_years FROM FACT_USCIS_OUTCOME),
        dq AS (
          SELECT COUNT_IF(status = 'PASS') AS dq_pass, COUNT_IF(status = 'WARN') AS dq_warn,
                 COUNT_IF(status = 'FAIL') AS dq_fail
          FROM V_DQ_CHECKS_LATEST)
        SELECT * FROM roles, lca, uscis, dq
        """
    )
    return df.iloc[0].to_dict()
