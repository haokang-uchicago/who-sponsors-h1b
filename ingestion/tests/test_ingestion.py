import json

import pandas as pd

from ingestion.common import Store, parse_poll
from ingestion.coverage_check.make_target_employers import build
from ingestion.events import diff_poll, process_polls
from ingestion.poller.poll_jobs import poll_once, raw_key
from ingestion.batch.to_bronze import to_string_frame


def job(i, title="Engineer", loc="NYC", **kw):
    return {"job_id": i, "title": title, "location_raw": loc, "salary_min": None, "salary_max": None,
            "mentions_no_sponsorship": False, "updated_at": "t0", **kw}


def test_opened_closed_changed():
    t1, t2 = "2026-12-07T14:00:00Z", "2026-12-07T14:15:00Z"
    ev, st = diff_poll({}, [job("1"), job("2")], "greenhouse", "x", t1)
    assert sorted(e["event_type"] for e in ev) == ["OPENED", "OPENED"]
    ev, st = diff_poll(st, [job("1", title="Senior Engineer"), job("3")], "greenhouse", "x", t2)
    kinds = {e["job_id"]: e["event_type"] for e in ev}
    assert kinds == {"1": "CHANGED", "3": "OPENED", "2": "CLOSED"}
    assert set(st) == {"1", "3"}


def test_no_change_no_event_and_ids_deterministic():
    _, st = diff_poll({}, [job("1")], "lever", "x", "t1")
    ev, _ = diff_poll(st, [job("1")], "lever", "x", "t2")
    assert ev == []
    a, _ = diff_poll({}, [job("1")], "lever", "x", "t1")
    b, _ = diff_poll({}, [job("1")], "lever", "x", "t1")
    assert a[0]["event_id"] == b[0]["event_id"]


def test_process_polls_orders_by_time():
    polls = [("t2", "lever", "x", []), ("t1", "lever", "x", [job("1")])]
    ev, st = process_polls({}, polls)
    assert [e["event_type"] for e in ev] == ["OPENED", "CLOSED"] and st == {}


def test_parse_greenhouse_and_lever():
    gh = {"source": "greenhouse", "slug": "s", "payload": {"jobs": [
        {"id": 7, "title": "SWE", "location": {"name": "SF"}, "updated_at": "u",
         "content": "&lt;p&gt;We do not provide visa sponsorship&lt;/p&gt;"}]}}
    j = parse_poll(gh)[0]
    assert j["job_id"] == "7" and j["location_raw"] == "SF" and j["mentions_no_sponsorship"] is True
    lv = {"source": "lever", "slug": "s", "payload": [
        {"id": "abc", "text": "PM", "categories": {"location": "NYC"}, "descriptionPlain": "Great job",
         "salaryRange": {"min": 100000, "max": 150000}, "createdAt": 1700000000000}]}
    j = parse_poll(lv)[0]
    assert j["salary_min"] == 100000.0 and j["updated_at"].startswith("2023-11-14")
    assert j["mentions_no_sponsorship"] is False


class FakeResp:
    status_code = 200
    def __init__(self, data): self._d = data
    def json(self): return self._d


class FakeSession:
    headers = {}
    def get(self, url, timeout=0): return FakeResp({"jobs": []})


def test_poller_writes_contract_file(tmp_path):
    store = Store(local_root=str(tmp_path))
    ok, failed = poll_once([{"platform": "greenhouse", "slug": "stripe"}], store, sleep=0,
                           session=FakeSession())
    assert (ok, failed) == (1, 0)
    f = next(tmp_path.rglob("stripe_*.json"))
    assert "raw/jobs/source=greenhouse/dt=" in f.as_posix()
    doc = json.loads(f.read_text())
    assert set(doc) == {"source", "slug", "polled_at", "payload"}


def test_target_employers_build():
    cov = pd.DataFrame({"rank": [1, 2, 3], "employer": ["A", "B", "C"], "lca_count": [9, 8, 7],
                        "platform": ["greenhouse", "", "lever"], "slug": ["a", "", "c"],
                        "open_jobs": [5, 0, 0]})
    out = build(cov)
    assert list(out.slug) == ["a"] and list(out.columns[:3]) == ["employer_id", "platform", "slug"]


def test_bronze_all_strings():
    df = to_string_frame(b"A,B\n001,2.0\n,x\n", "f.csv")
    assert all(str(t) == "string" for t in df.dtypes) and df.loc[0, "A"] == "001"


