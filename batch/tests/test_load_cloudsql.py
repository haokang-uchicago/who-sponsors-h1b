"""Tests for batch/load_cloudsql.py. The MySQL round trip runs only when LOAD_TEST_MYSQL is set, e.g. against
a local MySQL 8.0 with sql/cloudsql/01_schema.sql applied:

    LOAD_TEST_MYSQL=1 CLOUDSQL_HOST=127.0.0.1 CLOUDSQL_PORT=3307 CLOUDSQL_USER=root CLOUDSQL_PASSWORD=... \
        python -m pytest batch/tests/test_load_cloudsql.py
"""
import datetime as dt
import os

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq
import pytest

from batch import load_cloudsql as L


def write(root, name, table, part=None):
    path = root / name / (f"{part}" if part else "")
    path.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path / "part-0.parquet")


def test_insert_sql_upserts_dimensions_only():
    up = L.insert_sql("job_board", ["platform", "slug", "employer_id"], upsert=True)
    assert up.endswith("ON DUPLICATE KEY UPDATE employer_id = VALUES(employer_id)")
    assert "DUPLICATE" not in L.insert_sql("lca_filing", ["case_number"], upsert=False)


def test_rows_reads_hive_partitions_and_nulls(tmp_path):
    write(tmp_path, "lca_filing", pa.table({"case_number": ["I-1", "I-2"], "decision_date": [dt.date(2026, 1, 2), None]}),
          "fiscal_year=2026")
    d = L.open_table(tmp_path, "lca_filing")
    assert sorted(L.rows(d, ["case_number", "fiscal_year", "decision_date"])) == \
        [("I-1", 2026, dt.date(2026, 1, 2)), ("I-2", 2026, None)]


def test_check_rejects_unknown_column_and_long_strings(tmp_path):
    write(tmp_path, "job_board", pa.table({"platform": ["greenhouse"], "slug": ["x" * 200], "employer_id": ["a"]}))
    d = L.open_table(tmp_path, "job_board")
    with pytest.raises(L.LoadError, match="slug has a value of 200 characters"):
        L.check(d, "job_board", {"platform": 16, "slug": 128, "employer_id": 255})
    with pytest.raises(L.LoadError, match=r"\['employer_id'\] are not in"):
        L.check(d, "job_board", {"platform": 16, "slug": 255})


def test_missing_table_folder(tmp_path):
    with pytest.raises(L.LoadError, match="missing silver table"):
        L.open_table(tmp_path, "employer")


# ---------------------------------------------------------------- MySQL round trip

def silver(root, employers, alias_ids):
    write(root, "occupation", pa.table({"soc_code": ["15-1252"], "soc_title": ["Software Developers"]}))
    write(root, "employer", pa.table({"employer_id": employers, "name": employers,
                                      "naics_code": [None] * len(employers), "hq_state": ["CA"] * len(employers),
                                      "id_source": ["target_list"] * len(employers)}))
    write(root, "job_board", pa.table({"platform": ["greenhouse"], "slug": ["stripe"], "employer_id": ["stripe"]}))
    write(root, "employer_alias", pa.table({"source_system": ["dol"] * len(alias_ids), "name_normalized": alias_ids,
                                            "employer_id": alias_ids, "example_raw_name": alias_ids,
                                            "tax_id_last4": [None] * len(alias_ids),
                                            "match_method": ["self"] * len(alias_ids)}))
    lca = pa.table({"case_number": ["I-1"], "employer_id": [alias_ids[0]], "fiscal_quarter": pa.array([1], pa.int8()),
                    "case_status": ["Certified"], "visa_class": ["H-1B"], "soc_code": ["15-1252"],
                    "is_full_time": [True], "received_date": [dt.date(2026, 1, 5)], "offered_wage_annual": [185000.0],
                    "source_file": ["bronze/dol_lca/fy=2026/q=1/part-0.parquet"]})
    write(root, "lca_filing", lca, "fiscal_year=2026")
    write(root, "uscis_outcome", pa.table({"employer_id": [alias_ids[0]], "fiscal_year": [2023], "state": ["CA"],
                                           "initial_approvals": [5], "initial_denials": [0], "continuing_approvals": [1],
                                           "continuing_denials": [0], "n_source_rows": [2]}))
    write(root, "prevailing_wage", pa.table({"area_code": ["41884"], "soc_code": ["15-1252"], "wage_year": [2026],
                                             "level1_annual": [114649.6], "level2_annual": [None],
                                             "level3_annual": [None], "level4_annual": [209601.6],
                                             "average_annual": [162240.0]}))


@pytest.mark.skipif(not os.environ.get("LOAD_TEST_MYSQL"), reason="set LOAD_TEST_MYSQL=1 and CLOUDSQL_* to run")
def test_mysql_round_trip_and_rerun(tmp_path, monkeypatch, capsys):
    conn = L.connect()
    with conn.cursor() as cur:
        for t in ["job_posting"] + list(reversed(L.LOAD_ORDER)):
            cur.execute(f"DELETE FROM {t}")
    conn.commit()

    first, second = tmp_path / "a", tmp_path / "b"
    silver(first, ["stripe", "old_co"], ["stripe", "old_co"])
    monkeypatch.setattr("sys.argv", ["load", "--silver", str(first)])
    L.main()
    with conn.cursor() as cur:   # a live posting keeps its board and employer alive
        cur.execute("INSERT INTO job_posting (source, slug, job_id, employer_id) VALUES ('greenhouse','stripe','1','stripe')")
    conn.commit()

    # second load: old_co is gone from silver, stripe stays; facts are replaced, not appended
    silver(second, ["stripe"], ["stripe"])
    monkeypatch.setattr("sys.argv", ["load", "--silver", str(second)])
    L.main()
    out = capsys.readouterr().out
    assert "employer: deleted 1 rows no longer in silver" in out and "all row counts match silver" in out
    with conn.cursor() as cur:
        cur.execute("SELECT employer_id FROM employer")
        assert [r[0] for r in cur.fetchall()] == ["stripe"]
        cur.execute("SELECT COUNT(*), MAX(fiscal_year), MAX(received_date) FROM lca_filing")
        assert cur.fetchone() == (1, 2026, dt.date(2026, 1, 5))
        cur.execute("SELECT COUNT(*) FROM job_posting")
        assert cur.fetchone()[0] == 1
        cur.execute("DELETE FROM job_posting")
    conn.commit()
    conn.close()


def test_schema_statements_split_the_ddl():
    sts = L.schema_statements(L.SCHEMA.read_text())
    assert sts[0].startswith("CREATE DATABASE IF NOT EXISTS who_sponsors") and sts[1] == "USE who_sponsors"
    creates = [st for st in sts if st.startswith("CREATE TABLE IF NOT EXISTS")]
    assert len(creates) == 8 and len(sts) == 10
    assert not any("--" in st for st in sts)
