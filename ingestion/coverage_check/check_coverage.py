"""
Who Sponsors? -- coverage check

Question this answers:
  Of the top N H-1B sponsoring employers in an LCA disclosure file,
  how many have a public job board on Greenhouse or Lever that we can poll?
  For those that do, how many postings include a salary range or mention sponsorship?

Usage (on your own computer):
  pip install pandas openpyxl requests
  python check_coverage.py LCA_Dislclosure_Data_FY2026_Q3.xlsx --top 300

Optional: add slugs you found by hand (e.g. from a company's careers URL) in
overrides.csv with columns: employer,platform,slug   (platform = greenhouse or lever)
  python check_coverage.py LCA_...xlsx --top 300 --overrides overrides.csv

Outputs:
  top_sponsors.csv      top N employers with LCA counts
  coverage_results.csv  one row per employer: platform, slug, #jobs, salary/sponsorship stats
  printed summary       coverage within top 100 / 200 / 300 ...

Notes:
  * Reading a full-year LCA .xlsx can take several minutes; this is normal.
  * Slugs are guessed from the employer name, so the result is a LOWER bound:
    companies that use Greenhouse/Lever under an unexpected slug will be missed.
    Spot-check the biggest misses by opening their careers page and looking for
    "greenhouse.io" or "lever.co" in the URL, then add them to overrides.csv.
  * Requests are spaced out (--sleep) to be polite to the public APIs.
"""

import argparse
import re
import sys
import time

import pandas as pd
import requests

GREENHOUSE_BOARD = "https://boards-api.greenhouse.io/v1/boards/{slug}"
GREENHOUSE_JOBS = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
LEVER_POSTINGS = "https://api.lever.co/v0/postings/{slug}?mode=json"

SUFFIXES = {
    "inc", "incorporated", "llc", "l", "c", "lc", "llp", "lp", "ltd", "limited", "corp",
    "corporation", "co", "company", "plc", "pc", "pllc", "na", "n", "a", "us", "usa",
    "holdings", "group",
}
SALARY_RE = re.compile(r"\$\s?\d{2,3}(,\d{3}|k|K)")
NO_SPONSOR_RE = re.compile(
    r"(not|unable to|cannot|can't|won't|will not|do not|does not)\s+(be able to\s+)?"
    r"(provide|offer|support)?\s*(visa\s+)?sponsor", re.I)
SPONSOR_RE = re.compile(r"sponsor|h-?1b|visa", re.I)


def find_col(df, *candidates):
    cols = {c.upper().strip(): c for c in df.columns}
    for cand in candidates:
        if cand in cols:
            return cols[cand]
    sys.exit(f"Could not find any of {candidates}. Columns in file: {list(df.columns)}")


def normalize(name):
    s = str(name).lower().replace("&", " and ")
    s = re.sub(r"\([^)]*\)", " ", s)          # drop parentheticals
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    words = [w for w in s.split() if w]
    while words and words[-1] in SUFFIXES:   # strip trailing legal suffixes
        words.pop()
    return " ".join(words)


def slug_candidates(norm):
    words = norm.split()
    if not words:
        return []
    cands = ["".join(words), "-".join(words), words[0]]
    if len(words) >= 2:
        cands.append("".join(words[:2]))
    seen, out = set(), []
    for c in cands:
        if c and c not in seen and len(c) >= 3:
            seen.add(c)
            out.append(c)
    return out


def text_stats(texts):
    n = len(texts)
    salary = sum(bool(SALARY_RE.search(t)) for t in texts)
    no_sp = sum(bool(NO_SPONSOR_RE.search(t)) for t in texts)
    any_sp = sum(bool(SPONSOR_RE.search(t)) for t in texts)
    return n, salary, any_sp, no_sp


def strip_html(html):
    import html as htmlmod
    return re.sub(r"<[^>]+>", " ", htmlmod.unescape(html or ""))


def try_greenhouse(session, slug, timeout):
    r = session.get(GREENHOUSE_BOARD.format(slug=slug), timeout=timeout)
    if r.status_code != 200:
        return None
    board_name = r.json().get("name", "")
    r2 = session.get(GREENHOUSE_JOBS.format(slug=slug), timeout=timeout)
    jobs = r2.json().get("jobs", []) if r2.status_code == 200 else []
    texts = [strip_html(j.get("content", "")) for j in jobs]
    return board_name, text_stats(texts)


