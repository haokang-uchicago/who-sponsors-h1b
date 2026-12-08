"""Load the batch silver tables (databricks/batch_clean.py output) into Cloud SQL (sql/cloudsql/01_schema.sql).

    python -m batch.load_cloudsql --apply-schema                  # create the database and tables (01_schema.sql), safe to re-run
    python -m batch.load_cloudsql --dry-run                       # read gs://<GCS_BUCKET>/silver/, check, print counts
    python -m batch.load_cloudsql                                 # load all 7 tables
    python -m batch.load_cloudsql --silver ./local/silver         # from a local copy instead of GCS
    python -m batch.load_cloudsql --tables employer job_board     # only some tables (still in load order)

Connection: CLOUDSQL_HOST / CLOUDSQL_PORT / CLOUDSQL_USER / CLOUDSQL_PASSWORD / CLOUDSQL_DB from .env, optional
CLOUDSQL_SSL_CA (server CA file) for a public-IP connection with SSL. Apply the schema once before the first load.

How each table is written (so a re-run gives the same result and never breaks job_posting):
- occupation, employer, job_board: upsert. job_posting (Xinyao's 15-minute sync) references employer and job_board,
  so these are never emptied. Rows missing from silver are deleted at the end, except the ones a posting still uses.
- employer_alias, lca_filing, uscis_outcome, prevailing_wage: replaced. Nothing references them, so each is emptied
  and refilled in one transaction; readers see the old rows until it commits, and a failure rolls back.
"""
import argparse
import os
import re
import tempfile
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds

from ingestion import common  # noqa: F401  (loads .env)

DIMENSIONS = ["occupation", "employer", "job_board"]
FACTS = ["employer_alias", "lca_filing", "uscis_outcome", "prevailing_wage"]
LOAD_ORDER = DIMENSIONS + FACTS          # parents before children (foreign keys)
KEYS = {"occupation": ["soc_code"], "employer": ["employer_id"], "job_board": ["platform", "slug"]}
# what may still point at a dimension row that silver no longer has: (table, its columns, dimension key)
REFERENCED_BY = {"employer": [("job_posting", ["employer_id"]), ("job_board", ["employer_id"])], "job_board": [("job_posting", ["source", "slug"])],
                 "occupation": []}
SCHEMA = Path(__file__).resolve().parent.parent / "sql" / "cloudsql" / "01_schema.sql"
CHUNK = 5000
TRACE = ["stripe", "databricks", "cognizant"]


class LoadError(Exception):
    pass


# ---------------------------------------------------------------- silver

def local_silver(silver):
    """Local folder with the silver tables. A gs:// path is downloaded to a temp folder first (~100 MB)."""
    if not silver.startswith("gs://"):
        return Path(silver)
    from google.cloud import storage
    bucket_name, _, prefix = silver[len("gs://"):].partition("/")
    prefix = prefix.rstrip("/") + "/"
    out = Path(tempfile.mkdtemp(prefix="silver_"))
    client = storage.Client(project=os.environ.get("GCP_PROJECT_ID") or "who-sponsors")
    n = 0
    for blob in client.bucket(bucket_name).list_blobs(prefix=prefix):
        rel = blob.name[len(prefix):]
        if rel.split("/")[0] in LOAD_ORDER and blob.name.endswith(".parquet"):
            dest = out / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            blob.download_to_filename(dest)
            n += 1
    if not n:
        raise LoadError(f"no parquet files under {silver}")
    print(f"downloaded {n} files from {silver}")
    return out


def open_table(root, name):
    """One silver table as a pyarrow dataset (lca_filing is partitioned by fiscal_year=YYYY)."""
    path = root / name
    if not path.is_dir():
        raise LoadError(f"missing silver table {path}")
    return ds.dataset(path, format="parquet", partitioning="hive", exclude_invalid_files=True,
                      ignore_prefixes=["_", "."])


def rows(dataset, columns):
    """Rows as tuples in `columns` order; nulls are None, dates are datetime.date (what pymysql expects)."""
    for batch in dataset.to_batches(columns=columns, batch_size=CHUNK):
        yield from zip(*(col.to_pylist() for col in batch.columns))


