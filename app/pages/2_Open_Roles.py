import streamlit as st

import common as c

c.page("Open Roles", "📋")
st.title("📋 Open Roles with Sponsorship History")
st.caption("Open postings as of the last poll of the Greenhouse and Lever boards (date on the Data Quality page), joined to each employer's certified H-1B LCAs for the same occupation.")

f = st.columns([2, 1, 2, 2])
keyword = f[0].text_input("Title contains", placeholder="e.g. data scientist, backend, product manager")
states = ["All"] + c.open_role_states()
state = f[1].selectbox("State", states, help="Parsed from the posting's location. 'Remote - US' and similar have no state and show only under All.")
signals = f[2].multiselect("Sponsorship signal", c.SIGNALS, default=["STRONG", "SOME"], format_func=c.SIGNAL_LABEL.get)
scopes = f[3].multiselect(
    "Location", c.LOCATION_SCOPES, default=c.DEFAULT_SCOPES, format_func=c.SCOPE_LABEL.get,
    help="The boards are global. Postings only outside the US are hidden by default: H-1B is for US jobs. "
         "Unclear = no place we can read, e.g. 'Hybrid'.",
)

emp = c.open_roles_by_employer()
emp_ids = [""] + emp["employer_id"].tolist()
emp_names = dict(zip(emp["employer_id"], emp["employer_name"]))
employer_id = st.selectbox("Employer", emp_ids, format_func=lambda i: "All polled employers" if not i else emp_names[i])

roles = c.open_roles(keyword, employer_id or None, None if state == "All" else state, signals or c.SIGNALS, 20000,
                     scopes or c.LOCATION_SCOPES)
roles = c.signal_column(roles)

m = st.columns(3)
m[0].metric("Matching open roles", f"{len(roles):,}")
m[1].metric("Employers", roles["employer_id"].nunique())
m[2].metric("Median H-1B wage, same SOC", c.fmt_money(roles["median_wage_same_soc"].median()) if len(roles) else "–")

st.dataframe(
    c.tidy(roles[["signal", "employer_name", "title", "location_raw", "work_state", "mapped_soc_title", "employer_lca_same_soc",
                  "employer_lca_same_soc_state", "median_wage_same_soc", "share_level_3_4_same_soc", "initial_approval_rate",
                  "first_seen_at"]],
           money=["median_wage_same_soc"], pct=["share_level_3_4_same_soc", "initial_approval_rate"]),
    hide_index=True, use_container_width=True, height=560,
    column_config={
        "signal": "Signal", "employer_name": "Employer", "title": "Title", "location_raw": "Location",
        "work_state": "State", "mapped_soc_title": "Matched occupation",
        "employer_lca_same_soc": st.column_config.NumberColumn("LCAs, same SOC", format="localized"),
        "employer_lca_same_soc_state": st.column_config.NumberColumn("…in this state", format="localized"),
        "median_wage_same_soc": c.money_col("Median wage, same SOC"),
        "share_level_3_4_same_soc": c.pct_col("Level III–IV share", bar=True),
        "initial_approval_rate": c.pct_col("USCIS approval"),
        "first_seen_at": st.column_config.DatetimeColumn("First seen", format="MMM D"),
    },
)
with st.expander("How the signal is computed"):
    c.signal_legend()
    st.caption(
        "Each title is mapped to a SOC occupation with keyword rules (`MART.REF_TITLE_SOC_RULE`); titles that match no rule "
        "get no SOC, so their signal falls back to the employer's overall record."
    )
