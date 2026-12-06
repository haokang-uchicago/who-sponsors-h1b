"""Convert a raw file (xlsx/csv) to bronze parquet: same columns, every column a string.

  python -m ingestion.batch.to_bronze --source dol_lca --fy 2026 --q 3
  python -m ingestion.batch.to_bronze --all            # everything in the catalog that exists in raw/
Bronze key: bronze/<source>/fy=<fy>/[q=<q>/]part-0.parquet  (same partitions as raw).
"""
import argparse
import io
import os
import tempfile

import pandas as pd

from ingestion.batch.sources import catalog
from ingestion.common import Store


def bronze_key(item):
    q = f"q={item['q']}/" if item["q"] else ""
    return f"bronze/{item['source']}/fy={item['fy']}/{q}part-0.parquet"


def to_string_frame(raw_bytes, name):
    buf = io.BytesIO(raw_bytes)
    if name.lower().endswith((".xlsx", ".xlsm")):
        df = pd.read_excel(buf, dtype=str)
    else:
        df = pd.read_csv(buf, dtype=str, keep_default_na=False, encoding_errors="replace",
                         low_memory=False)
    df.columns = [str(c).strip() for c in df.columns]
    return df.astype("string")


def convert(item, store):
    key = item["raw_key"]
    if not store.exists(key):
        print(f"missing raw file, skipping: {key}")
        return False
    df = to_string_frame(store.get_bytes(key), key)
    with tempfile.TemporaryDirectory() as d:
        tmp = os.path.join(d, "part-0.parquet")
        df.to_parquet(tmp, index=False)
        store.put_file(bronze_key(item), tmp)
    print(f"{key} -> {bronze_key(item)}: {len(df):,} rows, {len(df.columns)} cols")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--source", choices=["dol_lca", "uscis_hub", "oflc_wage"])
    ap.add_argument("--fy", type=int)
    ap.add_argument("--q", type=int)
    a = ap.parse_args()
    items = [i for i in catalog()
             if (not a.source or i["source"] == a.source)
             and (not a.fy or i["fy"] == a.fy) and (not a.q or i["q"] == a.q)]
    if not (a.all or a.source):
        ap.error("use --all or --source")
    store = Store()
    for i in items:
        convert(i, store)


if __name__ == "__main__":
    main()
