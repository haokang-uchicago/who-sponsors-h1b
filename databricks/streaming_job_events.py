# Databricks notebook source
# MAGIC %md
# MAGIC # Job posting events (Structured Streaming)
# MAGIC Reads each new poll file from `raw/jobs/`, compares it with the previous state of the same
# MAGIC board, and appends OPENED / CLOSED / CHANGED rows to `silver/job_posting_event/`.
# MAGIC Run as a scheduled Job every 15 minutes; `availableNow=True` processes whatever is new and stops.
# MAGIC Needs the repo on the cluster path (Repos) so `ingestion.common` / `ingestion.events` import.

# COMMAND ----------
import json

import pandas as pd
from pyspark.sql import Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

from ingestion.common import parse_poll
from ingestion.events import EVENT_COLUMNS, process_polls

dbutils.widgets.text("bucket", "who-sponsors-raw")
BUCKET = dbutils.widgets.get("bucket")
BASE = f"gs://{BUCKET}"
RAW = f"{BASE}/raw/jobs/"
EVENTS_OUT = f"{BASE}/silver/job_posting_event/"
STATE = f"{BASE}/silver/job_posting_state/"       # latest known jobs per board: one row per (source, slug, job_id)
CHECKPOINT = f"{BASE}/_checkpoints/job_posting_event/"

JOB_STATE_SCHEMA = T.StructType([
    T.StructField("source", T.StringType()), T.StructField("slug", T.StringType()),
    T.StructField("job_id", T.StringType()), T.StructField("title", T.StringType()),
    T.StructField("location_raw", T.StringType()), T.StructField("salary_min", T.DoubleType()),
    T.StructField("salary_max", T.DoubleType()), T.StructField("mentions_no_sponsorship", T.BooleanType()),
    T.StructField("updated_at", T.StringType())])
EVENT_SCHEMA = T.StructType([
    T.StructField("event_id", T.StringType()), T.StructField("source", T.StringType()),
    T.StructField("slug", T.StringType()), T.StructField("job_id", T.StringType()),
    T.StructField("event_type", T.StringType()), T.StructField("title", T.StringType()),
    T.StructField("location_raw", T.StringType()), T.StructField("salary_min", T.DoubleType()),
    T.StructField("salary_max", T.DoubleType()), T.StructField("mentions_no_sponsorship", T.BooleanType()),
    T.StructField("updated_at", T.StringType()), T.StructField("polled_at", T.StringType())])

# COMMAND ----------
def read_state():
    df = spark.read.schema(JOB_STATE_SCHEMA).parquet(STATE)
    try:
        # Spark Connect (serverless) resolves paths lazily: a missing folder only raises on the first action,
        # not on .parquet(), so probe it here. First run has no state yet -> start empty.
        df.limit(1).collect()
    except Exception:
        return spark.createDataFrame([], JOB_STATE_SCHEMA)
    return df


def process_board(pdf: pd.DataFrame) -> pd.DataFrame:
    """Runs once per (source, slug). pdf has one row per poll file (kind='poll') plus the board's
    previous state rows (kind='state'). Emits events; state is rewritten separately."""
    source, slug = pdf["source"].iloc[0], pdf["slug"].iloc[0]
    # pandas turns nulls into NaN; NaN != None would make every unchanged job look CHANGED, so convert back.
    prev = {r.job_id: {k: (None if pd.isna(v) else v) for k, v in r._asdict().items()}
            for r in pdf[pdf.kind == "state"].itertuples()}
    polls = []
    for r in pdf[pdf.kind == "poll"].itertuples():
        polls.append((r.polled_at, source, slug, parse_poll(json.loads(r.body))))
    events, _ = process_polls(prev, polls)
    return pd.DataFrame(events, columns=EVENT_COLUMNS)


