"""Shared helpers: config, storage (GCS or local folder), job-board parsing."""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

try:  # optional: .env is only a convenience
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Same regex as coverage_check/check_coverage.py, so the flag means the same thing everywhere.
NO_SPONSOR_RE = re.compile(
    r"(not|unable to|cannot|can't|won't|will not|do not|does not)\s+(be able to\s+)?"
    r"(provide|offer|support)?\s*(visa\s+)?sponsor", re.I)


class Store:
    """Writes bytes to gs://<bucket>/<key>, or to a local folder when STORAGE_ROOT is set.

    Local mode lets everyone test without GCP credentials:
        STORAGE_ROOT=./data python -m ingestion.poller.poll_jobs ...
    """

    def __init__(self, bucket=None, local_root=None):
        self.local_root = local_root or os.getenv("STORAGE_ROOT")
        self.bucket_name = bucket or os.getenv("GCS_BUCKET")
        self._bucket = None

    def _gcs(self):
        if self._bucket is None:
            from google.cloud import storage
            self._bucket = storage.Client(project=os.getenv("GCP_PROJECT_ID") or None).bucket(self.bucket_name)
        return self._bucket

    def put_bytes(self, key, data, content_type=None):
        if self.local_root:
            p = Path(self.local_root) / key
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        else:
            self._gcs().blob(key).upload_from_string(data, content_type=content_type)
        return key

    def put_file(self, key, path):
        if self.local_root:
            p = Path(self.local_root) / key
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(Path(path).read_bytes())
        else:
            self._gcs().blob(key).upload_from_filename(str(path))
        return key

    def exists(self, key):
        if self.local_root:
            return (Path(self.local_root) / key).exists()
        return self._gcs().blob(key).exists()

    def get_bytes(self, key):
        if self.local_root:
            return (Path(self.local_root) / key).read_bytes()
        return self._gcs().blob(key).download_as_bytes()


def strip_html(html):
    import html as htmlmod
    return re.sub(r"<[^>]+>", " ", htmlmod.unescape(html or ""))


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def parse_poll(doc):
    """Turn one raw poll file (the contract wrapper) into a list of normalized job dicts.

    Output keys match docs/data_contracts.md section 2 (minus event fields):
    job_id, title, location_raw, salary_min, salary_max, mentions_no_sponsorship, updated_at.
    """
    source, payload = doc["source"], doc["payload"]
    jobs = []
    if source == "greenhouse":
        for j in (payload or {}).get("jobs", []):
            text = strip_html(j.get("content", ""))
            jobs.append({
                "job_id": str(j["id"]),
                "title": j.get("title"),
                "location_raw": (j.get("location") or {}).get("name"),
                "salary_min": None, "salary_max": None,
                "mentions_no_sponsorship": bool(NO_SPONSOR_RE.search(text)),
                "updated_at": j.get("updated_at"),
            })
    elif source == "lever":
        for p in payload if isinstance(payload, list) else []:
            text = (p.get("descriptionPlain") or "") + " " + (p.get("additionalPlain") or "")
            sal = p.get("salaryRange") or {}
            created = p.get("createdAt")
            jobs.append({
                "job_id": str(p["id"]),
                "title": p.get("text"),
                "location_raw": (p.get("categories") or {}).get("location"),
                "salary_min": _num(sal.get("min")), "salary_max": _num(sal.get("max")),
                "mentions_no_sponsorship": bool(NO_SPONSOR_RE.search(text)),
                # Lever gives epoch milliseconds
                "updated_at": (datetime.fromtimestamp(created / 1000, timezone.utc)
                               .strftime("%Y-%m-%dT%H:%M:%SZ") if created else None),
            })
    else:
        raise ValueError(f"unknown source {source!r}")
    return jobs


def load_poll_json(raw):
    return json.loads(raw) if isinstance(raw, (str, bytes)) else raw
