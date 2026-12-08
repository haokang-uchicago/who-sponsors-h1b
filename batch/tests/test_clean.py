"""Unit tests for batch/clean.py on a local Spark session in ANSI mode (as on Databricks serverless).

Needs pyspark and Java 17: JAVA_HOME=$(/usr/libexec/java_home -v 17) python -m pytest batch/tests/test_clean.py
"""
import datetime as dt

import pandas as pd
import pytest

pyspark = pytest.importorskip("pyspark")
from pyspark.sql import SparkSession  # noqa: E402

from batch import clean  # noqa: E402

LCA_COLS = ["CASE_NUMBER", "CASE_STATUS", "VISA_CLASS", "RECEIVED_DATE", "DECISION_DATE", "ORIGINAL_CERT_DATE",
            "JOB_TITLE", "SOC_CODE", "SOC_TITLE", "FULL_TIME_POSITION", "TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT",
            "EMPLOYER_NAME", "EMPLOYER_FEIN", "EMPLOYER_STATE", "NAICS_CODE", "WORKSITE_CITY", "WORKSITE_STATE",
            "WORKSITE_POSTAL_CODE", "WAGE_RATE_OF_PAY_FROM", "WAGE_RATE_OF_PAY_TO", "WAGE_UNIT_OF_PAY",
            "PREVAILING_WAGE", "PW_UNIT_OF_PAY", "PW_WAGE_LEVEL", "H-1B_DEPENDENT", "fy", "q", "_source_file"]
USCIS_COLS = ["Fiscal Year", "Employer", "Initial Approval", "Initial Denial", "Continuing Approval",
              "Continuing Denial", "NAICS", "Tax ID", "State", "City", "ZIP", "fy"]
OFLC_COLS = ["Area", "SocCode", "GeoLvl", "Level1", "Level2", "Level3", "Level4", "Average", "Label", "fy"]
XW_COLS = ["employer_id", "employer_name_canonical", "dol_name_normalized", "uscis_name_normalized",
           "uscis_tax_id_last4", "platform", "slug", "match_method"]
TARGET_COLS = ["employer_id", "platform", "slug", "employer_name"]


@pytest.fixture(scope="module")
def spark():
    s = (SparkSession.builder.master("local[1]").appName("test_clean")
         .config("spark.sql.ansi.enabled", "true").config("spark.sql.shuffle.partitions", "2")
         .config("spark.ui.enabled", "false").getOrCreate())
    yield s
    s.stop()


def lca_row(case, name="Stripe, LLC", **kw):
    base = dict(CASE_NUMBER=case, CASE_STATUS="Certified", VISA_CLASS="H-1B", RECEIVED_DATE="2026-01-05 00:00:00",
                DECISION_DATE="01/12/2026", ORIGINAL_CERT_DATE=None, JOB_TITLE="Software Engineer",
                SOC_CODE="15-1252.00", SOC_TITLE="Software Developers", FULL_TIME_POSITION="Y",
                TOTAL_WORKER_POSITIONS="1", NEW_EMPLOYMENT="1", EMPLOYER_NAME=name, EMPLOYER_FEIN="00-0000001",
                EMPLOYER_STATE="CA", NAICS_CODE="522320", WORKSITE_CITY="san  francisco ", WORKSITE_STATE="ca",
                WORKSITE_POSTAL_CODE="94107-1234", WAGE_RATE_OF_PAY_FROM="185000", WAGE_RATE_OF_PAY_TO=None,
                WAGE_UNIT_OF_PAY="Year", PREVAILING_WAGE="160000", PW_UNIT_OF_PAY="Year", PW_WAGE_LEVEL="II",
                **{"H-1B_DEPENDENT": "No"}, fy="2026", q="2", _source_file="bronze/dol_lca/fy=2026/q=2/part-0.parquet")
    base.update(kw)
    return tuple(base[c] for c in LCA_COLS)


def df(spark, cols, rows):
    return spark.createDataFrame(rows, ", ".join(f"`{c}` string" for c in cols))