# ---------------------------------------------------------------- MySQL

def connect(database=True):
    """database=False connects to the server only (to create the database)."""
    import pymysql
    ca = os.environ.get("CLOUDSQL_SSL_CA")
    return pymysql.connect(host=os.environ["CLOUDSQL_HOST"], port=int(os.environ.get("CLOUDSQL_PORT", 3306)),
                           user=os.environ["CLOUDSQL_USER"], password=os.environ["CLOUDSQL_PASSWORD"],
                           database=os.environ.get("CLOUDSQL_DB", "who_sponsors") if database else None,
                           charset="utf8mb4",
                           autocommit=False, ssl={"ca": ca} if ca else None, read_timeout=600, write_timeout=600)


def schema_statements(text):
    """01_schema.sql as a list of statements: '--' comments removed, split on ';'."""
    text = re.sub(r"--[^\n]*", "", text)
    return [st.strip() for st in text.split(";") if st.strip()]


def apply_schema(path=SCHEMA):
    """Run 01_schema.sql (CREATE ... IF NOT EXISTS only, so re-running never drops data). No mysql client needed."""
    conn = connect(database=False)
    with conn.cursor() as cur:
        for st in schema_statements(Path(path).read_text()):
            cur.execute(st)
        cur.execute("SHOW TABLES")
        tables = sorted(r[0] for r in cur.fetchall())
    conn.commit()
    conn.close()
    return tables


def table_columns(cur, name):
    """{column: max char length or None} for a table, from information_schema."""
    cur.execute("SELECT column_name, character_maximum_length FROM information_schema.columns "
                "WHERE table_schema = DATABASE() AND table_name = %s", (name,))
    found = {c.lower(): n for c, n in cur.fetchall()}
    if not found:
        raise LoadError(f"table {name} does not exist: apply sql/cloudsql/01_schema.sql first")
    return found


def check(dataset, name, db_cols):
    """Fail before writing anything if silver has a column the table lacks, or a string too long for it."""
    cols = [f.name for f in dataset.schema]
    extra = [c for c in cols if c not in db_cols]
    if extra:
        raise LoadError(f"{name}: silver columns {extra} are not in the Cloud SQL table (update 01_schema.sql)")
    problems = []
    for c in cols:
        limit = db_cols[c]
        typ = dataset.schema.field(c).type
        if limit and (pa.types.is_string(typ) or pa.types.is_large_string(typ)):
            longest = pc.max(pc.utf8_length(dataset.to_table(columns=[c])[c])).as_py() or 0
            if longest > limit:
                problems.append(f"{c} has a value of {longest} characters, the column allows {limit}")
    if problems:
        raise LoadError(f"{name}: " + "; ".join(problems))
    return cols


def insert_sql(name, cols, upsert):
    sql = f"INSERT INTO {name} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})"
    if upsert:
        updates = [c for c in cols if c not in KEYS[name]]
        sql += " ON DUPLICATE KEY UPDATE " + ", ".join(f"{c} = VALUES({c})" for c in updates)
    return sql


def write_rows(cur, sql, it):
    n, chunk = 0, []
    for r in it:
        chunk.append(r)
        if len(chunk) == CHUNK:
            cur.executemany(sql, chunk)      # pymysql sends one multi-row INSERT per chunk
            n += len(chunk)
            chunk = []
    if chunk:
        cur.executemany(sql, chunk)
        n += len(chunk)
    return n


def load_dimension(conn, name, dataset, cols):
    with conn.cursor() as cur:
        n = write_rows(cur, insert_sql(name, cols, upsert=True), rows(dataset, cols))
    conn.commit()
    return n


def load_fact(conn, name, dataset, cols):
    with conn.cursor() as cur:
        cur.execute(f"DELETE FROM {name}")
        n = write_rows(cur, insert_sql(name, cols, upsert=False), rows(dataset, cols))
    conn.commit()
    return n


