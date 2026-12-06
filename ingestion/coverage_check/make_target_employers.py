"""Turn coverage_results.csv (from check_coverage.py) into ref/target_employers.csv.

Columns: employer_id, platform, slug   (contract: docs/data_contracts.md section 1)
employer_id = our key. For now it is the slug; the crosswalk owner (Tingting) may remap it.

Usage: python -m ingestion.coverage_check.make_target_employers coverage_results.csv --max 100
"""
import argparse

import pandas as pd


def build(coverage, max_employers=100, min_jobs=1):
    df = coverage[(coverage["platform"].fillna("") != "") & (coverage["open_jobs"] >= min_jobs)]
    df = df.sort_values("rank").drop_duplicates(["platform", "slug"]).head(max_employers)
    out = pd.DataFrame({"employer_id": df["slug"], "platform": df["platform"], "slug": df["slug"],
                        "employer_name": df["employer"], "lca_count": df["lca_count"]})
    return out.reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("coverage_csv")
    ap.add_argument("--max", type=int, default=100)
    ap.add_argument("--min-jobs", type=int, default=1)
    ap.add_argument("--out", default="ref/target_employers.csv")
    a = ap.parse_args()
    out = build(pd.read_csv(a.coverage_csv), a.max, a.min_jobs)
    out.to_csv(a.out, index=False)
    print(f"wrote {a.out}: {len(out)} employers")


if __name__ == "__main__":
    main()
