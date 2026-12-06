"""
Who Sponsors? -- employer name crosswalk (Stage 2, contract section 3)

Two steps, run from the repo root:

  1. suggest: turn a candidate export (raw employer spellings with FEIN and case counts) into a review sheet.
     Spellings that share a FEIN are grouped and given one proposed employer_id. Nothing is trusted yet.

       python -m batch.crosswalk suggest data/crosswalk_candidates.csv --out data/crosswalk_review.csv

  2. build: read the hand-checked mapping (ref/crosswalk_manual.csv) and write ref/employer_crosswalk.csv
     in the contract format. This is the file the Snowflake build and Cloud SQL load pick up.

       python -m batch.crosswalk build

ref/crosswalk_manual.csv is the source of truth and is edited by hand, one row per raw spelling:
  employer_id, employer_name_canonical, source (dol | uscis), raw_name, tax_id_last4, match_method, note
match_method defaults to "manual". raw_name is the name exactly as it appears in the DOL / USCIS file;
the normalized columns are always computed here with normalize() from check_coverage.py, never typed by
hand, because downstream joins on that exact string.

Candidate exports and review sheets contain data, so keep them under data/ (gitignored), not ref/.
"""
import argparse
import re
import sys
from pathlib import Path

import pandas as pd

from ingestion.coverage_check.check_coverage import normalize

REPO = Path(__file__).resolve().parents[1]
MANUAL = REPO / "ref" / "crosswalk_manual.csv"
TARGETS = REPO / "ref" / "target_employers.csv"
OUT = REPO / "ref" / "employer_crosswalk.csv"

CROSSWALK_COLUMNS = ["employer_id", "employer_name_canonical", "dol_name_normalized", "uscis_name_normalized",
                     "uscis_tax_id_last4", "platform", "slug", "match_method"]
MANUAL_COLUMNS = ["employer_id", "employer_name_canonical", "source", "raw_name",
                  "tax_id_last4", "match_method", "note"]
CANDIDATE_COLUMNS = ["source", "raw_name", "fein", "n"]
MATCH_METHODS = {"exact_norm", "manual", "fuzzy"}
SOURCES = {"dol", "uscis"}
ID_RE = re.compile(r"^[a-z0-9_]+$")


class CrosswalkError(ValueError):
    pass


def make_id(name):
    """'Cognizant Technology Solutions US Corp' -> 'cognizant_technology_solutions'."""
    return normalize(name).replace(" ", "_")