def next_state(events_df, old_state_df):
    """Apply events to state: OPENED/CHANGED upsert, CLOSED delete."""
    w = Window.partitionBy("source", "slug", "job_id").orderBy(F.col("polled_at").desc())
    latest = events_df.withColumn("rn", F.row_number().over(w)).filter("rn = 1").drop("rn")
    keys = ["source", "slug", "job_id"]
    untouched = old_state_df.join(latest.select(*keys), keys, "left_anti")
    live = latest.filter("event_type != 'CLOSED'").select(*JOB_STATE_SCHEMA.fieldNames())
    return untouched.unionByName(live)


def handle_batch(batch_df, batch_id):
    # batch_df: one row per poll file -> columns path, body. Recover source/slug/polled_at from the JSON wrapper.
    polls = (batch_df
             .withColumn("source", F.get_json_object("body", "$.source"))
             .withColumn("slug", F.get_json_object("body", "$.slug"))
             .withColumn("polled_at", F.get_json_object("body", "$.polled_at"))
             .withColumn("kind", F.lit("poll"))
             .select("source", "slug", "polled_at", "body", "kind"))
    if polls.isEmpty():   # DataFrame API: .rdd is not available on serverless compute
        return
    state = read_state().withColumn("kind", F.lit("state"))
    boards = polls.select("source", "slug").distinct()
    state_rows = state.join(boards, ["source", "slug"], "inner")
    # one frame, columns = union of both kinds, grouped per board
    cols = ["source", "slug", "kind", "polled_at", "body"] + [c for c in JOB_STATE_SCHEMA.fieldNames()
                                                              if c not in ("source", "slug")]
    def pad(df):
        for c in cols:
            if c not in df.columns:
                df = df.withColumn(c, F.lit(None).cast("string") if c not in ("salary_min", "salary_max", "mentions_no_sponsorship")
                                   else F.lit(None).cast("double" if c != "mentions_no_sponsorship" else "boolean"))
        return df.select(*cols)
    combined = pad(polls).unionByName(pad(state_rows))
    # Serverless compute has no .cache(), so materialise this batch's events once and re-read them.
    # (Recomputing from `combined` after STATE is overwritten would see the new state and emit wrong events.)
    tmp_events = f"{BASE}/_tmp/job_posting_event/"
    (combined.groupBy("source", "slug").applyInPandas(process_board, EVENT_SCHEMA)
             .write.mode("overwrite").parquet(tmp_events))
    events = spark.read.schema(EVENT_SCHEMA).parquet(tmp_events)

    # 1) append events. Contract section 2: polled_at and updated_at are timestamps (ISO strings inside pandas).
    (events.withColumn("event_date", F.to_date("polled_at"))
           .withColumn("polled_at", F.to_timestamp("polled_at"))
           .withColumn("updated_at", F.to_timestamp("updated_at"))
           .write.mode("append").partitionBy("event_date").parquet(EVENTS_OUT))

    # 2) update state: write to a temp path first, then overwrite (cannot read and overwrite one path in a job).
    next_state(events, read_state()).write.mode("overwrite").parquet(STATE + "_tmp")
    spark.read.schema(JOB_STATE_SCHEMA).parquet(STATE + "_tmp").write.mode("overwrite").parquet(STATE)

# COMMAND ----------
# The streaming binaryFile source cannot infer its schema; it has to be given explicitly.
BINARY_SCHEMA = T.StructType([
    T.StructField("path", T.StringType()), T.StructField("modificationTime", T.TimestampType()),
    T.StructField("length", T.LongType()), T.StructField("content", T.BinaryType())])

stream = (spark.readStream.format("binaryFile").schema(BINARY_SCHEMA).option("pathGlobFilter", "*.json")
          # One poll round is ~55 files (~150 MB). Process a round at a time so the first run over a big backlog
          # does not try to hold everything in memory at once (that crashed the serverless session).
          .option("maxFilesPerTrigger", 55)
          .option("recursiveFileLookup", "true").load(RAW)
          .select(F.col("content").cast("string").alias("body"), F.col("path")))

query = (stream.writeStream.foreachBatch(handle_batch)
         .option("checkpointLocation", CHECKPOINT)
         .trigger(availableNow=True).start())
query.awaitTermination()
