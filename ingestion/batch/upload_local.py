"""Upload files you downloaded by hand (browser) to the right raw/ path in GCS.

dol.gov and uscis.gov block scripted downloads (403), so download in a browser, then:
  python -m ingestion.batch.upload_local ~/Downloads/LCA_Disclosure_Data_FY2026_Q3.xlsx
  python -m ingestion.batch.upload_local ~/Downloads/h1b_datahubexport-2024.csv --key raw/uscis_hub/fy=2024/Employer_Information.csv

DOL LCA files are matched by name (LCA_Disclosure_Data_FY<yy>_Q<q>.xlsx). For anything else pass --key
(see `python -m ingestion.batch.download --list` for the target paths). The file is uploaded, never copied locally.
"""
import argparse
import os
import re
import sys

from ingestion.common import Store

LCA_RE = re.compile(r"LCA_Disclosure_Data_FY(\d{4})_Q(\d)\.xlsx$", re.I)


def key_for(path):
    m = LCA_RE.search(os.path.basename(path))
    if m:
        fy, q = m.groups()
        return f"raw/dol_lca/fy={fy}/q={q}/LCA_Disclosure_Data_FY{fy}_Q{q}.xlsx"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--key", help="explicit GCS key (only with a single file)")
    a = ap.parse_args()
    if a.key and len(a.files) != 1:
        sys.exit("--key works with exactly one file")
    store = Store()
    for f in a.files:
        key = a.key or key_for(f)
        if not key:
            print(f"skip {f}: name not recognised, pass --key", file=sys.stderr)
            continue
        store.put_file(key, f)
        print(f"uploaded {f} -> {key} ({os.path.getsize(f) / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