def read_csv(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def require(df, columns, what):
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise CrosswalkError(f"{what} is missing columns {missing}; has {list(df.columns)}")


# ---------------------------------------------------------------- build
def build(manual, targets):
    """Hand-checked mapping + target board list -> contract-format crosswalk. Raises CrosswalkError on bad input."""
    require(manual, ["employer_id", "employer_name_canonical", "source", "raw_name"], "crosswalk_manual.csv")
    m = manual.copy()
    for col in MANUAL_COLUMNS:
        if col not in m.columns:
            m[col] = ""
        m[col] = m[col].fillna("").astype(str).str.strip()
    m = m[m["raw_name"] != ""]
    m["source"] = m["source"].str.lower()
    m["match_method"] = m["match_method"].replace("", "manual").str.lower()
    m["name_normalized"] = m["raw_name"].map(normalize)

    errors = []
    line = lambda i: f"crosswalk_manual.csv line {i + 2}"   # +1 header, +1 for 1-based
    for i, r in m.iterrows():
        if not ID_RE.match(r["employer_id"]):
            errors.append(f"{line(i)}: employer_id {r['employer_id']!r} must be lowercase letters, digits, _")
        if r["source"] not in SOURCES:
            errors.append(f"{line(i)}: source {r['source']!r} must be one of {sorted(SOURCES)}")
        if r["match_method"] not in MATCH_METHODS:
            errors.append(f"{line(i)}: match_method {r['match_method']!r} must be one of {sorted(MATCH_METHODS)}")
        if not r["name_normalized"]:
            errors.append(f"{line(i)}: {r['raw_name']!r} normalizes to an empty string")
        if r["tax_id_last4"] and not re.fullmatch(r"\d{4}", r["tax_id_last4"]):
            errors.append(f"{line(i)}: tax_id_last4 {r['tax_id_last4']!r} must be 4 digits")
        if r["tax_id_last4"] and r["source"] != "uscis":
            errors.append(f"{line(i)}: tax_id_last4 only applies to uscis rows")

    # One normalized name -> one employer: the warehouse join keeps only one id per name.
    ids = m.groupby(["source", "name_normalized"])["employer_id"].unique()
    for (source, norm), emp in ids.items():
        if len(emp) > 1:
            errors.append(f"{source} name {norm!r} is mapped to several employer_ids: {sorted(emp)}")
    # One canonical name per employer: DIM_EMPLOYER takes a single name.
    names = m[m["employer_name_canonical"] != ""].groupby("employer_id")["employer_name_canonical"].unique()
    for emp, n in names.items():
        if len(n) > 1:
            errors.append(f"employer_id {emp!r} has several canonical names: {sorted(n)}")
    missing_name = set(m["employer_id"]) - set(names.index)
    for emp in sorted(missing_name):
        errors.append(f"employer_id {emp!r} has no employer_name_canonical")
    if errors:
        raise CrosswalkError("\n".join(errors))

    t = targets.copy()
    t["employer_id"] = t["employer_id"].str.strip()
    boards = t.drop_duplicates("employer_id").set_index("employer_id")[["platform", "slug"]]
    canonical = names.map(lambda n: n[0])

    out = m.drop_duplicates(["employer_id", "source", "name_normalized", "tax_id_last4"]).copy()
    out["employer_name_canonical"] = out["employer_id"].map(canonical)
    out["dol_name_normalized"] = out["name_normalized"].where(out["source"] == "dol", "")
    out["uscis_name_normalized"] = out["name_normalized"].where(out["source"] == "uscis", "")
    out["uscis_tax_id_last4"] = out["tax_id_last4"]
    out["platform"] = out["employer_id"].map(boards["platform"]).fillna("")
    out["slug"] = out["employer_id"].map(boards["slug"]).fillna("")
    out = out.sort_values(["employer_id", "source", "name_normalized"])
    return out[CROSSWALK_COLUMNS].reset_index(drop=True)


def summary(crosswalk, targets):
    lines = [f"{len(crosswalk)} rows, {crosswalk['employer_id'].nunique()} employers "
             f"({(crosswalk['dol_name_normalized'] != '').sum()} DOL spellings, "
             f"{(crosswalk['uscis_name_normalized'] != '').sum()} USCIS spellings)"]
    covered = set(crosswalk["employer_id"])
    todo = [e for e in targets["employer_id"] if e not in covered]
    lines.append(f"{len(targets) - len(todo)} of {len(targets)} polled boards have crosswalk rows")
    if todo:
        lines.append("not in crosswalk yet (falls back to name matching): " + ", ".join(todo))
    return "\n".join(lines)


# ---------------------------------------------------------------- suggest
def suggest(candidates, targets):
    """Group candidate spellings for review: same normalized name or same FEIN -> one group, one proposed id."""
    require(candidates, CANDIDATE_COLUMNS, "candidate file")
    c = candidates.copy()
    c["source"] = c["source"].str.strip().str.lower()
    c["raw_name"] = c["raw_name"].str.strip()
    c["fein"] = c["fein"].str.replace(r"\D", "", regex=True)
    c["n"] = pd.to_numeric(c["n"], errors="coerce").fillna(0).astype(int)
    c["name_normalized"] = c["raw_name"].map(normalize)
    c = c[c["name_normalized"] != ""].reset_index(drop=True)

    # Union-find over normalized names, linked by a shared full FEIN (DOL only; USCIS has the last 4 digits).
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for norm in c["name_normalized"]:
        find(norm)
    for _, names in c[c["fein"].str.len() == 9].groupby("fein")["name_normalized"]:
        names = list(dict.fromkeys(names))
        for other in names[1:]:
            parent[find(other)] = find(names[0])
    c["group"] = c["name_normalized"].map(find)

    target_by_norm = {}
    if "employer_name" in targets.columns:
        for _, t in targets[targets["employer_name"].fillna("") != ""].iterrows():
            target_by_norm[normalize(t["employer_name"])] = t["employer_id"]

    rows = []
    for root, g in c.groupby("group"):
        top = g.sort_values(["n", "raw_name"], ascending=[False, True]).iloc[0]
        hit = next((target_by_norm[x] for x in g["name_normalized"] if x in target_by_norm), None)
        rows.append({"group": root, "proposed_employer_id": hit or make_id(top["raw_name"]),
                     "proposed_canonical": top["raw_name"], "group_n": int(g["n"].sum()),
                     "on_target_list": bool(hit)})
    review = c.join(pd.DataFrame(rows).set_index("group"), on="group")
    review = review.sort_values(["group_n", "group", "n"], ascending=[False, True, False])
    return review[["proposed_employer_id", "proposed_canonical", "group_n", "on_target_list",
                   "source", "raw_name", "name_normalized", "fein", "n"]].reset_index(drop=True)


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="ref/crosswalk_manual.csv -> ref/employer_crosswalk.csv")
    b.add_argument("--manual", type=Path, default=MANUAL)
    b.add_argument("--targets", type=Path, default=TARGETS)
    b.add_argument("--out", type=Path, default=OUT)
    s = sub.add_parser("suggest", help="candidate export -> review sheet")
    s.add_argument("candidates", type=Path, help=f"CSV with columns {CANDIDATE_COLUMNS}")
    s.add_argument("--targets", type=Path, default=TARGETS)
    s.add_argument("--out", type=Path, default=REPO / "data" / "crosswalk_review.csv")
    args = ap.parse_args(argv)

    targets = read_csv(args.targets)
    try:
        if args.cmd == "build":
            crosswalk = build(read_csv(args.manual), targets)
            crosswalk.to_csv(args.out, index=False)
            print(f"wrote {args.out}\n{summary(crosswalk, targets)}")
        else:
            review = suggest(read_csv(args.candidates), targets)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            review.to_csv(args.out, index=False)
            print(f"wrote {args.out}: {len(review)} spellings in {review['proposed_employer_id'].nunique()} groups")
    except CrosswalkError as e:
        sys.exit(f"crosswalk error:\n{e}")


if __name__ == "__main__":
    main()
