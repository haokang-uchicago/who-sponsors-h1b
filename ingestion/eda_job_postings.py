"""EDA numbers for the polled job postings (read-only). Prints one JSON document.

Reads silver/job_posting_state/ (currently open postings) and silver/job_posting_event/ (all events) from the
bucket, or from STORAGE_ROOT for a local copy, and ref/target_employers.csv for employer names.

    python3 -m ingestion.eda_job_postings > eda_stats.json
"""
import csv
import io
import json
import os

import pandas as pd

from ingestion import common
from ingestion.cloudsql.upsert_job_postings import _read_parquet_dir

TARGETS_KEY = "ref/target_employers.csv"


def _names():
    local = os.environ.get("STORAGE_ROOT")
    text = (open(os.path.join(local, TARGETS_KEY), encoding="utf-8").read() if local
            else common.Store().get_bytes(TARGETS_KEY).decode("utf-8"))
    return {r["slug"]: r.get("employer_name") or r["slug"] for r in csv.DictReader(io.StringIO(text))}


def _share(counts, k):
    return round(float(counts.head(k).sum()) / float(counts.sum()), 4)


def stats(state, events, names):
    out = {"open_postings": int(len(state)), "boards_with_open_postings": int(state["slug"].nunique())}
    by_board = state.groupby("slug").size().sort_values(ascending=False)
    out["top_boards"] = [{"slug": s, "employer": names.get(s, s), "open": int(n), "share": round(n / len(state), 4)}
                         for s, n in by_board.head(20).items()]
    out["share_of_open_in_top"] = {"top1": _share(by_board, 1), "top5": _share(by_board, 5),
                                   "top10": _share(by_board, 10), "top20": _share(by_board, 20)}
    out["median_open_per_board"] = float(by_board.median())
    out["boards_under_50_open"] = int((by_board < 50).sum())
    out["open_by_source"] = {k: int(v) for k, v in state.groupby("source").size().items()}
    no_sal = state["salary_min"].isna() & state["salary_max"].isna()
    out["missing_salary_range"] = {
        "total": int(no_sal.sum()), "share": round(float(no_sal.mean()), 4),
        "by_source": {k: {"missing": int((g["salary_min"].isna() & g["salary_max"].isna()).sum()), "of": int(len(g))}
                      for k, g in state.groupby("source")}}
    out["says_no_sponsorship"] = int(state["mentions_no_sponsorship"].fillna(False).astype(bool).sum())
    out["events_total"] = int(len(events))
    out["events_by_type"] = {k: int(v) for k, v in events.groupby("event_type").size().items()}
    ev = events.assign(day=pd.to_datetime(events["polled_at"], utc=True).dt.strftime("%Y-%m-%d"))
    out["events_by_day_and_type"] = {d: {k: int(v) for k, v in g.groupby("event_type").size().items()}
                                     for d, g in ev.groupby("day")}
    out["first_poll"] = str(pd.to_datetime(events["polled_at"], utc=True).min())
    out["last_poll"] = str(pd.to_datetime(events["polled_at"], utc=True).max())
    ch = events[events["event_type"] == "CHANGED"].groupby("slug").size().sort_values(ascending=False)
    out["changed_events_top_boards"] = {s: int(n) for s, n in ch.head(10).items()}
    out["changed_share_in_top3_boards"] = round(float(ch.head(3).sum()) / float(ch.sum()), 4) if len(ch) else None
    opened = events[events["event_type"] == "OPENED"].groupby(["source", "slug", "job_id"]).size()
    out["job_ids_opened_more_than_once"] = int((opened > 1).sum())
    return out


if __name__ == "__main__":
    state = _read_parquet_dir("silver/job_posting_state/")
    events = _read_parquet_dir("silver/job_posting_event/")
    print(json.dumps(stats(state, events, _names()), indent=1, default=str))
