"""Download raw source files and upload them untouched to GCS raw/.

  python -m ingestion.batch.download --list
  python -m ingestion.batch.download --source dol_lca --fy 2026        # all quarters of FY2026
  python -m ingestion.batch.download --source uscis_hub
  python -m ingestion.batch.download --source dol_lca --fy 2026 --q 3 --url <real link>
Skips files already present in the bucket. Downloads stream to a temp file that is deleted after upload, so only ONE file is on disk at a time.
Safety: a file over MAX_FILE_GB, or one that would leave under KEEP_FREE_GB free, is refused.
"""
import argparse
import os
import shutil
import sys
import tempfile

import requests

from ingestion.batch.sources import catalog
from ingestion.common import Store

HEADERS = {"User-Agent": "Mozilla/5.0 (who-sponsors class project)"}  # dol.gov rejects bare clients


MAX_FILE_GB = 5      # refuse any single file bigger than this
KEEP_FREE_GB = 20    # never let a download leave less than this free on disk


def download_to(url, path):
    with requests.get(url, headers=HEADERS, stream=True, timeout=60) as r:
        r.raise_for_status()
        size = int(r.headers.get("Content-Length", 0))
        free = shutil.disk_usage(os.path.dirname(path)).free
        if size > MAX_FILE_GB * 1e9:
            raise requests.RequestException(f"file is {size / 1e9:.1f} GB, over the {MAX_FILE_GB} GB limit")
        if size and free - size < KEEP_FREE_GB * 1e9:
            raise requests.RequestException(
                f"not enough disk: file {size / 1e9:.1f} GB, free {free / 1e9:.1f} GB, keeping {KEEP_FREE_GB} GB free")
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--source", choices=["dol_lca", "uscis_hub", "oflc_wage"])
    ap.add_argument("--fy", type=int)
    ap.add_argument("--q", type=int)
    ap.add_argument("--url", help="override the catalog URL (needs --source and a single match)")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    items = [i for i in catalog()
             if (not a.source or i["source"] == a.source)
             and (not a.fy or i["fy"] == a.fy) and (not a.q or i["q"] == a.q)]
    if a.list:
        for i in items:
            print(i["raw_key"], i["url"])
        return
    if a.url:
        if len(items) != 1:
            sys.exit("--url needs exactly one matching file; narrow with --source/--fy/--q")
        items[0]["url"] = a.url
    if not a.source:
        sys.exit("pick --source (or use --list)")

    store, failed = Store(), []
    for i in items:
        if not a.force and store.exists(i["raw_key"]):
            print(f"skip (exists) {i['raw_key']}")
            continue
        with tempfile.TemporaryDirectory() as d:
            tmp = os.path.join(d, "f")
            try:
                print(f"downloading {i['url']}")
                download_to(i["url"], tmp)
            except requests.RequestException as e:
                print(f"FAILED {i['url']}: {e}", file=sys.stderr)
                failed.append(i["raw_key"])
                continue
            store.put_file(i["raw_key"], tmp)
            print(f"uploaded {i['raw_key']} ({os.path.getsize(tmp) / 1e6:.0f} MB)")
    if failed:
        sys.exit(f"{len(failed)} download(s) failed; fix the URL in sources.py or pass --url")


if __name__ == "__main__":
    main()
