"""Offline tests for the STAGING loader (no Snowflake needed): python -m pytest snowflake/tests"""
import re
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import load_staging as ls  # noqa: E402

SQL = HERE.parent / "sql"


def staging_columns(table):
    """Column names of a STAGING table as declared in 01_staging.sql."""
    text = (SQL / "01_staging.sql").read_text()
    body = re.search(rf"CREATE TABLE IF NOT EXISTS {table} \((.*?)\n\);", text, re.S).group(1)
    body = re.sub(r"--[^\n]*", "", body)
    return re.findall(r"([A-Z_][A-Z0-9_]*) (?:VARCHAR|NUMBER|TIMESTAMP_NTZ)", body)


def test_loader_columns_match_staging_ddl():
    for source, (table, _, _) in ls.SPECS.items():
        out, _ = ls.prepare(pd.DataFrame({"x": ["1"]}), source, "f.parquet", 2026, 3)
        assert list(out.columns) == staging_columns(table), table


def test_canon_handles_publisher_spellings():
    assert ls.canon("Employer (Petitioner) Name") == "EMPLOYER_PETITIONER_NAME"
    assert ls.canon("H-1B_DEPENDENT") == "H_1B_DEPENDENT"
    assert ls.canon("﻿Fiscal Year ") == "FISCAL_YEAR"


def test_column_drift_fy2025_q1_and_uscis_formats():
    lca = pd.DataFrame({"CASE_NUMBER": ["I-1"], "H-1B_DEPENDENT": ["No"], "EMPLOYER_NAME": ["Stripe, LLC"]})
    out, missing = ls.map_columns(lca, "dol_lca")
    assert out.loc[0, "H_1B_DEPENDENT"] == "No" and "H_1B_DEPENDENT" not in missing
    assert "WORKSITE_CITY" in missing

    old = pd.DataFrame({"Fiscal Year": ["2023"], "Employer": ["X"], "Initial Approval": ["5"],
                        "Continuing Denial": ["1"], "Tax ID": ["1234"]})
    out, _ = ls.map_columns(old, "uscis_hub")
    assert (out.loc[0, "INITIAL_APPROVALS"], out.loc[0, "CONTINUING_DENIALS"], out.loc[0, "TAX_ID"]) == ("5", "1", "1234")

    new = pd.DataFrame({"Fiscal Year": ["2024"], "Employer (Petitioner) Name": ["X"],
                        "New Employment Approval": ["7"], "Continuation Approval": ["9"], "Petitioner State": ["CA"]})
    out, _ = ls.map_columns(new, "uscis_hub")
    assert (out.loc[0, "EMPLOYER"], out.loc[0, "INITIAL_APPROVALS"], out.loc[0, "CONTINUING_APPROVALS"],
            out.loc[0, "STATE"]) == ("X", "7", "9", "CA")

    wage = pd.DataFrame({"Area": ["1"], "SocCode": ["15-1252"], "GeoLvl": ["1"], "Level1": ["50"]})
    out, _ = ls.map_columns(wage, "oflc_wage")
    assert (out.loc[0, "SOC_CODE"], out.loc[0, "GEO_LVL"]) == ("15-1252", "1")


def test_values_become_strings_or_none():
    assert ls.to_str_or_none(float("nan")) is None
    assert ls.to_str_or_none(None) is None
    assert ls.to_str_or_none(pd.NA) is None
    assert ls.to_str_or_none(True) == "True"
    assert ls.to_str_or_none(150000.0) == "150000.0"


def test_name_norm_matches_coverage_check_and_never_blank():
    from ingestion.coverage_check.check_coverage import normalize
    for raw in ["Stripe, LLC", "STRIPE, INC.", "Databricks, Inc.", "Amazon.com Services LLC"]:
        assert ls.name_norm(raw) == normalize(raw)
    assert ls.name_norm("Stripe, LLC") == ls.name_norm("STRIPE INC") == "stripe"
    assert ls.name_norm("L.L.C.") == "l.l.c."          # strips to '' -> falls back, so the employer key is never null
    assert ls.name_norm(None) is None


