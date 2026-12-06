"""Turn coverage_results.csv (from check_coverage.py) into ref/target_employers.csv.

Columns: employer_id, platform, slug   (contract: docs/data_contracts.md section 1)
employer_id = our key. For now it is the slug; the crosswalk owner (Tingting) may remap it.

Optional --extra FILE adds hand-found boards (columns employer_id, platform, slug) that the coverage check
missed. Rows already found by the check are skipped. Each output row has a `source` column.

Usage: python -m ingestion.coverage_check.make_target_employers coverage_results.csv --max 100 \
           --extra ref/extra_employers.csv --exclude ref/excluded_boards.csv

The coverage check guesses slugs from company names, so some boards belong to a DIFFERENT company (e.g. `capital`
is not Capital One). Spot-check, and list wrong ones in ref/excluded_boards.csv.
"""
import argparse

import pandas as pd


def build(coverage, max_employers=100, min_jobs=1, extra=None, exclude=None):
    df = coverage[(coverage["platform"].fillna("") != "") & (coverage["open_jobs"] >= min_jobs)]
    bad = set(zip(exclude["platform"], exclude["slug"])) if exclude is not None else set()
    df = df[[(p, s) not in bad for p, s in zip(df["platform"], df["slug"])]]
    df = df.sort_values("rank").drop_duplicates(["platform", "slug"]).head(max_employers)
    out = pd.DataFrame({"employer_id": df["slug"], "platform": df["platform"], "slug": df["slug"],
                        "employer_name": df["employer"], "lca_count": df["lca_count"],
                        "source": "coverage_check"})
    if extra is not None:
        have = set(zip(out["platform"], out["slug"]))
        add = extra[[(p, s) not in have for p, s in zip(extra["platform"], extra["slug"])]]
        add = pd.DataFrame({"employer_id": add["employer_id"], "platform": add["platform"], "slug": add["slug"],
                            "employer_name": "", "lca_count": pd.NA, "source": "hand_picked"})
        out = pd.concat([out, add], ignore_index=True)
    return out.reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("coverage_csv")
    ap.add_argument("--max", type=int, default=100)
    ap.add_argument("--min-jobs", type=int, default=1)
    ap.add_argument("--exclude", help="CSV of wrong-company boards to drop: platform,slug,reason")
    ap.add_argument("--extra", help="CSV of hand-found boards: employer_id,platform,slug")
    ap.add_argument("--out", default="ref/target_employers.csv")
    a = ap.parse_args()
    extra = pd.read_csv(a.extra, dtype=str) if a.extra else None
    exclude = pd.read_csv(a.exclude, dtype=str) if a.exclude else None
    out = build(pd.read_csv(a.coverage_csv), a.max, a.min_jobs, extra, exclude)
    out.to_csv(a.out, index=False)
    print(f"wrote {a.out}: {len(out)} employers")


if __name__ == "__main__":
    main()