def prune_dimension(conn, name, dataset):
    """Delete rows that are not in silver, unless job_posting still points at them. Returns (deleted, kept)."""
    key = KEYS[name]
    with conn.cursor() as cur:
        cur.execute(f"CREATE TEMPORARY TABLE _keys AS SELECT {', '.join(key)} FROM {name} LIMIT 0")
        cur.execute(f"ALTER TABLE _keys ADD PRIMARY KEY ({', '.join(key)})")
        write_rows(cur, f"INSERT INTO _keys VALUES ({', '.join(['%s'] * len(key))})", rows(dataset, key))
        stale = f"FROM {name} t LEFT JOIN _keys k ON " + " AND ".join(f"t.{c} = k.{c}" for c in key) + \
                f" WHERE k.{key[0]} IS NULL"
        used = "".join(f" AND NOT EXISTS (SELECT 1 FROM {ref} r WHERE " +
                       " AND ".join(f"r.{rc} = t.{c}" for rc, c in zip(ref_cols, key)) + ")"
                       for ref, ref_cols in REFERENCED_BY[name])
        cur.execute(f"SELECT COUNT(*) {stale}")
        n_stale = cur.fetchone()[0]
        deleted = cur.execute(f"DELETE t {stale}{used}") if n_stale else 0
        cur.execute("DROP TEMPORARY TABLE _keys")
    conn.commit()
    return deleted, n_stale - deleted


def count(cur, name):
    cur.execute(f"SELECT COUNT(*) FROM {name}")
    return cur.fetchone()[0]


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--silver", default=f"gs://{os.environ.get('GCS_BUCKET', 'who-sponsors-raw')}/silver",
                    help="silver folder: gs://bucket/silver (default) or a local path")
    ap.add_argument("--tables", nargs="+", choices=LOAD_ORDER, help="load only these (default: all)")
    ap.add_argument("--dry-run", action="store_true", help="read and count silver, do not connect")
    ap.add_argument("--apply-schema", action="store_true", help="create the database and tables, then stop")
    args = ap.parse_args()
    if args.apply_schema:
        print("tables:", ", ".join(apply_schema()))
        return
    names = [t for t in LOAD_ORDER if t in (args.tables or LOAD_ORDER)]

    root = local_silver(args.silver)
    data = {n: open_table(root, n) for n in names}
    silver_counts = {n: d.count_rows() for n, d in data.items()}
    print("silver rows:", silver_counts)
    if args.dry_run:
        return

    conn = connect()
    with conn.cursor() as cur:
        cols = {n: check(data[n], n, table_columns(cur, n)) for n in names}
    t0 = time.time()
    for n in names:
        t = time.time()
        if n in DIMENSIONS:
            written = load_dimension(conn, n, data[n], cols[n])
        else:
            written = load_fact(conn, n, data[n], cols[n])
        print(f"{n}: {written:,} rows in {time.time() - t:.0f}s")
    # Pruning needs every fact table reloaded first, or an old fact row could still point at a stale dimension row.
    prunable = [n for n in reversed(DIMENSIONS) if n in names] if set(FACTS) <= set(names) else []
    for n in prunable:                                    # children first: job_board before employer
        deleted, kept = prune_dimension(conn, n, data[n])
        if deleted or kept:
            print(f"{n}: deleted {deleted} rows no longer in silver"
                  + (f", kept {kept} that job_posting still uses" if kept else ""))

    with conn.cursor() as cur:
        db_counts = {n: count(cur, n) for n in names}
        bad = {n: (db_counts[n], silver_counts[n]) for n in names
               if db_counts[n] < silver_counts[n] or (n in FACTS and db_counts[n] != silver_counts[n])}
        if "lca_filing" in names:
            cur.execute("SELECT employer_id, COUNT(*) FROM lca_filing WHERE employer_id IN %s "
                        "GROUP BY employer_id ORDER BY employer_id", (TRACE,))
            print("trace (lca_filing rows):", dict(cur.fetchall()))
    conn.close()
    print(f"Cloud SQL rows: {db_counts}  ({time.time() - t0:.0f}s)")
    if bad:
        raise SystemExit(f"MISMATCH (Cloud SQL rows, silver rows): {bad}")
    print("all row counts match silver")


if __name__ == "__main__":
    try:
        main()
    except LoadError as e:
        raise SystemExit(f"error: {e}")
