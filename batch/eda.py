"""
EDA of the raw LCA and USCIS data (bronze), for batch/EDA.md. Prints the numbers and writes the figures.

    python -m batch.eda --bronze path/to/bronze --silver path/to/silver

Both folders are local copies of gs://who-sponsors-raw/bronze and /silver (the silver one is only used for
the employer-spelling count). Needs pandas, pyarrow and matplotlib. Figures go to batch/figures/.
Definitions match batch/clean.py and the warehouse: one row per CASE_NUMBER (latest quarterly file wins),
wages annualized (Year x1, Month x12, Bi-Weekly x26, Week x52, Hour x2080), "certified" = Certified or
Certified - Withdrawn.
"""
import argparse
import glob
import os
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

FIG = os.path.join(os.path.dirname(__file__), "figures")
ANNUAL = {"YEAR": 1, "MONTH": 12, "BI-WEEKLY": 26, "WEEK": 52, "HOUR": 2080}
LEVELS = ["I", "II", "III", "IV"]
LCA_COLS = ["CASE_NUMBER", "CASE_STATUS", "VISA_CLASS", "EMPLOYER_NAME", "EMPLOYER_FEIN", "SOC_CODE",
            "WORKSITE_STATE", "PW_WAGE_LEVEL", "WAGE_RATE_OF_PAY_FROM", "WAGE_UNIT_OF_PAY",
            "PREVAILING_WAGE", "PW_UNIT_OF_PAY", "DECISION_DATE", "PW_OTHER_SOURCE", "PW_SURVEY_NAME",
            "PW_OES_YEAR"]
KEY_COLS = ["SOC_CODE", "WORKSITE_STATE", "PW_WAGE_LEVEL", "WAGE_RATE_OF_PAY_FROM", "WAGE_UNIT_OF_PAY",
            "PREVAILING_WAGE", "EMPLOYER_FEIN"]


def num(s):
    return pd.to_numeric(s.astype("string").str.replace(r"[^0-9.]", "", regex=True), errors="coerce")


def annual(amount, unit):
    return num(amount) * unit.astype("string").str.strip().str.upper().map(ANNUAL)


def blank(s):
    return s.isna() | (s.astype("string").str.strip() == "")


def read_lca(bronze):
    parts = []
    for f in sorted(glob.glob(f"{bronze}/dol_lca/fy=*/q=*/*.parquet")):
        fy, q = re.search(r"fy=(\d+)/q=(\d+)", f).groups()
        names = pq.read_schema(f).names
        df = pq.read_table(f, columns=[c for c in LCA_COLS if c in names]).to_pandas()
        df["fy"], df["q"], df["n_cols"] = int(fy), int(q), len(names)
        parts.append(df)
    return pd.concat(parts, ignore_index=True)


