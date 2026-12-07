# Databricks notebook source
# MAGIC %md
# MAGIC # Batch cleaning: bronze -> silver (Stage 2)
# MAGIC Reads `bronze/dol_lca`, `bronze/uscis_hub`, `bronze/oflc_wage` and the `ref/` crosswalk + target list, and writes one
# MAGIC parquet folder per Cloud SQL table to `silver/<table>/` (columns as in `sql/cloudsql/01_schema.sql`):
# MAGIC `occupation`, `employer`, `employer_alias`, `job_board`, `lca_filing`, `uscis_outcome`, `prevailing_wage`.
# MAGIC
# MAGIC The rules live in `batch/clean.py` (unit-tested locally) and mirror the Snowflake build, so the two stores reconcile.
# MAGIC Run from the repo's Git folder so `batch` and `ingestion` import. Serverless is fine. Re-running overwrites silver.

# COMMAND ----------
from pathlib import Path

import pandas as pd
from pyspark.sql import functions as F

from batch import clean

dbutils.widgets.text("bucket", "who-sponsors-raw")
dbutils.widgets.text("base", "")             # blank = gs://<bucket>; or a copy, e.g. /Volumes/workspace/default/who_sponsors
dbutils.widgets.text("ref_dir", "")          # blank = the repo's ref/ folder next to this notebook
BUCKET = dbutils.widgets.get("bucket")
BASE = dbutils.widgets.get("base").rstrip("/") or f"gs://{BUCKET}"
SILVER = f"{BASE}/silver"
REF = Path(dbutils.widgets.get("ref_dir") or Path.cwd().parent / "ref")
print("bronze:", f"{BASE}/bronze", "| silver:", SILVER, "| ref:", REF)

# COMMAND ----------
def read_bronze(source):
    """All quarters / years of one source. mergeSchema: FY2025 Q1 LCA has 97 columns, the others 98.
    fy / q come from the partition folders (fy=2026/q=3)."""
    return (spark.read.option("mergeSchema", "true").parquet(f"{BASE}/bronze/{source}/")
                 .withColumn("_source_file", F.col("_metadata.file_path")))


def read_ref(name):
    """A ref/ CSV from the repo as an all-string Spark DataFrame ('' for empty cells)."""
    pdf = pd.read_csv(REF / name, dtype=str, keep_default_na=False)
    schema = ", ".join(f"`{c}` string" for c in pdf.columns)
    return spark.createDataFrame(pdf.values.tolist(), schema)


lca_raw, uscis_raw, oflc_raw = read_bronze("dol_lca"), read_bronze("uscis_hub"), read_bronze("oflc_wage")
crosswalk, targets = read_ref("employer_crosswalk.csv"), read_ref("target_employers.csv")
print(f"crosswalk rows: {crosswalk.count()}, target boards: {targets.count()}")

# COMMAND ----------
tables = clean.build_all(lca_raw, uscis_raw, oflc_raw, crosswalk, targets)
for name, df in tables.items():
    writer = df.write.mode("overwrite")
    if name == "lca_filing":
        writer = writer.partitionBy("fiscal_year")
    writer.parquet(f"{SILVER}/{name}/")
    print(f"wrote silver/{name}/")

# COMMAND ----------
# MAGIC %md
# MAGIC ## Checks (read back from silver)
# MAGIC Fails the run if a check fails, so a scheduled job shows red instead of loading bad data into Cloud SQL.

# COMMAND ----------
silver = {name: spark.read.parquet(f"{SILVER}/{name}/") for name in tables}
counts = {name: df.count() for name, df in silver.items()}
print(counts)

bronze_cases = lca_raw.select(F.trim("CASE_NUMBER").alias("c")).where("c <> ''").distinct().count()
employers = silver["employer"].select("employer_id")
problems = []
if counts["lca_filing"] != bronze_cases:
    problems.append(f"lca_filing has {counts['lca_filing']} rows, bronze has {bronze_cases} distinct cases")
for name, key in [("employer", ["employer_id"]), ("employer_alias", ["source_system", "name_normalized"]),
                  ("job_board", ["platform", "slug"]), ("lca_filing", ["case_number"]),
                  ("uscis_outcome", ["employer_id", "fiscal_year", "state"]),
                  ("prevailing_wage", ["area_code", "soc_code", "wage_year"]), ("occupation", ["soc_code"])]:
    dupes = counts[name] - silver[name].select(*key).distinct().count()
    if dupes:
        problems.append(f"{name}: {dupes} duplicate primary keys {key}")
for name in ["employer_alias", "job_board", "lca_filing", "uscis_outcome"]:
    orphans = silver[name].select("employer_id").distinct().join(employers, "employer_id", "left_anti").count()
    if orphans:
        problems.append(f"{name}: {orphans} employer_ids missing from employer")
occupations = silver["occupation"].select("soc_code")
for name in ["lca_filing", "prevailing_wage"]:
    orphans = silver[name].where(F.col("soc_code").isNotNull()).select("soc_code").distinct() \
                          .join(occupations, "soc_code", "left_anti").count()
    if orphans:
        problems.append(f"{name}: {orphans} soc_codes missing from occupation")
print("\n".join(problems) or "all checks passed")
assert not problems, problems

# COMMAND ----------
# MAGIC %md
# MAGIC ## Trace (docs/trace_3_employers.md, Cloud SQL column) and summary

# COMMAND ----------
lca = silver["lca_filing"]
display(lca.where(F.col("employer_id").isin("stripe", "databricks", "cognizant"))
           .groupBy("employer_id").count().orderBy("employer_id"))
display(lca.groupBy("fiscal_year", "fiscal_quarter").count().orderBy("fiscal_year", "fiscal_quarter"))
display(silver["employer_alias"].groupBy("source_system", "match_method").count().orderBy("source_system", "match_method"))
