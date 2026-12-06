"""Load upstream files into Snowflake STAGING (all columns as strings), with a row-count audit.

  python snowflake/load_staging.py --bronze                 # everything in GCS bronze/ + silver/job_posting_event/
  python snowflake/load_staging.py --files a.parquet ... --source dol_lca   # ad-hoc files (fy/q read from the name)
  python snowflake/load_staging.py --sample                 # hand-made snowflake/sample/sample_*.csv (truncates first)
  python snowflake/load_staging.py --refs                   # only the ref/ CSVs (target employers, crosswalk, DOL stats)

  --only dol_lca job_events   limit --bronze to some sources (dol_lca, uscis_hub, oflc_wage, job_events)
  --truncate                  empty the loaded sources' STAGING tables first (e.g. switching from local files to bronze)

Posting events are incremental: --bronze loads only part files not yet in LOAD_AUDIT, so a scheduled
`warehouse.py all --bronze --only job_events` stays fast as the stream grows.

--bronze, --files and --sample also reload the ref/ CSVs. Storage follows ingestion.common.Store:
gs://$GCS_BUCKET, or a local folder with the same layout when STORAGE_ROOT is set.

Re-loading a file replaces its rows (DELETE by _SOURCE_FILE, then insert), so every command is safe to re-run.
Every load writes one STAGING.LOAD_AUDIT row: rows in the file vs rows that landed (DQ check 7a).
"""
import argparse
import io
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))       # for ingestion.* (Store, normalize)

DB = "WHO_SPONSORS"
SCHEMA = "STAGING"

# Columns of each STAGING table (must match sql/01_staging.sql), excluding metadata and *_NORM.
LCA_COLUMNS = [
    "CASE_NUMBER", "CASE_STATUS", "RECEIVED_DATE", "DECISION_DATE", "ORIGINAL_CERT_DATE", "VISA_CLASS",
    "JOB_TITLE", "SOC_CODE", "SOC_TITLE", "FULL_TIME_POSITION", "BEGIN_DATE", "END_DATE",
    "TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT", "CONTINUED_EMPLOYMENT", "CHANGE_PREVIOUS_EMPLOYMENT",
    "NEW_CONCURRENT_EMPLOYMENT", "CHANGE_EMPLOYER", "AMENDED_PETITION", "EMPLOYER_NAME", "EMPLOYER_FEIN",
    "EMPLOYER_CITY", "EMPLOYER_STATE", "EMPLOYER_POSTAL_CODE", "NAICS_CODE", "WORKSITE_CITY",
    "WORKSITE_COUNTY", "WORKSITE_STATE", "WORKSITE_POSTAL_CODE", "WAGE_RATE_OF_PAY_FROM",
    "WAGE_RATE_OF_PAY_TO", "WAGE_UNIT_OF_PAY", "PREVAILING_WAGE", "PW_UNIT_OF_PAY", "PW_WAGE_LEVEL",
    "H_1B_DEPENDENT", "WILLFUL_VIOLATOR",
]
USCIS_COLUMNS = ["FISCAL_YEAR", "EMPLOYER", "TAX_ID", "NAICS", "CITY", "STATE", "ZIP", "INITIAL_APPROVALS",
                 "INITIAL_DENIALS", "CONTINUING_APPROVALS", "CONTINUING_DENIALS"]
OFLC_COLUMNS = ["AREA", "SOC_CODE", "GEO_LVL", "LEVEL1", "LEVEL2", "LEVEL3", "LEVEL4", "AVERAGE", "LABEL"]
EVENT_COLUMNS = ["EVENT_ID", "SOURCE", "SLUG", "JOB_ID", "EVENT_TYPE", "TITLE", "LOCATION_RAW", "SALARY_MIN",
                 "SALARY_MAX", "MENTIONS_NO_SPONSORSHIP", "UPDATED_AT", "POLLED_AT"]
TARGET_COLUMNS = ["EMPLOYER_ID", "PLATFORM", "SLUG", "EMPLOYER_NAME", "LCA_COUNT", "SOURCE"]
CROSSWALK_COLUMNS = ["EMPLOYER_ID", "EMPLOYER_NAME_CANONICAL", "DOL_NAME_NORMALIZED", "USCIS_NAME_NORMALIZED",
                     "USCIS_TAX_ID_LAST4", "PLATFORM", "SLUG", "MATCH_METHOD"]
DOL_STATS_COLUMNS = ["FISCAL_YEAR", "FISCAL_QUARTER", "METRIC", "VALUE", "SOURCE_URL"]