@pytest.fixture(scope="module")
def tables(spark):
    lca = df(spark, LCA_COLS, [
        lca_row("I-1"),
        lca_row("I-1", JOB_TITLE="old title", fy="2026", q="1"),                       # older quarter: dropped
        lca_row("I-2", name="STRIPE, INC.", WAGE_RATE_OF_PAY_FROM="$90.50", WAGE_UNIT_OF_PAY="Hour",
                PW_WAGE_LEVEL=None, FULL_TIME_POSITION="N"),
        lca_row("I-3", name="Maplebear Inc.", WAGE_UNIT_OF_PAY="Fortnight", PW_WAGE_LEVEL="V",
                RECEIVED_DATE="not a date", TOTAL_WORKER_POSITIONS="abc"),
        lca_row("I-4", name="", SOC_CODE="garbage"),
        lca_row(" ", name="Nobody"),                                                    # blank case number: dropped
    ])
    uscis = df(spark, USCIS_COLS, [
        ("2023", "STRIPE INC", "120", "2", "310", "4", "52", "0001", "CA", "SAN FRANCISCO", "94080", "2023"),
        ("2023", "STRIPE INC", "1,000", "0", "0", "0", "52", "1", "CA", "OAKLAND", "94601", "2023"),
        ("2023", "MAPLEBEAR INC D/B/A INSTACART", "5", "0", "6", "0", "45", "3335", "", "", "", "2023"),
        ("", "SOLO USCIS CO", "1", "0", "0", "0", "54", "12345", "NY", "NYC", "10001", "2022"),
    ])
    oflc = df(spark, OFLC_COLS, [
        ("41884", "15-1252", "1", "55.12", "70.34", "85.55", "100.77", "78.00", "", "2026"),
        ("41884", "15-1252", "2", "1", "1", "1", "1", "1", "", "2026"),                 # fallback level: dropped
        ("41884", "15-2051", "1", "50", "", "n/a", "92.40", "72", "", "2026"),
    ])
    xw = df(spark, XW_COLS, [
        ("instacart", "Instacart (Maplebear Inc.)", "maplebear", "", "", "greenhouse", "instacart", "manual"),
        ("instacart", "Instacart (Maplebear Inc.)", "", "maplebear inc d b a instacart", "3335", "greenhouse", "instacart", "manual"),
    ])
    targets = df(spark, TARGET_COLS, [("stripe", "greenhouse", "stripe", "Stripe, LLC"),
                                      ("instacart", "greenhouse", "instacart", None),
                                      ("gitlab", "greenhouse", "gitlab", "")])
    out = clean.build_all(lca, uscis, oflc, xw, targets)
    # collect() instead of toPandas(): PySpark 3.5's toPandas imports distutils, which Python 3.12+ removed
    return {k: pd.DataFrame([r.asDict() for r in v.collect()], columns=v.columns) for k, v in out.items()}


def test_lca_one_row_per_case_latest_quarter(tables):
    lca = tables["lca_filing"].set_index("case_number")
    assert sorted(lca.index) == ["I-1", "I-2", "I-3", "I-4"]
    assert lca.loc["I-1", "job_title"] == "Software Engineer" and lca.loc["I-1", "fiscal_quarter"] == 2


def test_lca_cleaning_rules(tables):
    lca = tables["lca_filing"].set_index("case_number")
    r = lca.loc["I-1"]
    assert r.soc_code == "15-1252" and r.worksite_city == "San Francisco" and r.worksite_state == "CA"
    assert r.worksite_postal_code == "94107" and r.is_full_time and r.n_workers == 1 and r.new_employment == 1
    assert r.offered_wage_annual == 185000 and r.prevailing_wage_annual == 160000 and r.pw_wage_level == "II"
    assert r.received_date == dt.date(2026, 1, 5) and r.decision_date == dt.date(2026, 1, 12)
    assert not r.is_h1b_dependent
    r2 = lca.loc["I-2"]
    assert r2.offered_wage_annual == pytest.approx(90.5 * 2080) and pd.isna(r2.pw_wage_level) and not r2.is_full_time
    r3 = lca.loc["I-3"]        # bad values become null instead of failing the job (ANSI mode)
    assert pd.isna(r3.offered_wage_annual) and pd.isna(r3.pw_wage_level)
    assert pd.isna(r3.received_date) and pd.isna(r3.n_workers)
    assert pd.isna(lca.loc["I-4"].soc_code)


