# Databricks notebook source
# MAGIC %md
# MAGIC # Trace 3 employers through Stage 1 (issue #20)
# MAGIC Counts the same employers at raw -> bronze (LCA) and in the job-event tables, so the other stages
# MAGIC (Cloud SQL, Snowflake, app) can compare their own counts against these. Run all cells; copy the printed
# MAGIC tables into `docs/trace_3_employers.md`.

# COMMAND ----------
import io
import pandas as pd
from pyspark.sql import functions as F

BASE = "gs://who-sponsors-raw"
QUARTERS = [(2025, q) for q in (1, 2, 3, 4)] + [(2026, q) for q in (1, 2, 3, 4)]
# label -> regex on UPPER(EMPLOYER_NAME). Variants of one company are counted together on purpose:
# the spread of spellings is exactly what the employer crosswalk has to resolve.
EMPLOYERS = {
    "Stripe": r"^STRIPE\b",
    "Databricks": r"^DATABRICKS\b",
    "Cognizant": r"^COGNIZANT TECHNOLOGY SOLUTIONS\b",
}
# polled board slug for the job-event check (consulting firms usually have no public board)
BOARDS = {"Stripe": "stripe", "Databricks": "databricks", "Cognizant": None}
CHECK_RAW = False   # True also reads the 8 raw xlsx files with pandas (slow: several minutes)

# COMMAND ----------
# MAGIC %md ## 1. LCA bronze: rows per employer per quarter

# COMMAND ----------
bronze = (spark.read.option("recursiveFileLookup", "true").option("mergeSchema", "true")
          .parquet(f"{BASE}/bronze/dol_lca/")
          .withColumn("_file", F.col("_metadata.file_path")))
bronze = (bronze.withColumn("fy", F.regexp_extract("_file", r"fy=(\d+)", 1))
                .withColumn("q", F.regexp_extract("_file", r"q=(\d+)", 1))
                .withColumn("emp_up", F.upper(F.col("EMPLOYER_NAME"))))
print("total bronze LCA rows:", bronze.count())

rows = []
for label, pat in EMPLOYERS.items():
    sub = bronze.filter(F.col("emp_up").rlike(pat))
    per_q = {(r.fy, r.q): r["n"] for r in sub.groupBy("fy", "q").agg(F.count("*").alias("n")).collect()}
    rows.append({"employer": label, "bronze_total": sum(per_q.values()),
                 **{f"FY{fy}Q{q}": per_q.get((str(fy), str(q)), 0) for fy, q in QUARTERS}})
display(pd.DataFrame(rows))

# COMMAND ----------
# MAGIC %md ## 2. Name spellings seen (what the crosswalk must merge)

# COMMAND ----------
for label, pat in EMPLOYERS.items():
    print(f"--- {label}")
    (bronze.filter(F.col("emp_up").rlike(pat)).groupBy("EMPLOYER_NAME").count()
           .orderBy(F.desc("count")).show(20, truncate=False))

# COMMAND ----------
# MAGIC %md ## 3. Optional: raw xlsx vs bronze (should be identical)

# COMMAND ----------
if CHECK_RAW:
    out = []
    for fy, q in QUARTERS:
        path = f"{BASE}/raw/dol_lca/fy={fy}/q={q}/LCA_Disclosure_Data_FY{fy}_Q{q}.xlsx"
        content = spark.read.format("binaryFile").load(path).collect()[0]["content"]
        raw = pd.read_excel(io.BytesIO(content), dtype=str, usecols=["EMPLOYER_NAME"])
        up = raw["EMPLOYER_NAME"].str.upper()
        out.append({"fy": fy, "q": q, **{lab: int(up.str.contains(pat, regex=True, na=False).sum())
                                         for lab, pat in EMPLOYERS.items()}})
    display(pd.DataFrame(out))
else:
    print("skipped (set CHECK_RAW = True to compare against the raw xlsx files)")

# COMMAND ----------
# MAGIC %md ## 4. Job events and current state for the polled boards

# COMMAND ----------
ev = spark.read.parquet(f"{BASE}/silver/job_posting_event/")
st = spark.read.parquet(f"{BASE}/silver/job_posting_state/")
out = []
for label, slug in BOARDS.items():
    if slug is None:
        out.append({"employer": label, "board": "none (no public Greenhouse/Lever board)"})
        continue
    e = ev.filter(F.col("slug") == slug)
    c = {r.event_type: r["n"] for r in e.groupBy("event_type").agg(F.count("*").alias("n")).collect()}
    out.append({"employer": label, "board": slug, "OPENED": c.get("OPENED", 0), "CLOSED": c.get("CLOSED", 0),
                "CHANGED": c.get("CHANGED", 0), "open_now_in_state": st.filter(F.col("slug") == slug).count()})
display(pd.DataFrame(out))