def test_parse_fy_q_from_paths():
    assert ls.parse_fy_q("bronze/dol_lca/fy=2026/q=3/part-0.parquet") == (2026, 3)
    assert ls.parse_fy_q("LCA_Disclosure_Data_FY2025_Q1.parquet") == (2025, 1)
    assert ls.parse_fy_q("bronze/uscis_hub/fy=2023/part-0.parquet") == (2023, None)
    assert ls.parse_fy_q("h1b_datahubexport-2022.csv") == (2022, None)
    assert ls.parse_fy_q("silver/job_posting_event/event_date=2026-12-07/part-0001.parquet") == (None, None)


def test_prepare_adds_metadata_and_norm():
    df = pd.read_csv(HERE.parent / "sample" / "sample_lca.csv", dtype=str, keep_default_na=False)
    out, missing = ls.prepare(df.drop(columns=["_FY", "_Q"]), "dol_lca", "sample/x", 2026, 2)
    assert len(out) == len(df) and set(out["_FY"]) == {2026} and set(out["_Q"]) == {2}
    assert out.loc[0, "EMPLOYER_NAME_NORM"] == "stripe"
    assert "WILLFUL_VIOLATOR" in missing


def test_samples_cover_the_tricky_cases():
    lca = pd.read_csv(HERE.parent / "sample" / "sample_lca.csv", dtype=str)
    assert lca["CASE_NUMBER"].duplicated().any()                    # cross-quarter duplicate
    assert {"Hour", "Month", "Year"} <= set(lca["WAGE_UNIT_OF_PAY"])  # annualization
    assert lca["PW_WAGE_LEVEL"].isna().any()                         # UNKNOWN wage level
    assert (lca["VISA_CLASS"] != "H-1B").any()                       # non-H-1B rows are kept but not served
    ev = pd.read_csv(HERE.parent / "sample" / "sample_job_events.csv", dtype=str)
    assert {"OPENED", "CHANGED", "CLOSED"} <= set(ev["event_type"])
    targets = pd.read_csv(HERE.parent.parent / "ref" / "target_employers.csv", dtype=str)
    assert set(ev["slug"]) <= set(targets["slug"])                   # sample boards are real target boards


def test_dol_reference_stats_add_up():
    s = pd.read_csv(HERE.parent.parent / "ref" / "dol_selected_statistics.csv")
    for (fy, metric), g in s.groupby(["fiscal_year", "metric"]):
        year = g.loc[g.fiscal_quarter == 0, "value"].item()
        assert g.loc[g.fiscal_quarter > 0, "value"].sum() == year, (fy, metric)
    w = s.pivot_table(index=["fiscal_year", "fiscal_quarter"], columns="metric", values="value")
    assert (w["certified"] + w["denied"] + w["withdrawn"] == w["determinations"]).all()


def test_target_employers_without_name_match_on_id():
    df = pd.DataFrame({"employer_id": ["coinbase", "scale-ai", "stripe"], "platform": ["greenhouse"] * 3,
                       "slug": ["coinbase", "scaleai", "stripe"], "employer_name": ["", None, "Stripe, LLC"]})
    out, _ = ls.prepare(df, "target_employers", "ref/target_employers.csv")
    assert list(out["EMPLOYER_NAME_NORM"]) == ["coinbase", "scale ai", "stripe"]


def test_spark_timestamps_and_column_order_from_streaming():
    # the streaming job writes polled_at/updated_at as timestamps and may order columns differently
    df = pd.DataFrame({"polled_at": pd.to_datetime(["2026-12-07T14:15:00Z"]), "event_id": ["e1"],
                       "salary_min": [float("nan")], "mentions_no_sponsorship": [False]})
    out, missing = ls.prepare(df, "job_events", "silver/job_posting_event/event_date=2026-12-07/part-0.parquet")
    assert out.loc[0, "POLLED_AT"] == "2026-12-07 14:15:00+00:00"   # Snowflake TRY_TO_TIMESTAMP_TZ parses this
    assert out.loc[0, "EVENT_ID"] == "e1" and out.loc[0, "SALARY_MIN"] is None
    assert out.loc[0, "MENTIONS_NO_SPONSORSHIP"] == "False"
    assert "TITLE" in missing