def test_employer_resolution_priority(tables):
    lca = tables["lca_filing"].set_index("case_number")
    assert lca.loc["I-1", "employer_id"] == "stripe"          # target list name 'Stripe, LLC' -> 'stripe'
    assert lca.loc["I-2", "employer_id"] == "stripe"          # 'STRIPE, INC.' normalizes to the same name
    assert lca.loc["I-3", "employer_id"] == "instacart"       # crosswalk
    assert lca.loc["I-4", "employer_id"] == clean.BLANK_NAME
    alias = tables["employer_alias"].set_index(["source_system", "name_normalized"])
    assert alias.loc[("dol", "maplebear"), "match_method"] == "manual"
    assert alias.loc[("dol", "stripe"), "match_method"] == "target_list"
    assert alias.loc[("uscis", "stripe"), ["employer_id", "match_method"]].tolist() == ["stripe", "exact_norm"]
    assert alias.loc[("uscis", "maplebear inc d b a instacart"), "employer_id"] == "instacart"
    assert alias.loc[("uscis", "solo uscis"), ["employer_id", "match_method"]].tolist() == ["solo uscis", "self"]
    assert alias.loc[("uscis", "stripe"), "tax_id_last4"] == "0001"                     # '1' padded, most frequent
    assert alias.loc[("uscis", "solo uscis"), "tax_id_last4"] == "2345"               # last 4 of a long id


def test_employers_cover_every_id(tables):
    emp = tables["employer"].set_index("employer_id")
    used = set(tables["employer_alias"].employer_id) | set(tables["job_board"].employer_id) | set(tables["lca_filing"].employer_id) \
        | set(tables["uscis_outcome"].employer_id)
    assert used <= set(emp.index)
    assert emp.loc["instacart", "name"] == "Instacart (Maplebear Inc.)" and emp.loc["instacart", "id_source"] == "crosswalk"
    assert emp.loc["stripe", "id_source"] == "target_list" and emp.loc["stripe", "hq_state"] == "CA"
    assert emp.loc["gitlab", "name"] == "gitlab"              # polled board with no filings still gets a row
    assert emp.loc["gitlab", "id_source"] == "target_list"
    assert set(tables["job_board"].platform) == {"greenhouse"}


def test_uscis_grain_and_sums(tables):
    u = tables["uscis_outcome"].set_index(["employer_id", "fiscal_year", "state"])
    assert u.loc[("stripe", 2023, "CA")].tolist() == [1120, 2, 310, 4, 2]
    assert u.loc[("instacart", 2023, clean.NO_STATE), "initial_approvals"] == 5
    assert u.loc[("solo uscis", 2022, "NY"), "n_source_rows"] == 1                 # FY from the path if blank


def test_oflc_annualized_and_deduped(tables):
    pw = tables["prevailing_wage"].set_index(["area_code", "soc_code"])
    assert len(pw) == 2
    assert pw.loc[("41884", "15-1252"), "level1_annual"] == pytest.approx(55.12 * 2080)
    r = pw.loc[("41884", "15-2051")]
    assert r.level1_annual == 104000 and pd.isna(r.level2_annual) and pd.isna(r.level3_annual)


def test_occupations_cover_facts(tables):
    occ = tables["occupation"].set_index("soc_code")
    facts = set(tables["lca_filing"].soc_code.dropna()) | set(tables["prevailing_wage"].soc_code)
    assert facts <= set(occ.index) and occ.loc["15-1252", "soc_title"] == "Software Developers"
