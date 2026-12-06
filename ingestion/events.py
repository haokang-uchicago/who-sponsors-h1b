"""Pure-Python event logic for job postings (no Spark needed, so it is unit-testable).

diff_poll(prev_state, jobs, ...) compares one poll with the previous state of the same board and
returns (events, new_state). databricks/streaming_job_events.py runs this per (source, slug).
Event schema: docs/data_contracts.md section 2.
"""
import hashlib

TRACKED = ("title", "location_raw", "salary_min", "salary_max", "updated_at")
EVENT_COLUMNS = ["event_id", "source", "slug", "job_id", "event_type", "title", "location_raw",
                 "salary_min", "salary_max", "mentions_no_sponsorship", "updated_at", "polled_at"]


def event_id(source, job_id, event_type, polled_at):
    return hashlib.sha1("|".join([source, job_id, event_type, polled_at]).encode()).hexdigest()


def diff_poll(prev_state, jobs, source, slug, polled_at):
    """prev_state: {job_id: job dict} from the previous poll (empty on the first poll).
    jobs: list of job dicts from this poll (common.parse_poll). Returns (events, new_state)."""
    curr = {j["job_id"]: j for j in jobs}
    events = []

    def make(job, etype):
        return {"event_id": event_id(source, job["job_id"], etype, polled_at),
                "source": source, "slug": slug, "job_id": job["job_id"], "event_type": etype,
                "title": job.get("title"), "location_raw": job.get("location_raw"),
                "salary_min": job.get("salary_min"), "salary_max": job.get("salary_max"),
                "mentions_no_sponsorship": job.get("mentions_no_sponsorship"),
                "updated_at": job.get("updated_at"), "polled_at": polled_at}

    for jid, job in curr.items():
        old = prev_state.get(jid)
        if old is None:
            events.append(make(job, "OPENED"))
        elif any(old.get(k) != job.get(k) for k in TRACKED):
            events.append(make(job, "CHANGED"))
    for jid, old in prev_state.items():
        if jid not in curr:
            events.append(make(old, "CLOSED"))
    return events, curr


def process_polls(prev_state, polls):
    """polls: iterable of (polled_at, source, slug, jobs) for ONE board. Orders by polled_at."""
    events, state = [], dict(prev_state)
    for polled_at, source, slug, jobs in sorted(polls, key=lambda p: p[0]):
        ev, state = diff_poll(state, jobs, source, slug, polled_at)
        events.extend(ev)
    return events, state
