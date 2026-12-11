import altair as alt
import pandas as pd
import streamlit as st

import common as c

c.page("Employer Profile", "🏢")
st.title("🏢 Employer Profile")

text = st.text_input("Search an employer", value=st.query_params.get("q") or st.query_params.get("employer") or "Databricks", placeholder="e.g. Stripe, Amazon, Cognizant")
only_board = st.toggle("Only employers with a polled job board", value=False)
matches = c.search_employers(text, 30, only_board)
if matches.empty:
    st.info("No employer matches that name. Try a shorter name, e.g. 'goldman' instead of 'Goldman Sachs & Co. LLC'.")
    st.stop()

labels = {
    r.employer_id: f"{r.employer_name}  ·  {c.fmt_int(r.lca_certified_total)} certified LCAs" + ("  ·  🟢 job board" if r.has_job_board else "")
    for r in matches.itertuples()
}
default = st.query_params.get("employer")
ids = list(labels)
employer_id = st.selectbox("Employer", ids, index=ids.index(default) if default in ids else 0, format_func=labels.get)
st.query_params.update(q=text, employer=employer_id)

p = c.employer_profile(employer_id)
st.header(p["employer_name"])
st.caption(
    " · ".join(
        x for x in [
            f"id `{p['employer_id']}`",
            f"HQ {p['hq_state']}" if p.get("hq_state") else None,
            f"NAICS {p['naics']}" if p.get("naics") else None,
            f"{p['platform'].title()} board `{p['slug']}`" if p.get("has_job_board") else "no polled job board",
        ] if x
    )
)

k = st.columns(5)
k[0].metric("Certified H-1B LCAs", c.fmt_int(p["lca_certified_total"]), help=f"FY{p['lca_fy_min']}–FY{p['lca_fy_max']}")
k[1].metric("New employment", c.fmt_int(p["lca_new_employment"]), help="LCAs for new hires, as opposed to extensions or transfers")
k[2].metric("Median offered wage", c.fmt_money(p["median_offered_wage"]),
            delta=None if not p["median_prevailing_wage"] else f"{(p['median_offered_wage'] / p['median_prevailing_wage'] - 1) * 100:+.0f}% vs prevailing")
k[3].metric("Avg lottery entries", "–" if p["avg_lottery_entries"] is None else f"{p['avg_lottery_entries']:.2f}",
            help="Under wage-weighted selection, a Level I wage gets 1 entry and Level IV gets 4. Average over known levels.")
k[4].metric("USCIS initial approval rate", c.fmt_pct(p["initial_approval_rate"], 1),
            help=f"FY{p['uscis_fy_min']}–FY{p['uscis_fy_max']}: {c.fmt_int(p['uscis_initial_approvals'])} approved, "
                 f"{c.fmt_int(p['uscis_initial_denials'])} denied" if p["uscis_fy_min"] else "No USCIS rows for this employer")

if not p["lca_certified_total"]:
    st.warning("No certified H-1B LCAs for this employer in our data (FY2025–FY2026).")

left, right = st.columns([3, 2])
with left:
    st.subheader("Certified H-1B LCAs by quarter and wage level")
    qd = c.employer_lca_by_quarter(employer_id)
    if qd.empty:
        st.caption("No filings.")
    else:
        qd["quarter"] = "FY" + qd["fiscal_year"].astype(str).str[-2:] + " Q" + qd["fiscal_quarter"].astype(str)
        st.altair_chart(
            alt.Chart(qd).mark_bar().encode(
                x=alt.X("quarter:N", title=None),
                y=alt.Y("lcas:Q", title="Certified LCAs", stack=True),
                color=alt.Color("wage_level:N", title="Wage level", sort=c.WAGE_LEVELS + ["Unknown"],
                                scale=alt.Scale(domain=c.WAGE_LEVELS + ["Unknown"],
                                                range=["#c6dbef", "#6baed6", "#2171b5", "#08306b", "#bdbdbd"])),
                order=alt.Order("wage_level:N"),
                tooltip=["quarter", "wage_level", alt.Tooltip("lcas:Q", format=",")],
            ),
            use_container_width=True,
        )

with right:
    st.subheader("Wage level mix")
    mix = pd.DataFrame({
        "level": ["I", "II", "III", "IV", "Unknown"],
        "share": [p["share_level_i"], p["share_level_ii"], p["share_level_iii"], p["share_level_iv"], p["share_level_unknown"]],
    }).fillna(0)
    st.altair_chart(
        alt.Chart(mix).mark_bar().encode(
            x=alt.X("share:Q", axis=alt.Axis(format="%"), title="Share of certified LCAs"),
            y=alt.Y("level:N", sort=None, title="Level"),
            tooltip=["level", alt.Tooltip("share:Q", format=".1%")],
        ),
        use_container_width=True,
    )
    st.subheader("Top occupations")
    soc = pd.DataFrame(p["top_soc_codes"])
    if soc.empty:
        st.caption("No filings.")
    else:
        st.dataframe(soc[["soc_title", "soc_code", "lca_count"]], hide_index=True, use_container_width=True,
                     column_config={"soc_title": "Occupation", "soc_code": "SOC", "lca_count": st.column_config.NumberColumn("LCAs", format="localized")})

st.subheader("USCIS petitions (H-1B Employer Data Hub)")
if p["uscis_fy_min"]:
    u = st.columns(4)
    u[0].metric("Initial approvals", c.fmt_int(p["uscis_initial_approvals"]))
    u[1].metric("Initial denials", c.fmt_int(p["uscis_initial_denials"]))
    u[2].metric("Continuing approvals", c.fmt_int(p["uscis_continuing_approvals"]))
    u[3].metric("Continuing denials", c.fmt_int(p["uscis_continuing_denials"]))
    st.caption(f"FY{p['uscis_fy_min']}–FY{p['uscis_fy_max']}, the latest years USCIS has published.")
else:
    st.caption("No USCIS rows matched to this employer.")

st.subheader("Open roles now")
if not p["has_job_board"]:
    st.caption("We don't poll this employer's job board, so we can't list its open roles.")
else:
    all_roles = c.open_roles(employer_id=employer_id, limit=5000, scopes=c.LOCATION_SCOPES)
    roles = all_roles[all_roles["location_scope"] != "OUTSIDE_US"]
    abroad = len(all_roles) - len(roles)
    if roles.empty:
        st.caption("No open postings in the US right now." + (f" ({abroad:,} postings are outside the US.)" if abroad else ""))
    else:
        roles = c.signal_column(roles)
        st.caption(
            f"{len(roles):,} open postings in the US or with no stated place"
            + (f", plus {abroad:,} only outside the US (not shown)" if abroad else "")
            + ". Signal = how often this employer filed H-1B LCAs for the same occupation."
        )
        st.dataframe(
            c.tidy(roles[["signal", "title", "location_raw", "mapped_soc_title", "employer_lca_same_soc", "median_wage_same_soc",
                          "first_seen_at"]], money=["median_wage_same_soc"]),
            hide_index=True, use_container_width=True,
            column_config={
                "signal": "Signal", "title": "Title", "location_raw": "Location", "mapped_soc_title": "Matched occupation",
                "employer_lca_same_soc": st.column_config.NumberColumn("LCAs, same SOC", format="localized"),
                "median_wage_same_soc": c.money_col("Median H-1B wage, same SOC"),
                "first_seen_at": st.column_config.DatetimeColumn("First seen", format="MMM D"),
            },
        )
