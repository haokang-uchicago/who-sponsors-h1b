import altair as alt
import pandas as pd
import streamlit as st

import common as c

c.page("Who Sponsors This Role", "📍")
st.title("📍 Who Sponsors This Role?")
st.caption("Pick an occupation and a place. See which employers filed certified H-1B LCAs for it, at what wage and wage level.")

f = st.columns([2, 3])
text = f[0].text_input("Role", value="data scientist", placeholder="a job title or occupation, e.g. software engineer")
occ = c.find_occupations(text, 15)
if occ.empty:
    st.info("No occupation matches that role. Try a broader word, e.g. 'analyst'.")
    st.stop()
occ_labels = {r.soc_code: f"{r.soc_title} ({r.soc_code}) · {c.fmt_int(r.certified_lcas)} LCAs" for r in occ.itertuples()}
soc = f[1].selectbox("Occupation (SOC)", list(occ_labels), format_func=occ_labels.get)

g = st.columns(2)
all_cities = c.cities_for(soc, None, 300)
state_list = ["All"] + sorted(all_cities["state"].dropna().unique().tolist())
state = g[0].selectbox("State", state_list, index=state_list.index("CA") if "CA" in state_list else 0)
cities = c.cities_for(soc, None if state == "All" else state, 40)
city_list = ["All"] + cities["city"].dropna().tolist()
city = g[1].selectbox("City (worksite)", city_list)

state_v = None if state == "All" else state
city_v = None if city == "All" else city
where = ", ".join(x for x in [city_v, state_v] if x) or "the U.S."

s = c.role_place_summary(soc, state_v, city_v)
k = st.columns(4)
k[0].metric("Certified H-1B LCAs", c.fmt_int(s["certified_lcas"]))
k[1].metric("Employers", c.fmt_int(s["employers"]))
k[2].metric("Median offered wage", c.fmt_money(s["wage_median"]),
            help=f"25th–75th percentile: {c.fmt_money(s['wage_p25'])} – {c.fmt_money(s['wage_p75'])}")
known = 1 - (s.get("share_level_unknown") or 0)
k[3].metric("Level III–IV share", c.fmt_pct(((s["share_level_iii"] or 0) + (s["share_level_iv"] or 0)) / known) if known else "–",
            help="Among LCAs with a reported wage level")

if not s["certified_lcas"]:
    st.warning(f"No certified H-1B LCAs for this occupation in {where}.")
    st.stop()

top = c.sponsors_for_role(soc, state_v, city_v, 25)
st.subheader(f"Top sponsors in {where}")
left, right = st.columns([3, 2])
with left:
    st.dataframe(
        c.tidy(top[["employer_name", "certified_lcas", "median_wage", "share_level_3_4", "open_roles_same_soc"]],
               money=["median_wage"], pct=["share_level_3_4"]),
        hide_index=True, use_container_width=True, height=600,
        column_config={
            "employer_name": "Employer",
            "certified_lcas": st.column_config.NumberColumn("Certified LCAs", format="localized"),
            "median_wage": c.money_col("Median wage"),
            "share_level_3_4": c.pct_col("Level III–IV", bar=True),
            "open_roles_same_soc": st.column_config.NumberColumn("Open roles now (this SOC)", format="localized",
                                                                 help="Only for employers whose job board we poll"),
        },
    )
with right:
    mix = pd.DataFrame({"level": c.WAGE_LEVELS,
                        "share": [s["share_level_i"], s["share_level_ii"], s["share_level_iii"], s["share_level_iv"]]}).fillna(0)
    st.markdown("**Wage level mix (all employers)**")
    st.altair_chart(
        alt.Chart(mix).mark_bar().encode(
            x=alt.X("level:N", title="Wage level", sort=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("share:Q", axis=alt.Axis(format="%"), title=None),
            tooltip=["level", alt.Tooltip("share:Q", format=".1%")],
        ),
        use_container_width=True,
    )
    st.caption("Under wage-weighted selection, Level I gets 1 lottery entry and Level IV gets 4.")
    if state == "All":
        st.markdown("**Top worksite cities**")
        st.dataframe(cities.head(10), hide_index=True, use_container_width=True,
                     column_config={"certified_lcas": st.column_config.NumberColumn("LCAs", format="localized")})
