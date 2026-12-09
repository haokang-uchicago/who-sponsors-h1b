import streamlit as st

import common as c

c.page("Data Quality", "✅")
st.title("✅ Data Quality")
o = c.overview()

k = st.columns(4)
k[0].metric("Checks passing", c.fmt_int(o["dq_pass"]))
k[1].metric("Warnings", c.fmt_int(o["dq_warn"]))
k[2].metric("Failures", c.fmt_int(o["dq_fail"]))
k[3].metric("Postings as of", c.fmt_time(o["postings_as_of"]))

st.subheader("Our LCA counts vs DOL's published Selected Statistics")
rec = c.dq_reconciliation()
metric = st.radio("Metric", sorted(rec["metric"].unique()), index=sorted(rec["metric"].unique()).index("certified"), horizontal=True)
view = rec[rec["metric"] == metric].copy()
view["period"] = "FY" + view["fiscal_year"].astype(str) + view["fiscal_quarter"].map(lambda x: " full year" if x == 0 else f" Q{x}")
st.dataframe(
    view[["period", "dol_published", "staging_value", "diff_staging_vs_dol", "pct_diff_staging_vs_dol", "mart_value", "status"]],
    hide_index=True, use_container_width=True,
    column_config={
        "period": "Period",
        "dol_published": st.column_config.NumberColumn("DOL published", format="localized"),
        "staging_value": st.column_config.NumberColumn("Our files", format="localized"),
        "diff_staging_vs_dol": st.column_config.NumberColumn("Difference", format="localized"),
        "pct_diff_staging_vs_dol": st.column_config.NumberColumn("Difference %", format="%.2f%%"),
        "mart_value": st.column_config.NumberColumn("After cross-quarter dedupe", format="localized"),
        "status": "Status",
    },
)
st.caption("FY2025 Q1 has 1,733 more cases in DOL's disclosure file than in its published statistics; every other quarter matches exactly. "
           "Details: docs/dq_summary.md.")

st.subheader("All pipeline checks (latest run)")
checks = c.dq_checks()
status = st.multiselect("Status", ["FAIL", "WARN", "PASS"], default=["FAIL", "WARN", "PASS"])
st.dataframe(checks[checks["status"].isin(status)], hide_index=True, use_container_width=True, height=480)