def lca_section(bronze):
    raw = read_lca(bronze)
    print("## LCA shape")
    print(raw.groupby(["fy", "q"]).agg(rows=("CASE_NUMBER", "size"), cols=("n_cols", "first")).to_string())
    print(f"rows {len(raw):,}  distinct cases {raw.CASE_NUMBER.nunique():,}")
    files_per_case = raw.groupby("CASE_NUMBER").size()
    print(f"cases in 2+ files: {(files_per_case > 1).sum():,} (max {files_per_case.max()} files)")
    rep = raw[raw.CASE_NUMBER.isin(files_per_case[files_per_case > 1].index)].sort_values(["fy", "q"])
    pairs = rep.groupby("CASE_NUMBER").CASE_STATUS.agg(lambda s: " -> ".join(s.str.strip()))
    print("status change of repeated cases:\n" + pairs.value_counts().head(5).to_string())

    lca = raw.sort_values(["fy", "q"]).drop_duplicates("CASE_NUMBER", keep="last").copy()
    lca["status"] = lca.CASE_STATUS.str.strip()
    lca["certified"] = lca.status.isin(["Certified", "Certified - Withdrawn"])
    lca["h1b"] = lca.VISA_CLASS.str.strip() == "H-1B"
    print("\n## status\n" + lca.status.value_counts().to_string())
    print("\n## visa class\n" + lca.VISA_CLASS.value_counts().to_string())
    ch = lca[lca.certified & lca.h1b].copy()
    print(f"certified H-1B cases: {len(ch):,}")

    print("\n## missing (blank or null), % of cases")
    miss = pd.DataFrame({
        "all cases": {c: blank(lca[c]).sum() for c in KEY_COLS},
        "certified H-1B": {c: blank(ch[c]).sum() for c in KEY_COLS}})
    miss["all %"] = 100 * miss["all cases"] / len(lca)
    miss["cert H-1B %"] = 100 * miss["certified H-1B"] / len(ch)
    print(miss.round(3).to_string())
    lvl = ch.PW_WAGE_LEVEL.astype("string").str.strip()
    print("wage level among certified H-1B:\n" + lvl.fillna("<null>").replace("", "<blank>").value_counts().to_string())
    print("missing wage level by status (all visa classes):")
    print(lca.assign(m=blank(lca.PW_WAGE_LEVEL)).groupby("status").m.agg(["sum", "mean"]).round(3).to_string())
    m = blank(ch.PW_WAGE_LEVEL)
    print("wage source of certified H-1B with no level: OES year set", int((m & ~blank(ch.PW_OES_YEAR)).sum()),
          " other source set", int((m & ~blank(ch.PW_OTHER_SOURCE)).sum()),
          " survey name set", int((m & ~blank(ch.PW_SURVEY_NAME)).sum()), "of", int(m.sum()))
    print("top PW_OTHER_SOURCE when level is missing:\n" + ch.loc[m, "PW_OTHER_SOURCE"].value_counts().head(5).to_string())
    print("with a level: OES year set", int((~m & ~blank(ch.PW_OES_YEAR)).sum()), "of", int((~m).sum()))
    soc = lca.SOC_CODE.astype("string").str.strip()
    print("SOC formats: NN-NNNN.NN", soc.str.fullmatch(r"\d{2}-\d{4}\.\d{2}").sum(),
          " NN-NNNN", soc.str.fullmatch(r"\d{2}-\d{4}").sum(),
          " other", (~soc.str.fullmatch(r"\d{2}-\d{4}(\.\d{2})?") & ~blank(soc)).sum())
    print("other SOC examples:", soc[~soc.str.fullmatch(r"\d{2}-\d{4}(\.\d{2})?") & ~blank(soc)].head(5).tolist())
    states = lca.WORKSITE_STATE.astype("string").str.strip()
    print("distinct worksite states:", states.nunique())

    ch["wage"] = annual(ch.WAGE_RATE_OF_PAY_FROM, ch.WAGE_UNIT_OF_PAY)
    ch["pw"] = annual(ch.PREVAILING_WAGE, ch.PW_UNIT_OF_PAY)
    ch["unit"] = ch.WAGE_UNIT_OF_PAY.astype("string").str.strip()
    ch["amount"] = num(ch.WAGE_RATE_OF_PAY_FROM)
    ch["level"] = lvl
    print("\n## wage (certified H-1B, annualized offered wage)")
    print("pay unit:\n" + ch.unit.value_counts().to_string())
    print(ch.groupby("level").wage.describe(percentiles=[.1, .5, .9]).round(0).to_string())
    hi, lo = ch[ch.wage > 1e6], ch[ch.wage < 30_000]
    print(f"> $1M: {len(hi):,}  < $30K: {len(lo):,}  (of {len(ch):,}, {100*(len(hi)+len(lo))/len(ch):.2f}%)")
    print("> $1M by unit:\n" + hi.unit.value_counts().to_string())
    print("> $1M, unit Hour, raw amount >= 1,000 (an annual salary typed as hourly):",
          ((hi.unit == "Hour") & (hi.amount >= 1000)).sum())
    print("> $1M with offered > 5x prevailing:", (hi.wage > 5 * hi.pw).sum())
    print("< $30K by unit:\n" + lo.unit.value_counts().to_string())
    print("< $30K, unit Year, raw amount < 500 (an hourly rate typed as annual):",
          ((lo.unit == "Year") & (lo.amount < 500)).sum())
    print("< $30K with offered >= prevailing:", int((lo.wage >= lo.pw * 0.995).sum()),
          " prevailing itself < $30K:", int((lo.pw < 30_000).sum()))
    print("examples > $1M:\n" + hi[["unit", "amount", "pw", "level"]].head(5).to_string())
    print("examples < $30K:\n" + lo[["unit", "amount", "pw", "level"]].head(5).to_string())
    print("median offered/prevailing:", round((ch.wage / ch.pw).median(), 3))
    return raw, lca, ch