# Publishers rename columns between releases. After canon() each target takes the first matching source column.
ALIASES = {
    "uscis_hub": {
        "FISCAL_YEAR": [r"FISCAL_YEAR"],
        "EMPLOYER": [r"EMPLOYER", r"EMPLOYER_PETITIONER_NAME", r"EMPLOYER_NAME", r"PETITIONER_NAME"],
        "TAX_ID": [r"TAX_ID.*"],
        "NAICS": [r"NAICS.*", r"INDUSTRY_NAICS_CODE"],
        "CITY": [r"CITY", r"PETITIONER_CITY"],
        "STATE": [r"STATE", r"PETITIONER_STATE"],
        "ZIP": [r"ZIP.*", r"PETITIONER_ZIP.*"],
        "INITIAL_APPROVALS": [r"INITIAL_APPROVALS?", r"NEW_EMPLOYMENT_APPROVALS?"],
        "INITIAL_DENIALS": [r"INITIAL_DENIALS?", r"NEW_EMPLOYMENT_DENIALS?"],
        "CONTINUING_APPROVALS": [r"CONTINUING_APPROVALS?", r"CONTINUATION_APPROVALS?"],
        "CONTINUING_DENIALS": [r"CONTINUING_DENIALS?", r"CONTINUATION_DENIALS?"],
    },
    "oflc_wage": {"SOC_CODE": [r"SOC_?CODE"], "GEO_LVL": [r"GEO_?LVL"]},
    "dol_lca": {"H_1B_DEPENDENT": [r"H_?1_?B_DEPENDENT"]},
}

SPECS = {  # source -> (table, columns, column holding the employer name to normalize)
    "dol_lca": ("LCA_RAW", LCA_COLUMNS, "EMPLOYER_NAME"),
    "uscis_hub": ("USCIS_RAW", USCIS_COLUMNS, "EMPLOYER"),
    "oflc_wage": ("OFLC_WAGE_RAW", OFLC_COLUMNS, None),
    "job_events": ("JOB_POSTING_EVENT", EVENT_COLUMNS, None),
    "target_employers": ("TARGET_EMPLOYERS", TARGET_COLUMNS, "EMPLOYER_NAME"),
    "crosswalk": ("EMPLOYER_CROSSWALK", CROSSWALK_COLUMNS, None),
    "dol_stats": ("DOL_SELECTED_STATISTICS", DOL_STATS_COLUMNS, None),
}
HAS_FY = {"dol_lca", "uscis_hub", "oflc_wage"}


# ---------------------------------------------------------------- pure helpers (unit-tested)
def canon(col):
    """'Employer (Petitioner) Name' -> 'EMPLOYER_PETITIONER_NAME'; 'H-1B_DEPENDENT' -> 'H_1B_DEPENDENT'."""
    s = str(col).replace("﻿", "").strip().upper()
    return re.sub(r"_+", "_", re.sub(r"[^A-Z0-9]", "_", s)).strip("_")


def map_columns(df, source):
    """Rename/select df columns to the STAGING columns of `source`. Returns (frame, missing_columns)."""
    _, columns, _ = SPECS[source]
    by_canon = {}
    for c in df.columns:
        by_canon.setdefault(canon(c), c)
    aliases = ALIASES.get(source, {})
    out, missing = {}, []
    for target in columns:
        src = by_canon.get(target)
        if src is None:
            for pattern in aliases.get(target, []):
                hit = next((orig for cn, orig in by_canon.items() if re.fullmatch(pattern, cn)), None)
                if hit is not None:
                    src = hit
                    break
        if src is None:
            missing.append(target)
            out[target] = [None] * len(df)
        else:
            out[target] = df[src].tolist()
    return pd.DataFrame(out, columns=columns), missing


