"""Poll Greenhouse / Lever boards listed in ref/target_employers.csv.

One poll = one JSON file at
  raw/jobs/source=<src>/dt=YYYY-MM-DD/hour=HH/<slug>_<epoch>.json
in the contract wrapper {"source","slug","polled_at","payload"}.

Usage:
  python -m ingestion.poller.poll_jobs --targets ref/target_employers.csv          # to GCS
  STORAGE_ROOT=./data python -m ingestion.poller.poll_jobs --targets ... --limit 3  # local test

Schedule it every 15 minutes (see ingestion/README.md).
"""
import argparse
import csv
import json
import sys
import time
from datetime import datetime, timezone

import requests

from ingestion.common import Store

URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
}


def fetch(session, platform, slug, timeout=20, retries=3):
    url = URLS[platform].format(slug=slug)
    for attempt in range(retries):
        try:
            r = session.get(url, timeout=timeout)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None  # board gone; not worth retrying
            if r.status_code not in (429, 500, 502, 503, 504):
                return None
        except (requests.RequestException, ValueError):
            pass
        time.sleep(2 ** attempt)
    return None


def raw_key(source, slug, polled_at):
    return (f"raw/jobs/source={source}/dt={polled_at:%Y-%m-%d}/hour={polled_at:%H}/"
            f"{slug}_{int(polled_at.timestamp())}.json")


def poll_once(targets, store, sleep=0.3, session=None):
    session = session or requests.Session()
    session.headers["User-Agent"] = "who-sponsors-class-project/0.1 (job poller)"
    ok = failed = 0
    for t in targets:
        polled_at = datetime.now(timezone.utc).replace(microsecond=0)
        payload = fetch(session, t["platform"], t["slug"])
        if payload is None:
            failed += 1
            print(f"FAIL {t['platform']}:{t['slug']}", file=sys.stderr)
        else:
            doc = {"source": t["platform"], "slug": t["slug"],
                   "polled_at": polled_at.strftime("%Y-%m-%dT%H:%M:%SZ"), "payload": payload}
            store.put_bytes(raw_key(t["platform"], t["slug"], polled_at),
                            json.dumps(doc).encode(), "application/json")
            ok += 1
        time.sleep(sleep)
    print(f"polled {ok} ok, {failed} failed")
    return ok, failed


def read_targets(path, limit=None):
    with open(path, newline="") as f:
        rows = [r for r in csv.DictReader(f) if r.get("platform") and r.get("slug")]
    return rows[:limit] if limit else rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", default="ref/target_employers.csv")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--sleep", type=float, default=0.3)
    a = ap.parse_args()
    ok, failed = poll_once(read_targets(a.targets, a.limit), Store(), a.sleep)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
