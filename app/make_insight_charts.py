"""Make the 3 insight charts for the final slides and report (issue #25).

Reads the Snowflake serving layer through app/queries.py (same numbers as the app) and writes
16:9 PNGs plus a markdown file with the data behind each chart to docs/figures/.

    pip install matplotlib
    python app/make_insight_charts.py
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import queries as q  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "docs" / "figures"

# Palette (validated: ordinal blue ramp passes monotone-L, step-gap and light-end contrast checks)
TEXT, TEXT_2, GRID, SURFACE = "#191919", "#666666", "#e7e7e7", "#ffffff"
BLUE = "#257de0"
BLUE_LIGHT = "#b6d5f8"
LEVELS = {"I": "#84b9f3", "II": "#338ced", "III": "#1b64be", "IV": "#0e3d7e"}
UNKNOWN = "#d4d4d4"

plt.rcParams.update({
    "font.family": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
    "font.size": 13, "text.color": TEXT, "axes.labelcolor": TEXT_2,
    "xtick.color": TEXT_2, "ytick.color": TEXT, "axes.edgecolor": GRID,
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
})


def _frame(ax, grid_axis="x"):
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.grid(axis=grid_axis, color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def _titles(fig, title, subtitle, source):
    fig.text(0.04, 0.94, title, fontsize=22, fontweight="bold", color=TEXT, va="top")
    fig.text(0.04, 0.875, subtitle, fontsize=14, color=TEXT_2, va="top")
    fig.text(0.04, 0.03, source, fontsize=10.5, color=TEXT_2)


def _md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    rows = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    rows += ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(rows)


# ------------------------------------------------------------------ chart 1

def chart_wage_levels(n: int = 15):
    df = q.run(f"""
        SELECT employer_name, lca_certified_total, share_level_i, share_level_ii, share_level_iii,
               share_level_iv, share_level_unknown, avg_lottery_entries, median_offered_wage
        FROM V_EMPLOYER_SPONSOR_PROFILE ORDER BY lca_certified_total DESC LIMIT {n}""")
    df = df.sort_values("avg_lottery_entries", ascending=True).reset_index(drop=True)

    fig, ax = plt.subplots(figsize=(16, 9), dpi=120)
    fig.subplots_adjust(left=0.20, right=0.84, top=0.76, bottom=0.12)
    y = range(len(df))
    left = pd.Series(0.0, index=df.index)
    gap = 0.002  # surface gap between segments
    for lvl, col in [("I", "share_level_i"), ("II", "share_level_ii"), ("III", "share_level_iii"),
                     ("IV", "share_level_iv"), ("Unknown", "share_level_unknown")]:
        w = df[col].fillna(0)
        ax.barh(y, (w - gap).clip(lower=0), left=left, height=0.62,
                color=LEVELS.get(lvl, UNKNOWN), label=f"Level {lvl}" if lvl != "Unknown" else "Level not reported")
        left += w
    ax.set_yticks(list(y), [f"{r.employer_name}" for r in df.itertuples()])
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0%}"))
    _frame(ax)
    tr = ax.get_yaxis_transform()  # x in axes fraction, y in data
    for i, r in df.iterrows():
        ax.text(1.06, i, f"{r.avg_lottery_entries:.2f}", transform=tr, ha="right", va="center", fontsize=13, fontweight="bold")
        ax.text(1.16, i, f"{r.lca_certified_total:,.0f}", transform=tr, ha="right", va="center", fontsize=12, color=TEXT_2)
    ax.text(1.06, len(df) - 0.4, "Avg\nentries", transform=tr, ha="right", fontsize=11, color=TEXT_2, va="bottom")
    ax.text(1.16, len(df) - 0.4, "Certified\nLCAs", transform=tr, ha="right", fontsize=11, color=TEXT_2, va="bottom")
    ax.legend(ncol=5, loc="lower left", bbox_to_anchor=(0, 1.0), frameon=False, fontsize=12, handlelength=1.2)
    _titles(
        fig,
        f"Lottery weight ranges from {df.avg_lottery_entries.min():.1f} to {df.avg_lottery_entries.max():.1f} entries among the largest sponsors",
        "Wage-level mix of certified H-1B LCAs, 15 largest sponsors. Under wage-weighted selection a Level I wage "
        "gets 1 lottery entry and Level IV gets 4.",
        "Source: DOL OFLC LCA disclosure data FY2025–FY2026, certified H-1B cases. Avg entries use cases with a reported level. "
        "Employers grouped at brand level by our crosswalk.",
    )
    fig.savefig(OUT / "insight_1_wage_levels.png")
    plt.close(fig)

    t = df.sort_values("avg_lottery_entries", ascending=False).copy()
    t = pd.DataFrame({
        "Employer": t.employer_name,
        "Certified LCAs": t.lca_certified_total.map("{:,.0f}".format),
        "Level I": t.share_level_i.map("{:.0%}".format), "Level II": t.share_level_ii.map("{:.0%}".format),
        "Level III": t.share_level_iii.map("{:.0%}".format), "Level IV": t.share_level_iv.map("{:.0%}".format),
        "Not reported": t.share_level_unknown.map("{:.0%}".format),
        "Avg lottery entries": t.avg_lottery_entries.map("{:.2f}".format),
        "Median offered wage": t.median_offered_wage.map("${:,.0f}".format),
    })
    return t


# ------------------------------------------------------------------ chart 2

def chart_open_roles():
    by = q.open_roles_by_signal()
    outside_us = int(by.loc[by["location_scope"] == "OUTSIDE_US", "roles"].sum())
    sig = (by[by["location_scope"] != "OUTSIDE_US"].groupby("sponsorship_signal")[["roles"]].sum()
           .reindex(q.SIGNALS).fillna(0))
    total = int(sig["roles"].sum())
    labels = {
        "STRONG": "Strong: 10+ certified LCAs\nfor the same occupation",
        "SOME": "Some: any for the same\noccupation, or 10+ overall",
        "WEAK": "Weak: H-1B history,\nbut not for this kind of role",
        "NONE": "None: no certified H-1B\nLCA in FY2025–FY2026",
        "SAYS_NO_SPONSORSHIP": "Posting says it will\nnot sponsor",
    }
    as_of = q.overview()["postings_as_of"]

    fig, ax = plt.subplots(figsize=(16, 9), dpi=120)
    fig.subplots_adjust(left=0.25, right=0.92, top=0.76, bottom=0.12)
    y = list(range(len(sig)))[::-1]
    ax.barh(y, sig["roles"], height=0.55, color=BLUE)
    ax.set_yticks(y, [labels[s] for s in sig.index])
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_xlim(0, sig["roles"].max() * 1.18)
    _frame(ax)
    for yi, (s, r) in zip(y, sig.iterrows()):
        share = r.roles / total
        ax.text(r.roles + sig["roles"].max() * 0.012, yi, f"{r.roles:,.0f}  ({'<1%' if share < 0.005 else f'{share:.0%}'})",
                va="center", fontsize=14, color=TEXT, fontweight="bold" if s in ("STRONG", "SOME") else "normal")
    # every signal except NONE means the employer has certified H-1B LCAs in FY2025-FY2026 (as in the report)
    at_sponsors = total - sig.loc["NONE", "roles"]
    _titles(
        fig,
        f"{at_sponsors / total:.0%} of US open roles are at employers with H-1B LCAs, but only {sig.loc['STRONG', 'roles'] / total:.0%} "
        "have a strong record for that job",
        f"{total:,} open postings in the US (or with no stated place) on the polled Greenhouse and Lever boards, by the "
        f"employer's certified H-1B LCAs for the posting's occupation (SOC).\n{outside_us:,} more postings are only outside the US and are left out.",
        f"Source: job-board postings as of {pd.Timestamp(as_of).strftime('%b %d, %Y')}, joined to DOL LCA FY2025–FY2026. "
        "Titles mapped to SOC occupations with keyword rules.",
    )
    fig.savefig(OUT / "insight_2_open_roles.png")
    plt.close(fig)

    return pd.DataFrame({
        "Signal": list(sig.index),
        "Meaning": [labels[s].replace("\n", " ") for s in sig.index],
        "Open roles": sig["roles"].map("{:,.0f}".format).tolist(),
        "Share": (sig["roles"] / total).map("{:.1%}".format).tolist(),
    }), as_of


# ------------------------------------------------------------------ chart 3

def chart_cities(soc: str = "15-1252", n: int = 12):
    df = q.run(f"""
        SELECT g.city, g.state, COUNT(*) AS lcas, MEDIAN(f.offered_wage_annual) AS median_wage,
               PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY f.offered_wage_annual) AS p25,
               PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY f.offered_wage_annual) AS p75,
               AVG(IFF(f.wage_level IN ('III', 'IV'), 1, 0)) AS share_level_3_4
        FROM FACT_LCA f
        JOIN DIM_OCCUPATION o ON o.occupation_key = f.occupation_key
        JOIN DIM_GEO g ON g.geo_key = f.geo_key
        WHERE f.visa_class = 'H-1B' AND f.is_certified AND o.soc_code = %(soc)s
        GROUP BY 1, 2 ORDER BY lcas DESC LIMIT {n}""", {"soc": soc})
    soc_title = q.run("SELECT soc_title FROM DIM_OCCUPATION WHERE soc_code = %(soc)s LIMIT 1", {"soc": soc}).iloc[0, 0]
    df = df.sort_values("median_wage").reset_index(drop=True)

    fig, ax = plt.subplots(figsize=(16, 9), dpi=120)
    fig.subplots_adjust(left=0.17, right=0.86, top=0.76, bottom=0.14)
    y = range(len(df))
    ax.hlines(y, df.p25, df.p75, color=BLUE_LIGHT, linewidth=7, capstyle="round")
    ax.scatter(df.median_wage, y, s=120, color=BLUE, edgecolor=SURFACE, linewidth=2, zorder=3)
    ax.set_yticks(list(y), [f"{r.city}, {r.state}" for r in df.itertuples()])
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v / 1000:,.0f}K"))
    _frame(ax)
    xmax = df.p75.max()
    for i, r in df.iterrows():
        ax.text(r.p75 + xmax * 0.01, i, f"${r.median_wage / 1000:,.0f}K", va="center", fontsize=13, fontweight="bold")
    ax.set_xlim(df.p25.min() * 0.92, xmax * 1.09)
    tr = ax.get_yaxis_transform()
    for i, r in df.iterrows():
        ax.text(1.12, i, f"{r.lcas:,.0f}", transform=tr, ha="right", va="center", fontsize=12, color=TEXT_2)
    ax.text(1.12, len(df) - 0.4, "Certified\nLCAs", transform=tr, ha="right", fontsize=11, color=TEXT_2, va="bottom")
    ax.set_xlabel("Offered annual wage: dot = median, bar = 25th to 75th percentile", fontsize=12)
    lo, hi = df.iloc[0], df.iloc[-1]
    _titles(
        fig,
        f"The same job pays {hi.median_wage / lo.median_wage - 1:.0%} more in {hi.city} than in {lo.city}",
        f"Offered wages on certified H-1B LCAs for {soc_title} (SOC {soc}), the {n} worksite cities with the most filings.",
        "Source: DOL OFLC LCA disclosure data FY2025–FY2026, certified H-1B cases, annualized offered wage.",
    )
    fig.savefig(OUT / "insight_3_cities.png")
    plt.close(fig)

    t = df.sort_values("median_wage", ascending=False)
    return pd.DataFrame({
        "City": t.city + ", " + t.state, "Certified LCAs": t.lcas.map("{:,.0f}".format),
        "Median wage": t.median_wage.map("${:,.0f}".format), "25th pct": t.p25.map("${:,.0f}".format),
        "75th pct": t.p75.map("${:,.0f}".format), "Level III–IV share": t.share_level_3_4.map("{:.0%}".format),
    }), soc_title


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    t1 = chart_wage_levels()
    t2, as_of = chart_open_roles()
    t3, soc_title = chart_cities()
    md = f"""# Insight charts (issue #25)

Made by `python app/make_insight_charts.py` on {datetime.now():%Y-%m-%d} from the Snowflake serving layer, the same
queries the app uses. Re-run it after a data refresh. The tables below are the data behind each chart.

## 1. Wage-level mix of the 15 largest sponsors

![Wage levels](insight_1_wage_levels.png)

{_md_table(t1)}

## 2. Open roles by sponsorship signal (postings as of {pd.Timestamp(as_of):%Y-%m-%d %H:%M} UTC{pd.Timestamp(as_of):%z})

![Open roles](insight_2_open_roles.png)

{_md_table(t2)}

## 3. Wages by city: {soc_title}

![Cities](insight_3_cities.png)

{_md_table(t3)}
"""
    (OUT / "README.md").write_text(md)
    print(f"Wrote 3 charts and README.md to {OUT}")


if __name__ == "__main__":
    main()
