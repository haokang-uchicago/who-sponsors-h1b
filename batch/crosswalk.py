"""
Who Sponsors? -- employer name crosswalk (Stage 2, contract section 3)

Two steps, run from the repo root:

  1. suggest: turn a candidate export (raw employer spellings with FEIN and case counts) into a review sheet.
     Spellings that share a FEIN are grouped and given one proposed employer_id. Nothing is trusted yet.

       python -m batch.crosswalk suggest data/crosswalk_candidates.csv --top 100 --out data/crosswalk_review.csv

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
COMMON_FIRST_WORD = 20   # first words that start this many DOL names need a second word to link
PLACEHOLDER_FEIN = r"^(?:(\d)\1{8}|123456789)$"   # 000000000, 111111111, ..., 123456789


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
def suggest(candidates, targets, top_n=None, manual=None):
    """Group candidate spellings for review, one proposed employer_id per group.

    Spellings join a group when they normalize to the same name, share a DOL FEIN (placeholder FEINs ignored)
    and the same link key, or are a USCIS name whose tax ID last 4 matches a DOL FEIN with the same link key.
    The link key is the first word, or the first two words when the first word is common (see link_key).
    `n` is a count per spelling; groups are ranked by the DOL total (group_n). top_n keeps the biggest groups.
    Names already in crosswalk_manual.csv (`manual`) propose that employer_id and are flagged in_manual.
    Grouping is a suggestion only: a human checks every group before it goes into crosswalk_manual.csv."""
    require(candidates, CANDIDATE_COLUMNS, "candidate file")
    c = candidates.copy()
    c["source"] = c["source"].str.strip().str.lower()
    c["raw_name"] = c["raw_name"].str.strip()
    c["fein"] = c["fein"].str.replace(r"\D", "", regex=True)
    c["n"] = pd.to_numeric(c["n"], errors="coerce").fillna(0).astype(int)
    c["name_normalized"] = c["raw_name"].map(normalize)
    c = c[c["name_normalized"] != ""].reset_index(drop=True)

    is_dol, is_uscis = c["source"] == "dol", c["source"] == "uscis"
    # USCIS tax IDs are the last 4 digits and sometimes lose a leading zero ("612" -> "0612").
    c.loc[is_uscis & c["fein"].str.len().between(1, 3), "fein"] = c["fein"].str.zfill(4)
    # Link key: the first word, or the first two when the first word is common ("university", "american",
    # "advanced"), so a coincidental FEIN / tax-ID match between two different "university ..." names can't merge them.
    firsts = c.loc[is_dol, "name_normalized"].drop_duplicates().map(lambda n: significant_words(n)[:1])
    common = {w[0] for w, k in firsts.map(tuple).value_counts().items() if w and k >= COMMON_FIRST_WORD}
    c["link_key"] = c["name_normalized"].map(lambda n: link_key(n, common))

    # Union-find over normalized names. Identical normalized names (DOL or USCIS) are one node already.
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(names):
        names = list(dict.fromkeys(names))
        for other in names[1:]:
            parent[find(other)] = find(names[0])

    for norm in c["name_normalized"]:
        find(norm)
    # DOL: same full FEIN and same link key. The key keeps one state FEIN shared by many campuses
    # ("university of maryland ..." vs "towson university") from merging unrelated names.
    dol = c[is_dol & (c["fein"].str.len() == 9) & ~c["fein"].str.match(PLACEHOLDER_FEIN)]
    for _, names in dol.groupby(["fein", "link_key"])["name_normalized"]:
        union(names)
    # USCIS -> DOL: tax ID last 4 equals a DOL FEIN's last 4, and the same link key.
    dol_by_last4 = dict(zip(zip(dol["fein"].str[-4:], dol["link_key"]), dol["name_normalized"]))
    us = c[is_uscis & (c["fein"].str.len() == 4)]
    for fein, word, norm in zip(us["fein"], us["link_key"], us["name_normalized"]):
        hit = dol_by_last4.get((fein, word))
        if hit is not None:
            union([hit, norm])
    c["group"] = c["name_normalized"].map(find)

    target_by_norm = {}
    if "employer_name" in targets.columns:
        for _, t in targets[targets["employer_name"].fillna("") != ""].iterrows():
            target_by_norm[normalize(t["employer_name"])] = t["employer_id"]

    manual_by_norm = {}
    if manual is not None and len(manual):
        manual_by_norm = dict(zip(manual["raw_name"].map(normalize), manual["employer_id"]))
    c["target_id"] = c["name_normalized"].map({**target_by_norm, **manual_by_norm})   # manual wins
    c["manual_id"] = c["name_normalized"].map(manual_by_norm)
    by = c.groupby("group")
    top = (c.sort_values(["group", "source", "n", "raw_name"], ascending=[True, True, False, True])   # 'dol' first
            .drop_duplicates("group").set_index("group"))
    groups = pd.DataFrame({
        "group_n": c["n"].where(c["source"] == "dol", 0).groupby(c["group"]).sum(),
        "group_n_uscis": c["n"].where(c["source"] == "uscis", 0).groupby(c["group"]).sum(),
        "n_names": by["name_normalized"].nunique(),
        "target_id": by["target_id"].first(),
        "in_manual": by["manual_id"].count() > 0,
        "proposed_canonical": top["raw_name"],
    })
    groups["on_target_list"] = groups["target_id"].notna()
    groups["proposed_employer_id"] = groups["target_id"].fillna(groups["proposed_canonical"].map(make_id))
    groups = groups.drop(columns="target_id").reset_index().sort_values(
        ["group_n", "group_n_uscis", "group"], ascending=[False, False, True])
    if top_n:
        groups = groups.head(top_n)
    groups["rank"] = range(1, len(groups) + 1)
    review = c.merge(groups, on="group")
    review = review.sort_values(["rank", "source", "n"], ascending=[True, True, False])
    return review[["rank", "proposed_employer_id", "proposed_canonical", "group_n", "group_n_uscis", "n_names",
                   "on_target_list", "in_manual", "source", "raw_name", "name_normalized", "fein", "n"]].reset_index(drop=True)


def significant_words(norm):
    return [w for w in norm.split() if w not in ("the", "and", "of")]


def link_key(norm, common=frozenset()):
    """'the university of michigan' -> 'university michigan' if 'university' is common; 'tata consultancy' -> 'tata'."""
    words = significant_words(norm)
    return " ".join(words[:2] if words and words[0] in common else words[:1])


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
    s.add_argument("--manual", type=Path, default=MANUAL)
    s.add_argument("--top", type=int, default=None, help="keep only the N biggest groups (by DOL count)")
    args = ap.parse_args(argv)

    targets = read_csv(args.targets)
    try:
        if args.cmd == "build":
            crosswalk = build(read_csv(args.manual), targets)
            crosswalk.to_csv(args.out, index=False)
            print(f"wrote {args.out}\n{summary(crosswalk, targets)}")
        else:
            review = suggest(read_csv(args.candidates), targets, args.top, read_csv(args.manual) if args.manual.exists() else None)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            review.to_csv(args.out, index=False)
            print(f"wrote {args.out}: {len(review)} spellings in {review['proposed_employer_id'].nunique()} groups")
    except CrosswalkError as e:
        sys.exit(f"crosswalk error:\n{e}")


if __name__ == "__main__":
    main()