def to_str_or_none(v):
    """Bronze is all-string, but Spark-written events carry doubles/booleans. NaN/None -> None."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return str(v)


def name_norm(name, _cache={}):
    """Same normalize() as the coverage check; falls back to the lower-cased name if it strips to ''."""
    if name is None:
        return None
    if name not in _cache:
        from ingestion.coverage_check.check_coverage import normalize
        n = normalize(name)
        _cache[name] = n or (re.sub(r"\s+", " ", str(name).strip().lower()) or None)
    return _cache[name]


def parse_fy_q(path):
    """Read fiscal year / quarter from 'fy=2026/q=3/...', 'FY2026_Q3', 'year=2026' or 'h1b_datahubexport-2023'."""
    p = str(path)
    fy = re.search(r"(?:fy=|FY|year=|datahubexport-)(\d{4})", p, re.I)
    q = re.search(r"(?:q=|_Q)([1-4])(?:\D|$)", p, re.I)
    return (int(fy.group(1)) if fy else None, int(q.group(1)) if q else None)


def prepare(df, source, source_file, fy=None, q=None, loaded_at=None):
    """Raw frame -> frame ready for write_pandas into the STAGING table. Returns (frame, missing)."""
    out, missing = map_columns(df, source)
    for c in out.columns:
        out[c] = [to_str_or_none(v) for v in out[c]]
    name_col = SPECS[source][2]
    if name_col:
        names = out[name_col]
        if source == "target_employers":   # hand-picked boards have no name: match on the id ("coinbase", "scale-ai")
            names = [v if isinstance(v, str) and v.strip() else (i if isinstance(i, str) else "").replace("-", " ").replace("_", " ")
                     for v, i in zip(out[name_col], out["EMPLOYER_ID"])]
        out["EMPLOYER_NAME_NORM"] = [name_norm(v) if isinstance(v, str) and v else None for v in names]
    out["_SOURCE_FILE"] = source_file
    if source in HAS_FY:
        out["_FY"] = fy
        if source == "dol_lca":
            out["_Q"] = q
    out["_LOADED_AT"] = pd.Timestamp(loaded_at or datetime.now(timezone.utc).replace(tzinfo=None))
    return out, missing


# ---------------------------------------------------------------- reading files
def read_frame(data, name):
    buf = io.BytesIO(data)
    low = name.lower()
    if low.endswith(".parquet"):
        return pd.read_parquet(buf)
    if low.endswith((".xlsx", ".xlsm")):
        return pd.read_excel(buf, dtype=str)
    return pd.read_csv(buf, dtype=str, keep_default_na=False, encoding_errors="replace", low_memory=False)


def list_keys(store, prefix):
    if store.local_root:
        root = Path(store.local_root)
        return sorted(str(p.relative_to(root)) for p in (root / prefix).rglob("*") if p.is_file())
    return sorted(b.name for b in store._gcs().client.list_blobs(store.bucket_name, prefix=prefix))


# ---------------------------------------------------------------- Snowflake
def load_frame(conn, df, source, source_file, fy=None, q=None):
    from snowflake.connector.pandas_tools import write_pandas
    table = SPECS[source][0]
    out, missing = prepare(df, source, source_file, fy, q)
    cur = conn.cursor()
    cur.execute(f"DELETE FROM {DB}.{SCHEMA}.{table} WHERE _SOURCE_FILE = %s", (source_file,))
    ok, _, nrows, _ = write_pandas(conn, out, table, database=DB, schema=SCHEMA,
                                   quote_identifiers=True, auto_create_table=False, use_logical_type=True)
    if not ok:
        raise RuntimeError(f"write_pandas failed for {source_file}")
    cur.execute(f"INSERT INTO {DB}.{SCHEMA}.LOAD_AUDIT VALUES (%s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP())",
                (source, source_file, fy, q, len(df), nrows, ",".join(missing) or None))
    note = f" (missing columns: {', '.join(missing)})" if missing else ""
    print(f"  {source:<17} {source_file}: {len(df):,} rows in file, {nrows:,} loaded{note}")
    return nrows


def truncate(conn, sources):
    cur = conn.cursor()
    for s in sources:
        cur.execute(f"TRUNCATE TABLE {DB}.{SCHEMA}.{SPECS[s][0]}")


def load_refs(conn, store=None):
    """ref/ CSVs: always replaced as a whole."""
    truncate(conn, ["target_employers", "crosswalk", "dol_stats"])
    files = [("target_employers", REPO / "ref" / "target_employers.csv"),
             ("dol_stats", REPO / "ref" / "dol_selected_statistics.csv")]
    crosswalk = REPO / "ref" / "employer_crosswalk.csv"
    if crosswalk.exists():
        files.append(("crosswalk", crosswalk))
    for source, path in files:
        load_frame(conn, pd.read_csv(path, dtype=str, keep_default_na=False), source, f"ref/{path.name}")
    if not crosswalk.exists() and store is not None:
        try:
            if store.exists("ref/employer_crosswalk.csv"):
                df = read_frame(store.get_bytes("ref/employer_crosswalk.csv"), "employer_crosswalk.csv")
                load_frame(conn, df, "crosswalk", "gcs:ref/employer_crosswalk.csv")
                return
        except Exception as e:  # no GCS access: the build falls back to normalized names
            print(f"  crosswalk: could not read from storage ({e.__class__.__name__}); using normalized names")
        print("  crosswalk: none delivered yet; employer ids fall back to target list + normalized names")


BRONZE_PLAN = [("dol_lca", "bronze/dol_lca/"), ("uscis_hub", "bronze/uscis_hub/"),
               ("oflc_wage", "bronze/oflc_wage/"), ("job_events", "silver/job_posting_event/")]


def load_bronze(conn, store, only=None):
    """Discover bronze/<source>/fy=.../ and silver/job_posting_event/ in the Store and load them."""
    for source, prefix in BRONZE_PLAN:
        if only and source not in only:
            continue
        keys = [k for k in list_keys(store, prefix) if k.endswith(".parquet")]
        if not keys:
            print(f"  {source:<17} nothing under {prefix}")
            continue
        if source == "job_events":
            # The streaming job only ever adds new part files, so load just the ones we haven't seen.
            done = {r[0] for r in conn.cursor().execute(
                f"SELECT DISTINCT SOURCE_FILE FROM {DB}.{SCHEMA}.LOAD_AUDIT WHERE SOURCE = 'job_events'")}
            new = [k for k in keys if k not in done]
            print(f"  {source:<17} {len(keys) - len(new)} files already loaded, {len(new)} new")
            keys = new
        for key in keys:
            fy, q = parse_fy_q(key)
            load_frame(conn, read_frame(store.get_bytes(key), key), source, key, fy, q)


def load_files(conn, files, source, fy=None, q=None):
    for f in files:
        p = Path(f)
        pfy, pq = parse_fy_q(p.name)
        load_frame(conn, read_frame(p.read_bytes(), p.name), source, p.name, fy or pfy, q or pq)


def load_sample(conn):
    truncate(conn, ["dol_lca", "uscis_hub", "oflc_wage", "job_events"])
    conn.cursor().execute(f"TRUNCATE TABLE {DB}.{SCHEMA}.LOAD_AUDIT")
    sample = HERE / "sample"
    for source, name in [("dol_lca", "sample_lca.csv"), ("uscis_hub", "sample_uscis.csv"),
                         ("oflc_wage", "sample_oflc_wage.csv"), ("job_events", "sample_job_events.csv")]:
        df = pd.read_csv(sample / name, dtype=str, keep_default_na=False)
        if source == "dol_lca":   # the sample spans two quarterly "files", like the real data
            for (fy, q), part in df.groupby(["_FY", "_Q"]):
                load_frame(conn, part.drop(columns=["_FY", "_Q"]), source,
                           f"sample/LCA_FY{fy}_Q{q}", int(fy), int(q))
        elif source == "uscis_hub":
            for fy, part in df.groupby("Fiscal Year"):
                load_frame(conn, part, source, f"sample/uscis_FY{fy}", int(fy))
        else:
            load_frame(conn, df, source, f"sample/{name}", 2026 if source == "oflc_wage" else None)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--bronze", action="store_true")
    g.add_argument("--files", nargs="+")
    g.add_argument("--sample", action="store_true")
    g.add_argument("--refs", action="store_true")
    ap.add_argument("--source", choices=sorted(SPECS))
    ap.add_argument("--fy", type=int)
    ap.add_argument("--q", type=int)
    ap.add_argument("--only", nargs="+", choices=[s for s, _ in BRONZE_PLAN])
    ap.add_argument("--truncate", action="store_true")
    a = ap.parse_args(argv)
    if a.files and not a.source:
        ap.error("--files needs --source")

    from warehouse import connect
    from ingestion.common import Store
    store = Store()
    with connect() as conn:
        print("Loading STAGING")
        if a.truncate:
            sources = a.only or ([a.source] if a.files else [s for s, _ in BRONZE_PLAN])
            truncate(conn, sources)
            conn.cursor().execute(f"DELETE FROM {DB}.{SCHEMA}.LOAD_AUDIT WHERE SOURCE IN ("
                                  + ",".join(["%s"] * len(sources)) + ")", sources)
            print(f"  truncated: {', '.join(sources)}")
        if a.bronze:
            load_bronze(conn, store, a.only)
        elif a.files:
            load_files(conn, a.files, a.source, a.fy, a.q)
        elif a.sample:
            load_sample(conn)
        load_refs(conn, None if a.sample else store)


if __name__ == "__main__":
    main()