def lca_figures(raw, ch):
    os.makedirs(FIG, exist_ok=True)
    # 1. offered wage by level, log x
    fig, ax = plt.subplots(figsize=(8, 4.5))
    bins = np.logspace(np.log10(10_000), np.log10(10_000_000), 80)
    colors = ["#4C78A8", "#59A14F", "#F28E2B", "#B07AA1"]
    for lv, c in zip(LEVELS, colors):
        w = ch.loc[ch.level == lv, "wage"].dropna()
        ax.hist(w, bins=bins, histtype="step", linewidth=1.8, color=c, label=f"Level {lv} (n={len(w):,}, median ${w.median()/1000:,.0f}K)")
    for x, t in [(30_000, "$30K"), (1e6, "$1M")]:
        ax.axvline(x, color="#888", linestyle="--", linewidth=1)
        ax.text(x, ax.get_ylim()[1] * 0.95, f" {t}", color="#555", va="top")
    ax.set_xscale("log")
    ax.set_xlabel("Annualized offered wage (USD, log scale)")
    ax.set_ylabel("Certified H-1B cases")
    ax.set_title("Offered wage by prevailing-wage level, FY2025–FY2026")
    ax.legend(frameon=False, fontsize=9)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(f"{FIG}/eda_wage_by_level.png", dpi=150)
    plt.close(fig)

    # 2. rows per quarterly file vs distinct cases kept
    kept = raw.sort_values(["fy", "q"]).drop_duplicates("CASE_NUMBER", keep="last").groupby(["fy", "q"]).size()
    rows = raw.groupby(["fy", "q"]).size()
    labels = [f"FY{fy % 100} Q{q}" for fy, q in rows.index]
    fig, ax = plt.subplots(figsize=(8, 4))
    x = np.arange(len(rows))
    ax.bar(x - 0.2, rows.values / 1000, 0.4, color="#4C78A8", label="rows in file")
    ax.bar(x + 0.2, kept.reindex(rows.index).values / 1000, 0.4, color="#9ECAE9", label="cases kept (latest file wins)")
    for i, (r, k) in enumerate(zip(rows.values, kept.reindex(rows.index).values)):
        if r - k:
            ax.text(i, r / 1000 + 4, f"-{r - k:,}", ha="center", fontsize=8, color="#555")
    ax.set_xticks(x, labels)
    ax.set_ylabel("Thousands")
    ax.set_title(f"LCA quarterly files: {len(raw):,} rows, {raw.CASE_NUMBER.nunique():,} distinct cases")
    ax.set_ylim(0, rows.max() / 1000 * 1.25)
    ax.legend(frameon=False, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(f"{FIG}/eda_lca_files.png", dpi=150)
    plt.close(fig)


def uscis_section(bronze):
    df = pd.concat([pq.read_table(f).to_pandas() for f in sorted(glob.glob(f"{bronze}/uscis_hub/fy=*/*.parquet"))],
                   ignore_index=True)
    print("\n## USCIS shape")
    print(df.groupby("Fiscal Year").size().to_string())
    print(f"rows {len(df):,}  cols {df.shape[1]}: {list(df.columns)}")
    counts = ["Initial Approval", "Initial Denial", "Continuing Approval", "Continuing Denial"]
    for c in counts:
        df[c + " n"] = num(df[c])
    print("\n## USCIS missing (blank or null)")
    print(pd.Series({c: int(blank(df[c]).sum()) for c in df.columns if not c.endswith(" n")}).to_string())
    print("totals:", {c: int(df[c + " n"].sum()) for c in counts})
    tax = df["Tax ID"].astype("string").str.replace(r"[^0-9]", "", regex=True)
    print("tax id length:\n" + tax.str.len().value_counts().sort_index().to_string())
    df["ia"] = df["Initial Approval n"]
    print("rows with 0 initial approvals:", int((df.ia == 0).sum()), " rows with all four counts 0:",
          int((df[[c + ' n' for c in counts]].sum(axis=1) == 0).sum()))
    per_emp = df.groupby(["Fiscal Year", "Employer"]).ia.sum()
    for fy, s in per_emp.groupby(level=0):
        s = s.sort_values(ascending=False)
        print(f"FY{fy}: {len(s):,} employer names, top 1% hold {100*s.head(max(1, len(s)//100)).sum()/s.sum():.1f}% "
              f"of initial approvals, median {s.median():.0f}")
    rows_per = df.groupby(["Fiscal Year", "Employer"]).size()
    print("employer names with 2+ rows in a year (one row per state/city/ZIP):", int((rows_per > 1).sum()))
    st = df.State.astype("string").str.strip()
    print("distinct states:", st.nunique(), " examples of odd states:",
          st[~st.str.fullmatch(r"[A-Z]{2}") & ~blank(st)].value_counts().head(5).to_dict())

    fig, ax = plt.subplots(figsize=(8, 4))
    for (fy, s), c in zip(per_emp.groupby(level=0), ["#4C78A8", "#59A14F", "#F28E2B"]):
        s = s[s > 0].sort_values(ascending=False).values
        ax.plot(np.arange(1, len(s) + 1), s, color=c, label=f"FY{fy} ({len(s):,} employers)")
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("Employer rank (log)"); ax.set_ylabel("Initial approvals (log)")
    ax.set_title("USCIS initial approvals per employer: a few employers hold most approvals")
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(f"{FIG}/eda_uscis_rank.png", dpi=150)
    plt.close(fig)


def spellings(bronze, silver):
    """Raw names (exact strings, DOL + USCIS) per employer_id: raw name -> normalize() -> silver employer_alias.
    Same definition as the warehouse's BRIDGE_EMPLOYER_ALIAS count."""
    from ingestion.coverage_check.check_coverage import normalize
    alias = pd.concat([pq.read_table(f).to_pandas()
                       for f in glob.glob(f"{silver}/employer_alias/**/*.parquet", recursive=True)])
    alias = alias.rename(columns={"source_system": "src", "name_normalized": "norm"})[["src", "norm", "employer_id"]]
    names = []
    for src, pattern, col in [("dol", "dol_lca/fy=*/q=*/*.parquet", "EMPLOYER_NAME"),
                              ("uscis", "uscis_hub/fy=*/*.parquet", "Employer")]:
        for f in glob.glob(f"{bronze}/{pattern}"):
            raw = pq.read_table(f, columns=[col]).column(0).to_pandas().dropna().unique()
            names.append(pd.DataFrame({"raw": raw, "src": src}))
    n = pd.concat(names).drop_duplicates()
    n["norm"] = n.raw.map(normalize)
    m = n.merge(alias.drop_duplicates(), on=["src", "norm"], how="left")
    per_id = m.dropna().groupby("employer_id").raw.nunique()
    by_case = m.dropna().assign(r=lambda d: d.raw.str.strip().str.upper()).groupby("employer_id").r.nunique()
    print("\n## employer spellings (raw names, DOL + USCIS)")
    print(f"distinct raw names {len(n):,} (unmapped {int(m.employer_id.isna().sum())})")
    print(f"employer ids {len(per_id):,}; with 2+ raw names {(per_id > 1).sum():,}; max {per_id.max()}; "
          f"ignoring case and spaces {(by_case > 1).sum():,}")
    top = per_id.sort_values(ascending=False).head(10)
    print("most names:", top.to_dict())

    fig, ax = plt.subplots(figsize=(8, 4))
    ax.barh(top.index[::-1], top.values[::-1], color="#4C78A8")
    for i, v in enumerate(top.values[::-1]):
        ax.text(v + 0.5, i, str(v), va="center", fontsize=9)
    ax.set_xlabel("Distinct raw names in DOL + USCIS files")
    ax.set_title(f"One employer, many names: {(per_id > 1).sum():,} employer ids have 2+ raw names")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(f"{FIG}/eda_employer_names.png", dpi=150)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bronze", required=True)
    ap.add_argument("--silver")
    a = ap.parse_args()
    raw, lca, ch = lca_section(a.bronze)
    lca_figures(raw, ch)
    uscis_section(a.bronze)
    if a.silver:
        spellings(a.bronze, a.silver)


if __name__ == "__main__":
    main()