def try_lever(session, slug, timeout):
    r = session.get(LEVER_POSTINGS.format(slug=slug), timeout=timeout)
    if r.status_code != 200:
        return None
    data = r.json()
    if not isinstance(data, list) or not data:   # empty list = no live board
        return None
    texts = []
    for p in data:
        t = (p.get("descriptionPlain") or "") + " " + (p.get("additionalPlain") or "")
        if p.get("salaryRange"):
            t += " $100,000"                       # structured salary present
        texts.append(t)
    return "", text_stats(texts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("lca_file")
    ap.add_argument("--top", type=int, default=300)
    ap.add_argument("--sleep", type=float, default=0.3, help="seconds between requests")
    ap.add_argument("--timeout", type=float, default=10)
    ap.add_argument("--overrides", help="CSV with employer,platform,slug")
    args = ap.parse_args()

    print(f"Reading {args.lca_file} (this can take a few minutes)...")
    read = pd.read_csv if args.lca_file.lower().endswith(".csv") else pd.read_excel
    df = read(args.lca_file, dtype=str)
    c_emp = find_col(df, "EMPLOYER_NAME")
    c_visa = find_col(df, "VISA_CLASS")
    c_status = find_col(df, "CASE_STATUS")

    h1b = df[df[c_visa].str.upper().str.strip().eq("H-1B")
             & df[c_status].str.upper().str.contains("CERTIFIED", na=False)
             & ~df[c_status].str.upper().str.contains("WITHDRAWN", na=False)].copy()
    print(f"{len(df):,} rows in file; {len(h1b):,} certified H-1B LCAs")

    h1b["norm"] = h1b[c_emp].map(normalize)
    top = (h1b.groupby("norm")
              .agg(lca_count=(c_emp, "size"), example_name=(c_emp, lambda s: s.mode().iat[0]))
              .sort_values("lca_count", ascending=False)
              .head(args.top)
              .reset_index())
    top.insert(0, "rank", range(1, len(top) + 1))
    top.to_csv("top_sponsors.csv", index=False)
    print(f"Wrote top_sponsors.csv ({len(top)} employers)\n")

    overrides = {}
    if args.overrides:
        ov = pd.read_csv(args.overrides, dtype=str)
        for _, r in ov.iterrows():
            overrides.setdefault(normalize(r["employer"]), []).append(
                (r["platform"].strip().lower(), r["slug"].strip()))

    session = requests.Session()
    session.headers["User-Agent"] = "who-sponsors-class-project/0.1 (coverage check)"
    rows = []
    for _, r in top.iterrows():
        attempts = overrides.get(r["norm"]) or (
            [("greenhouse", s) for s in slug_candidates(r["norm"])]
            + [("lever", s) for s in slug_candidates(r["norm"])])
        hit = None
        for platform, slug in attempts:
            try:
                fn = try_greenhouse if platform == "greenhouse" else try_lever
                res = fn(session, slug, args.timeout)
            except (requests.RequestException, ValueError):
                res = None
            time.sleep(args.sleep)
            if res:
                hit = (platform, slug, res)
                break
        rec = {"rank": r["rank"], "employer": r["example_name"], "lca_count": r["lca_count"],
               "platform": "", "slug": "", "board_name": "", "open_jobs": 0,
               "jobs_with_salary": 0, "jobs_mentioning_sponsorship": 0, "jobs_saying_no_sponsorship": 0}
        if hit:
            platform, slug, (board_name, (n, sal, sp, nosp)) = hit
            rec.update(platform=platform, slug=slug, board_name=board_name, open_jobs=n,
                       jobs_with_salary=sal, jobs_mentioning_sponsorship=sp,
                       jobs_saying_no_sponsorship=nosp)
        rows.append(rec)
        mark = f"{rec['platform']}:{rec['slug']} ({rec['open_jobs']} jobs)" if hit else "-"
        print(f"{r['rank']:>4}. {r['example_name'][:45]:<45} {mark}")

    out = pd.DataFrame(rows)
    out.to_csv("coverage_results.csv", index=False)

    print("\n=== Summary (lower bound: guessed slugs only) ===")
    for k in sorted({k for k in (100, 200, 300, 500) if k < len(out)} | {len(out)}):
        sub = out.head(k)
        hits = sub[sub["platform"] != ""]
        print(f"Top {k:>3}: {len(hits):>3} employers on Greenhouse/Lever "
              f"(greenhouse {sum(hits.platform == 'greenhouse')}, lever {sum(hits.platform == 'lever')}); "
              f"{int(hits.open_jobs.sum()):,} open jobs; "
              f"{int(hits.lca_count.sum()):,} of {int(sub.lca_count.sum()):,} LCAs covered")
    hits = out[out["platform"] != ""]
    if len(hits) and hits.open_jobs.sum():
        tot = hits.open_jobs.sum()
        print(f"Among open jobs found: {hits.jobs_with_salary.sum()/tot:.0%} show a salary, "
              f"{hits.jobs_mentioning_sponsorship.sum()/tot:.0%} mention sponsorship/visa, "
              f"{hits.jobs_saying_no_sponsorship.sum()/tot:.0%} say they do not sponsor")
    print("Wrote coverage_results.csv")


if __name__ == "__main__":
    main()
