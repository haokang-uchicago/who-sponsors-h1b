"""Streamlit helpers: cached query wrappers, formatting, and the shared sidebar."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import queries as q

TTL = 900  # seconds; matches the 15-minute polling interval, so a running stream shows up within one poll


def cached(fn):
    return st.cache_data(ttl=TTL, show_spinner="Querying Snowflake...")(fn)


overview = cached(q.overview)
search_employers = cached(q.search_employers)
employer_profile = cached(q.employer_profile)
employer_lca_by_quarter = cached(q.employer_lca_by_quarter)
open_roles = cached(q.open_roles)
open_role_states = cached(q.open_role_states)
open_roles_by_signal = cached(q.open_roles_by_signal)
open_roles_by_employer = cached(q.open_roles_by_employer)
find_occupations = cached(q.find_occupations)
cities_for = cached(q.cities_for)
sponsors_for_role = cached(q.sponsors_for_role)
role_place_summary = cached(q.role_place_summary)
dq_checks = cached(q.dq_checks)
dq_reconciliation = cached(q.dq_reconciliation)

SIGNALS = q.SIGNALS
LOCATION_SCOPES = q.LOCATION_SCOPES
DEFAULT_SCOPES = q.DEFAULT_SCOPES
SCOPE_LABEL = {"US": "🇺🇸 US", "UNCLEAR": "❔ Unclear", "OUTSIDE_US": "🌍 Outside US"}
SIGNAL_HELP = q.SIGNAL_HELP
SIGNAL_LABEL = {
    "STRONG": "🟢 Strong",
    "SOME": "🟡 Some",
    "WEAK": "🟠 Weak",
    "NONE": "⚪ None",
    "SAYS_NO_SPONSORSHIP": "🔴 Says no sponsorship",
}
WAGE_LEVELS = ["I", "II", "III", "IV"]


def page(title: str, icon: str = "🛂"):
    st.set_page_config(page_title=f"{title} · Who Sponsors?", page_icon=icon, layout="wide")
    sidebar()


def sidebar():
    with st.sidebar:
        try:
            o = overview()
        except Exception as e:  # show the problem instead of a blank page
            st.error(f"Cannot reach Snowflake: {e}")
            st.stop()
        st.markdown("### Data in this app")
        st.caption(
            f"DOL LCA FY{o['lca_fiscal_years']} · USCIS FY{o['uscis_fiscal_years']}  \n"
            f"Open postings as of **{fmt_time(o['postings_as_of'])}**  \n"
            f"DQ checks: {o['dq_pass']} pass · {o['dq_warn']} warn · {o['dq_fail']} fail"
        )
        if st.button("Refresh data", help="Clear the 15-minute query cache"):
            st.cache_data.clear()
            st.rerun()


def fmt_int(v) -> str:
    return "–" if v is None or pd.isna(v) else f"{int(v):,}"


def fmt_money(v) -> str:
    return "–" if v is None or pd.isna(v) else f"${float(v):,.0f}"


def fmt_pct(v, digits: int = 0) -> str:
    return "–" if v is None or pd.isna(v) else f"{float(v) * 100:.{digits}f}%"


def fmt_time(v) -> str:
    if v is None or pd.isna(v):
        return "–"
    return pd.Timestamp(v).tz_convert("America/Chicago").strftime("%b %d, %H:%M CT")


def money_col(label: str, **kw):
    """Whole dollars with thousands separators (Streamlit's "dollar" format always shows cents)."""
    return st.column_config.NumberColumn(f"{label} ($)", format="localized", **kw)


def pct_col(label: str, bar: bool = False, **kw):
    """A share stored as 0..1, shown as a whole percent. Pair with as_pct() on the column."""
    if bar:
        return st.column_config.ProgressColumn(label, format="%d%%", min_value=0, max_value=100, **kw)
    return st.column_config.NumberColumn(label, format="%d%%", **kw)


def tidy(df: pd.DataFrame, money=(), pct=()) -> pd.DataFrame:
    """Round money to whole dollars and turn 0..1 shares into percents, for display only."""
    df = df.copy()
    for col in money:
        df[col] = df[col].round(0)
    for col in pct:
        df[col] = (df[col] * 100).round(0)
    return df


def signal_column(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["signal"] = df["sponsorship_signal"].map(SIGNAL_LABEL)
    return df


def signal_legend():
    st.caption("  \n".join(f"**{SIGNAL_LABEL[s]}**: {SIGNAL_HELP[s]}" for s in SIGNALS))
