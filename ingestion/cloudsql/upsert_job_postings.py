"""Mirror the streaming job's current-state table into Cloud SQL `job_posting`.

Source: silver/job_posting_state/ (one row per open posting: source, slug, job_id, ...). The state is the full set of
currently open postings, so the target is made to equal it: rows are upserted, and rows no longer in the state are deleted.
employer_id comes from ref/target_employers.csv (slug -> employer_id).

    python -m ingestion.cloudsql.upsert_job_postings --dry-run          # reads state, prints what it would do
    python -m ingestion.cloudsql.upsert_job_postings --create-table     # first run, if Tingting's DDL is not there yet
    python -m ingestion.cloudsql.upsert_job_postings                    # normal run

Connection comes from CLOUDSQL_HOST / CLOUDSQL_USER / CLOUDSQL_PASSWORD / CLOUDSQL_DB (see .env.example).
The server must accept connections from where this runs (authorized network or Cloud SQL Auth Proxy).
"""
import argparse
import csv
import glob
import io
import os

import pandas as pd

from ingestion import common  # noqa: F401  (loads .env)

STATE_PREFIX = "silver/job_posting_state/"
TARGETS_KEY = "ref/target_employers.csv"
COLUMNS = ["employer_id", "source", "slug", "job_id", "title", "location_raw",
           "salary_min", "salary_max", "mentions_no_sponsorship", "updated_at"]

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS job_posting (
  source VARCHAR(16) NOT NULL,
  slug VARCHAR(128) NOT NULL,
  job_id VARCHAR(64) NOT NULL,
  employer_id VARCHAR(128),
  title VARCHAR(512),
  location_raw VARCHAR(512),
  salary_min DOUBLE,
  salary_max DOUBLE,
  mentions_no_sponsorship BOOLEAN,
  updated_at DATETIME NULL,
  refreshed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (source, slug, job_id),
  INDEX idx_employer (employer_id)
)"""

UPSERT_SQL = """
INSERT INTO job_posting ({cols}) VALUES ({ph})
ON DUPLICATE KEY UPDATE employer_id=VALUES(employer_id), title=VALUES(title), location_raw=VALUES(location_raw),
  salary_min=VALUES(salary_min), salary_max=VALUES(salary_max),
  mentions_no_sponsorship=VALUES(mentions_no_sponsorship), updated_at=VALUES(updated_at)""".format(
    cols=", ".join(COLUMNS), ph=", ".join(["%s"] * len(COLUMNS)))

# Delete postings that are no longer open. Keys of the current state go to a temp table first.
TMP_SQL = "CREATE TEMPORARY TABLE IF NOT EXISTS _live_keys (source VARCHAR(16), slug VARCHAR(128), job_id VARCHAR(64), PRIMARY KEY (source, slug, job_id))"
DELETE_SQL = ("DELETE jp FROM job_posting jp LEFT JOIN _live_keys k "
              "ON jp.source=k.source AND jp.slug=k.slug AND jp.job_id=k.job_id WHERE k.job_id IS NULL")


def _read_parquet_dir(prefix):
    """All part files under prefix (local STORAGE_ROOT, or the GCS bucket) as one DataFrame."""
    local = os.environ.get("STORAGE_ROOT")
    frames = []
    if local:
        for f in sorted(glob.glob(os.path.join(local, prefix, "**", "*.parquet"), recursive=True)):
            frames.append(pd.read_parquet(f))
    else:
        from google.cloud import storage
        bucket = storage.Client().bucket(os.environ.get("GCS_BUCKET", "who-sponsors-raw"))
        for blob in bucket.list_blobs(prefix=prefix):
            if blob.name.endswith(".parquet"):
                frames.append(pd.read_parquet(io.BytesIO(blob.download_as_bytes())))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _read_targets():
    local = os.environ.get("STORAGE_ROOT")
    if local:
        text = open(os.path.join(local, TARGETS_KEY), encoding="utf-8").read()
    else:
        text = common.Store().get_bytes(TARGETS_KEY).decode("utf-8")
    return {r["slug"]: r["employer_id"] for r in csv.DictReader(io.StringIO(text))}


def build_rows(state, slug_to_employer):
    """DataFrame of state -> list of tuples in COLUMNS order. NaN/NaT become None (MySQL NULL)."""
    rows = []
    for r in state.to_dict("records"):
        r["employer_id"] = slug_to_employer.get(r["slug"])
        row = []
        for c in COLUMNS:
            v = r.get(c)
            if v is None or (not isinstance(v, (str, bool)) and pd.isna(v)):
                v = None
            elif c == "updated_at":
                v = pd.to_datetime(v).to_pydatetime().replace(tzinfo=None)
            elif c == "mentions_no_sponsorship":
                v = bool(v)
            row.append(v)
        rows.append(tuple(row))
    return rows


def connect():
    import pymysql
    return pymysql.connect(host=os.environ["CLOUDSQL_HOST"], user=os.environ["CLOUDSQL_USER"],
                           password=os.environ["CLOUDSQL_PASSWORD"], database=os.environ.get("CLOUDSQL_DB", "who_sponsors"),
                           autocommit=False, charset="utf8mb4")


def sync(conn, rows, create_table=False, chunk=1000):
    """Upsert rows and delete postings that are not in rows. One transaction: either both happen or neither."""
    with conn.cursor() as cur:
        if create_table:
            cur.execute(CREATE_SQL)
        for i in range(0, len(rows), chunk):
            cur.executemany(UPSERT_SQL, rows[i:i + chunk])
        cur.execute(TMP_SQL)
        cur.execute("DELETE FROM _live_keys")
        keys = [(r[1], r[2], r[3]) for r in rows]
        for i in range(0, len(keys), chunk):
            cur.executemany("INSERT INTO _live_keys VALUES (%s, %s, %s)", keys[i:i + chunk])
        deleted = cur.execute(DELETE_SQL)
        cur.execute("SELECT COUNT(*) FROM job_posting")
        total = cur.fetchone()[0]
    conn.commit()
    return deleted, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--create-table", action="store_true", help="create job_posting if it does not exist")
    args = ap.parse_args()
    state = _read_parquet_dir(STATE_PREFIX)
    if state.empty:
        raise SystemExit("state is empty; refusing to delete everything from job_posting")
    rows = build_rows(state, _read_targets())
    print(f"state: {len(rows)} open postings across {state['slug'].nunique()} boards")
    if args.dry_run:
        print("dry run: first row:", rows[0])
        return
    deleted, total = sync(connect(), rows, create_table=args.create_table)
    print(f"upserted {len(rows)}, deleted {deleted} closed, job_posting now has {total} rows")
    if total != len(rows):
        raise SystemExit(f"MISMATCH: job_posting has {total} rows but state has {len(rows)}")


if __name__ == "__main__":
    main()