def test_target_employers_extra_skips_duplicates():
    cov = pd.DataFrame({"rank": [1], "employer": ["A"], "lca_count": [9], "platform": ["greenhouse"],
                        "slug": ["a"], "open_jobs": [5]})
    extra = pd.DataFrame({"employer_id": ["a", "b"], "platform": ["greenhouse", "lever"], "slug": ["a", "b"]})
    out = build(cov, extra=extra)
    assert list(out.slug) == ["a", "b"] and list(out.source) == ["coverage_check", "hand_picked"]


def test_target_employers_exclude_wrong_boards():
    cov = pd.DataFrame({"rank": [1, 2], "employer": ["A", "B"], "lca_count": [9, 8],
                        "platform": ["greenhouse", "lever"], "slug": ["a", "capital"], "open_jobs": [5, 5]})
    ex = pd.DataFrame({"platform": ["lever"], "slug": ["capital"], "reason": ["wrong company"]})
    assert list(build(cov, exclude=ex).slug) == ["a"]


def test_cloudsql_build_rows_nulls_and_employer():
    import pandas as pd
    from ingestion.cloudsql.upsert_job_postings import COLUMNS, build_rows
    state = pd.DataFrame([
        {"source": "greenhouse", "slug": "stripe", "job_id": "1", "title": "Engineer", "location_raw": None,
         "salary_min": float("nan"), "salary_max": 200000.0, "mentions_no_sponsorship": False,
         "updated_at": pd.Timestamp("2026-12-05 10:00:00", tz="UTC")},
        {"source": "lever", "slug": "unknown", "job_id": "2", "title": "Analyst", "location_raw": "NYC",
         "salary_min": 1.0, "salary_max": 2.0, "mentions_no_sponsorship": True, "updated_at": pd.NaT}])
    rows = build_rows(state, {"stripe": "stripe"})
    d = [dict(zip(COLUMNS, r)) for r in rows]
    assert d[0]["employer_id"] == "stripe" and d[1]["employer_id"] is None
    assert d[0]["salary_min"] is None and d[0]["location_raw"] is None
    assert d[0]["updated_at"].tzinfo is None and d[1]["updated_at"] is None
    assert d[0]["mentions_no_sponsorship"] is False and d[1]["mentions_no_sponsorship"] is True


def test_cloudsql_stale_keys():
    from ingestion.cloudsql.upsert_job_postings import stale_keys
    existing = [("greenhouse", "a", "1"), ("greenhouse", "a", "2"), ("lever", "b", "9")]
    live = [("greenhouse", "a", "1"), ("lever", "b", "9"), ("lever", "b", "10")]
    assert stale_keys(existing, live) == [("greenhouse", "a", "2")]
    assert stale_keys([], live) == []


def test_eda_stats_small_example():
    import pandas as pd
    from ingestion.eda_job_postings import stats
    state = pd.DataFrame([
        {"source": "greenhouse", "slug": "a", "job_id": "1", "salary_min": None, "salary_max": None, "mentions_no_sponsorship": False},
        {"source": "greenhouse", "slug": "a", "job_id": "2", "salary_min": None, "salary_max": None, "mentions_no_sponsorship": True},
        {"source": "lever", "slug": "b", "job_id": "3", "salary_min": 100.0, "salary_max": 200.0, "mentions_no_sponsorship": False}])
    events = pd.DataFrame([
        {"event_type": "OPENED", "source": "greenhouse", "slug": "a", "job_id": "1", "polled_at": "2026-12-06T10:00:00Z"},
        {"event_type": "CLOSED", "source": "greenhouse", "slug": "a", "job_id": "1", "polled_at": "2026-12-06T10:15:00Z"},
        {"event_type": "OPENED", "source": "greenhouse", "slug": "a", "job_id": "1", "polled_at": "2026-12-07T10:00:00Z"},
        {"event_type": "CHANGED", "source": "lever", "slug": "b", "job_id": "3", "polled_at": "2026-12-07T11:00:00Z"}])
    out = stats(state, events, {"a": "Alpha"})
    assert out["open_postings"] == 3 and out["boards_with_open_postings"] == 2
    assert out["top_boards"][0]["employer"] == "Alpha" and out["share_of_open_in_top"]["top1"] == round(2 / 3, 4)
    assert out["missing_salary_range"]["total"] == 2
    assert out["missing_salary_range"]["by_source"]["greenhouse"] == {"missing": 2, "of": 2}
    assert out["says_no_sponsorship"] == 1 and out["events_by_type"]["OPENED"] == 2
    assert out["events_by_day_and_type"]["2026-12-06"] == {"CLOSED": 1, "OPENED": 1}
    assert out["job_ids_opened_more_than_once"] == 1
