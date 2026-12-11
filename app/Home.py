"""Who Sponsors? Streamlit entry point.

Run from the repo root:  streamlit run app/Home.py
"""
import altair as alt
import streamlit as st

import common as c

c.page("Home")
o = c.overview()

st.title("🛂 Who Sponsors?")
st.markdown(
    "**Which open roles, right now, are at employers that have actually sponsored H-1B for this kind of job, "
    "at what wage level, and with what approval record?**"
)

k = st.columns(4)
k[0].metric("Open roles tracked", c.fmt_int(o["open_roles"]),
            help=f"Open postings as of the last poll of the Greenhouse/Lever boards, in the US or with no stated place. "
                 f"{c.fmt_int(o['open_roles_outside_us'])} more are only outside the US and are left out.")
k[1].metric("Share with H-1B history", c.fmt_pct(o["roles_with_history"] / o["open_roles"]),
            help="Signal STRONG or SOME: the employer filed certified H-1B LCAs for the same occupation, or 10+ overall")
k[2].metric("Certified H-1B LCAs", c.fmt_int(o["certified_h1b_lcas"]), help=f"DOL LCA disclosure, FY{o['lca_fiscal_years']}")
k[3].metric("Employers that sponsored", c.fmt_int(o["sponsoring_employers"]))

st.divider()
left, right = st.columns([1, 1])

with left:
    st.subheader("Open roles by sponsorship signal")
    st.caption("Postings in the US or with no stated place.")
    sig = c.open_roles_by_signal()
    sig = sig[sig["location_scope"] != "OUTSIDE_US"].groupby("sponsorship_signal", as_index=False)["roles"].sum()
    sig["signal"] = sig["sponsorship_signal"].map(c.SIGNAL_LABEL)
    sig["order"] = sig["sponsorship_signal"].map({s: i for i, s in enumerate(c.SIGNALS)})
    st.altair_chart(
        alt.Chart(sig).mark_bar().encode(
            x=alt.X("roles:Q", title="Open roles"),
            y=alt.Y("signal:N", sort=alt.SortField("order"), title=None),
            tooltip=["signal", alt.Tooltip("roles:Q", format=",")],
        ),
        use_container_width=True,
    )
    c.signal_legend()

with right:
    st.subheader("Polled employers")
    emp = c.open_roles_by_employer()
    emp["share_with_history"] = emp["roles_with_history"] / emp["open_roles"].where(emp["open_roles"] > 0)
    st.dataframe(
        c.tidy(emp[["employer_name", "open_roles", "share_with_history", "employer_lca_total", "says_no_sponsorship"]],
               pct=["share_with_history"]),
        hide_index=True, use_container_width=True, height=380,
        column_config={
            "employer_name": "Employer",
            "open_roles": st.column_config.NumberColumn("Open roles (US)", format="localized",
                                                        help="In the US or with no stated place"),
            "share_with_history": c.pct_col("With H-1B history", bar=True),
            "employer_lca_total": st.column_config.NumberColumn("Certified LCAs", format="localized"),
            "says_no_sponsorship": st.column_config.NumberColumn("Says no sponsorship", format="localized"),
        },
    )

st.divider()
st.markdown(
    """
#### Pages
- **Employer Profile**: one employer's H-1B record: filings by year, wage levels (lottery weight), top occupations, USCIS approvals, open roles.
- **Open Roles**: every open posting from the last poll, ranked by how often the employer sponsored that kind of job.
- **Who Sponsors This Role**: pick an occupation and a city; see who files for it, at what wage.
- **Data Quality**: our numbers against DOL's published statistics, and every pipeline check.
"""
)
st.caption(
    "Sources: DOL OFLC LCA disclosure data, USCIS H-1B Employer Data Hub, OFLC prevailing wages, Greenhouse and Lever job boards. "
    "An LCA is a filing, not a hire; USCIS data are a few years behind the LCA data."
)
