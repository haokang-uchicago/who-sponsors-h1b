"""
Who Sponsors? -- batch cleaning (Stage 2): bronze -> silver, PySpark DataFrame API only.

Used by the Databricks notebook databricks/batch_clean.py; unit-tested locally in batch/tests/test_clean.py.

Serverless-safe: no .cache(), no .rdd, no Python UDFs (normalize() runs on the driver over distinct names), and
ANSI-mode safe (casts are regex-guarded, dates use try_to_timestamp), because Databricks serverless enables ANSI.

Every rule mirrors snowflake/sql/03_mart_build.sql, so Cloud SQL and the warehouse reconcile row for row:
  - one row per LCA CASE_NUMBER, the latest quarterly file wins
  - wages annualized: Year x1, Month x12, Bi-Weekly x26, Week x52, Hour x2080 (OFLC wages are hourly: x2080)
  - dates "2024-12-31 00:00:00" or "12/31/2024"; SOC "15-1252.00" -> "15-1252"; cities title case
  - employer resolution: ref/employer_crosswalk.csv > ref/target_employers.csv > the normalized name itself;
    a USCIS name equal to a DOL name inherits the DOL employer. Names use normalize() from
    ingestion/coverage_check/check_coverage.py.
Output tables match sql/cloudsql/01_schema.sql (column names and meaning).
"""
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

from ingestion.coverage_check.check_coverage import normalize

BLANK_NAME = "(blank name)"          # same placeholder as the warehouse for filings with no employer name
NO_STATE = "XX"                      # USCIS rows with no state (the warehouse uses 'UNKNOWN')
ANNUAL = {"YEAR": 1, "MONTH": 12, "BI-WEEKLY": 26, "WEEK": 52, "HOUR": 2080}
WAGE_LEVELS = ["I", "II", "III", "IV"]
NUMBER_RE = r"^[0-9]+(\.[0-9]+)?$|^\.[0-9]+$"


# ---------------------------------------------------------------- column helpers
def null_if(c, v):
    """NULLIF(c, v). F.nullif in PySpark 3.5 fails on unresolved columns, so build it from WHEN."""
    return F.when(c != v, c)


def trimmed(c):
    """Trimmed string, '' -> null."""
    return null_if(F.trim(c), F.lit(""))


def to_num(c):
    """'$1,234.50' -> 1234.5; unparseable -> null (the warehouse TO_NUM). Regex-guarded, so safe in ANSI mode."""
    s = F.regexp_replace(c, r"[^0-9.]", "")
    return F.when(s.rlike(NUMBER_RE), s.cast(T.DoubleType()))


def to_int(c):
    n = to_num(c)
    return F.when(n < 2_000_000_000, F.floor(n).cast(T.IntegerType()))


def annualize(amount, unit):
    """Amount x the multiplier for its pay unit, rounded to cents; unknown unit -> null."""
    u = F.upper(F.trim(unit))
    mult = F.lit(None).cast(T.DoubleType())
    for name, m in ANNUAL.items():
        mult = F.when(u == name, F.lit(float(m))).otherwise(mult)
    return F.round(to_num(amount) * mult, 2)


def loose_date(c):
    s = F.trim(c)
    return F.coalesce(F.to_date(F.try_to_timestamp(F.substring(s, 1, 10), F.lit("yyyy-MM-dd"))),
                      F.to_date(F.try_to_timestamp(s, F.lit("M/d/yyyy"))))


def soc6(c):
    return null_if(F.regexp_extract(F.trim(c), r"([0-9]{2}-[0-9]{4})", 1), F.lit(""))


def city_clean(c):
    return null_if(F.initcap(F.trim(F.regexp_replace(c, " +", " "))), F.lit(""))


def yes_no(c):
    u = F.upper(F.trim(c))
    return F.when(u.isin("Y", "YES"), F.lit(True)).when(u.isin("N", "NO"), F.lit(False))


def last4(c):
    """USCIS tax ID -> 4 digits, restoring lost leading zeros ('612' -> '0612'); '' or '0' -> null."""
    d = F.regexp_replace(c, r"[^0-9]", "")
    four = F.when(F.length(d) >= 4, F.substring(d, -4, 4)).when(F.length(d) > 0, F.lpad(d, 4, "0"))
    return null_if(four, F.lit("0000"))


def col_or_null(df, name):
    """Column if the files have it, else null. FY2025 Q1 has 97 columns, the rest 98, and DOL renamed
    H-1B_DEPENDENT to H_1B_DEPENDENT after FY2025 Q1 (mergeSchema keeps both)."""
    return F.col(f"`{name}`") if name in df.columns else F.lit(None).cast(T.StringType())


def add_normalized(df, src, out):
    """Add normalize(src) as `out`, blank -> '(blank name)'.

    normalize() runs on the driver over the distinct names (about 200k), then joins back: no Python UDF, so the
    workers never need to import this repo."""
    names = [r[0] for r in df.select(src).distinct().collect()]
    pairs = [(n, normalize(n) if n is not None else "") for n in names]
    schema = T.StructType([T.StructField("_name", T.StringType()), T.StructField(out, T.StringType())])
    lookup = df.sparkSession.createDataFrame(pairs, schema)
    return (df.join(lookup, df[src].eqNullSafe(lookup["_name"]), "left").drop("_name")
              .withColumn(out, F.coalesce(null_if(F.col(out), F.lit("")), F.lit(BLANK_NAME))))


def most_frequent(df, key, value, out):
    """Per key, the most frequent non-null value; ties -> smallest value. Deterministic, unlike MODE()."""
    counts = df.where(F.col(value).isNotNull()).groupBy(key, value).count()
    w = Window.partitionBy(key).orderBy(F.desc("count"), F.asc(value))
    return counts.withColumn("_r", F.row_number().over(w)).where("_r = 1").select(key, F.col(value).alias(out))


# ---------------------------------------------------------------- LCA
def dedupe_lca(raw: DataFrame) -> DataFrame:
    """One row per CASE_NUMBER: the latest quarterly file (fy, q partition columns from the bronze path) wins."""
    w = Window.partitionBy("CASE_NUMBER").orderBy(F.desc("fy"), F.desc("q"), F.desc("_source_file"))
    return (raw.withColumn("CASE_NUMBER", trimmed(F.col("CASE_NUMBER")))
               .where(F.col("CASE_NUMBER").isNotNull())
               .withColumn("_r", F.row_number().over(w)).where("_r = 1").drop("_r"))


def normalized_lca(raw: DataFrame) -> DataFrame:
    """Deduped LCA with EMPLOYER_NAME_NORM. Compute once and pass to the functions below."""
    return add_normalized(dedupe_lca(raw), "EMPLOYER_NAME", "EMPLOYER_NAME_NORM")


def clean_lca(lca: DataFrame, dol_alias: DataFrame) -> DataFrame:
    """normalized_lca(bronze dol_lca) -> lca_filing rows (sql/cloudsql/01_schema.sql)."""
    lca = lca.join(dol_alias.select(F.col("name_normalized").alias("EMPLOYER_NAME_NORM"), "employer_id"),
                   "EMPLOYER_NAME_NORM", "left")
    level = F.upper(F.trim(col_or_null(lca, "PW_WAGE_LEVEL")))
    return lca.select(
        F.col("CASE_NUMBER").alias("case_number"),
        F.coalesce("employer_id", "EMPLOYER_NAME_NORM").alias("employer_id"),
        trimmed(F.col("EMPLOYER_NAME")).alias("employer_name_raw"),
        trimmed(F.col("EMPLOYER_FEIN")).alias("employer_fein"),
        F.col("fy").cast(T.ShortType()).alias("fiscal_year"),
        F.col("q").cast(T.ByteType()).alias("fiscal_quarter"),
        trimmed(F.col("CASE_STATUS")).alias("case_status"),
        trimmed(F.col("VISA_CLASS")).alias("visa_class"),
        loose_date(F.col("RECEIVED_DATE")).alias("received_date"),
        loose_date(F.col("DECISION_DATE")).alias("decision_date"),
        loose_date(col_or_null(lca, "ORIGINAL_CERT_DATE")).alias("original_cert_date"),
        trimmed(F.col("JOB_TITLE")).alias("job_title"),
        soc6(F.col("SOC_CODE")).alias("soc_code"),
        yes_no(F.col("FULL_TIME_POSITION")).alias("is_full_time"),
        to_int(F.col("TOTAL_WORKER_POSITIONS")).alias("n_workers"),
        to_int(col_or_null(lca, "NEW_EMPLOYMENT")).alias("new_employment"),
        to_int(col_or_null(lca, "CONTINUED_EMPLOYMENT")).alias("continued_employment"),
        to_int(col_or_null(lca, "CHANGE_EMPLOYER")).alias("change_employer"),
        city_clean(F.col("WORKSITE_CITY")).alias("worksite_city"),
        null_if(F.initcap(F.trim(col_or_null(lca, "WORKSITE_COUNTY"))), F.lit("")).alias("worksite_county"),
        F.upper(trimmed(F.col("WORKSITE_STATE"))).alias("worksite_state"),
        null_if(F.substring(F.trim(col_or_null(lca, "WORKSITE_POSTAL_CODE")), 1, 5), F.lit("")).alias("worksite_postal_code"),
        annualize(F.col("WAGE_RATE_OF_PAY_FROM"), F.col("WAGE_UNIT_OF_PAY")).alias("offered_wage_annual"),
        annualize(F.col("WAGE_RATE_OF_PAY_TO"), F.col("WAGE_UNIT_OF_PAY")).alias("offered_wage_annual_to"),
        trimmed(F.col("WAGE_UNIT_OF_PAY")).alias("wage_unit_raw"),
        annualize(F.col("PREVAILING_WAGE"), F.col("PW_UNIT_OF_PAY")).alias("prevailing_wage_annual"),
        F.when(level.isin(*WAGE_LEVELS), level).alias("pw_wage_level"),
        # FY2025 Q1 calls it H-1B_DEPENDENT, later files H_1B_DEPENDENT
        yes_no(F.coalesce(col_or_null(lca, "H_1B_DEPENDENT"), col_or_null(lca, "H-1B_DEPENDENT"))).alias("is_h1b_dependent"),
        yes_no(col_or_null(lca, "WILLFUL_VIOLATOR")).alias("is_willful_violator"),
        F.col("_source_file").alias("source_file"),
    )


# ---------------------------------------------------------------- employers
def _names(df, raw_col, tax_col=None):
    """Distinct normalized names (df has the normalized column `name_normalized`) with most frequent raw spelling."""
    d = df.withColumn("_raw", trimmed(F.col(raw_col)))
    out = d.select("name_normalized").distinct().join(
        most_frequent(d, "name_normalized", "_raw", "example_raw_name"), "name_normalized", "left")
    if tax_col is None:
        return out.withColumn("tax_id_last4", F.lit(None).cast(T.StringType()))
    d = d.withColumn("_tax", last4(F.col(f"`{tax_col}`")))
    return out.join(most_frequent(d, "name_normalized", "_tax", "tax_id_last4"), "name_normalized", "left")


def _ranked(names, crosswalk, targets, xw_col, extra=None):
    """Per name the highest-priority candidate. Candidates: (name_normalized, employer_id, match_method, prio)."""
    xw = (crosswalk.where(trimmed(F.col(xw_col)).isNotNull())
                   .select(F.col(xw_col).alias("name_normalized"), "employer_id",
                           F.coalesce(trimmed(F.col("match_method")), F.lit("manual")).alias("match_method"),
                           F.lit(1).alias("prio")))
    tg = (targets.where(F.col("employer_name_norm") != BLANK_NAME)
                 .select(F.col("employer_name_norm").alias("name_normalized"), "employer_id",
                         F.lit("target_list").alias("match_method"), F.lit(3).alias("prio")))
    selfs = names.select("name_normalized", F.col("name_normalized").alias("employer_id"),
                         F.lit("self").alias("match_method"), F.lit(4).alias("prio"))
    cands = xw.unionByName(tg).unionByName(selfs)
    if extra is not None:
        cands = cands.unionByName(extra)
    w = Window.partitionBy("name_normalized").orderBy("prio", "employer_id")
    return (cands.join(names.select("name_normalized"), "name_normalized", "inner")     # only names we have seen
                 .withColumn("_r", F.row_number().over(w)).where("_r = 1").drop("_r", "prio")
                 .join(names, "name_normalized", "left"))


def prepare_targets(targets: DataFrame) -> DataFrame:
    """ref/target_employers.csv as a DataFrame -> plus employer_name_norm."""
    return add_normalized(targets.withColumn("employer_name", trimmed(F.col("employer_name"))),
                          "employer_name", "employer_name_norm")


def build_aliases(lca: DataFrame, uscis: DataFrame, crosswalk: DataFrame, targets: DataFrame):
    """(dol_alias, uscis_alias): source_system, name_normalized, employer_id, example_raw_name, tax_id_last4, match_method.

    lca = normalized_lca(...), uscis = add_normalized(bronze uscis, 'Employer', 'name_normalized'),
    targets = prepare_targets(...). Priority (the warehouse order):
      DOL:   crosswalk > target list > self
      USCIS: crosswalk > same normalized name as a DOL name ('exact_norm', inherits its employer) > target list > self
    """
    cols = ["source_system", "name_normalized", "employer_id", "example_raw_name", "tax_id_last4", "match_method"]
    dol_names = _names(lca.withColumnRenamed("EMPLOYER_NAME_NORM", "name_normalized"), "EMPLOYER_NAME")
    dol = _ranked(dol_names, crosswalk, targets, "dol_name_normalized").withColumn("source_system", F.lit("dol"))
    us_names = _names(uscis, "Employer", "Tax ID")
    via_dol = (us_names.select("name_normalized")
                       .join(dol.select("name_normalized", "employer_id"), "name_normalized", "inner")
                       .select("name_normalized", "employer_id", F.lit("exact_norm").alias("match_method"), F.lit(2).alias("prio")))
    usc = (_ranked(us_names, crosswalk, targets, "uscis_name_normalized", extra=via_dol)
           .withColumn("source_system", F.lit("uscis")))
    return dol.select(cols), usc.select(cols)


def build_employers(lca, uscis, dol_alias, uscis_alias, crosswalk, targets) -> DataFrame:
    """One row per employer_id used anywhere (both alias tables and every polled board)."""
    ids = (dol_alias.select("employer_id").unionByName(uscis_alias.select("employer_id"))
                    .unionByName(targets.select("employer_id")).distinct())
    d = lca.join(dol_alias.select(F.col("name_normalized").alias("EMPLOYER_NAME_NORM"), "employer_id"), "EMPLOYER_NAME_NORM")
    d = (d.withColumn("_n", trimmed(F.col("EMPLOYER_NAME"))).withColumn("_naics", trimmed(F.col("NAICS_CODE")))
          .withColumn("_st", F.upper(trimmed(F.col("EMPLOYER_STATE")))))
    u = uscis.join(uscis_alias.select("name_normalized", "employer_id"), "name_normalized")
    u = (u.withColumn("_n", trimmed(F.col("Employer"))).withColumn("_naics", trimmed(F.col("NAICS")))
          .withColumn("_st", F.upper(trimmed(F.col("State")))))
    two = lambda df: df.where(F.length("_st") == 2)
    xw = crosswalk.groupBy("employer_id").agg(F.max(trimmed(F.col("employer_name_canonical"))).alias("xw_name"))
    tg = targets.groupBy("employer_id").agg(F.max("employer_name").alias("tg_name"), F.lit(True).alias("is_target"))
    parts = [xw, most_frequent(d, "employer_id", "_n", "dol_name"), tg, most_frequent(u, "employer_id", "_n", "usc_name"),
             most_frequent(d, "employer_id", "_naics", "dol_naics"), most_frequent(u, "employer_id", "_naics", "usc_naics"),
             most_frequent(two(d), "employer_id", "_st", "dol_state"), most_frequent(two(u), "employer_id", "_st", "usc_state")]
    e = ids
    for p in parts:
        e = e.join(p, "employer_id", "left")
    return e.select(
        "employer_id",
        F.coalesce("xw_name", "dol_name", "tg_name", "usc_name", "employer_id").alias("name"),
        F.coalesce("dol_naics", "usc_naics").alias("naics_code"),
        F.coalesce("dol_state", "usc_state").alias("hq_state"),
        F.when(F.col("xw_name").isNotNull(), "crosswalk").when(F.col("is_target"), "target_list")
         .when(F.col("dol_name").isNotNull(), "dol_norm").otherwise("uscis_norm").alias("id_source"))


def build_job_boards(targets: DataFrame) -> DataFrame:
    """Polled boards, keyed by the target-list employer_id (the id upsert_job_postings.py writes)."""
    return targets.select(F.lower(trimmed(F.col("platform"))).alias("platform"),
                          F.lower(trimmed(F.col("slug"))).alias("slug"), "employer_id").distinct()


# ---------------------------------------------------------------- USCIS, OFLC, occupations
def clean_uscis(uscis: DataFrame, uscis_alias: DataFrame) -> DataFrame:
    """add_normalized(bronze uscis_hub) -> uscis_outcome: employer x fiscal year x state (the warehouse grain)."""
    u = uscis.join(uscis_alias.select("name_normalized", "employer_id"), "name_normalized", "left")
    state = F.upper(trimmed(F.col("State")))
    measures = [("Initial Approval", "initial_approvals"), ("Initial Denial", "initial_denials"),
                ("Continuing Approval", "continuing_approvals"), ("Continuing Denial", "continuing_denials")]
    return (u.withColumn("fiscal_year", F.coalesce(to_int(F.col("`Fiscal Year`")), F.col("fy").cast(T.IntegerType()))
                         .cast(T.ShortType()))
             .withColumn("state", F.when(F.length(state) == 2, state).otherwise(F.lit(NO_STATE)))
             .groupBy(F.coalesce("employer_id", "name_normalized").alias("employer_id"), "fiscal_year", "state")
             .agg(*[F.sum(F.coalesce(to_int(F.col(f"`{src}`")), F.lit(0))).cast(T.IntegerType()).alias(dst)
                    for src, dst in measures],
                  F.count(F.lit(1)).cast(T.IntegerType()).alias("n_source_rows")))


def clean_oflc(raw: DataFrame) -> DataFrame:
    """bronze oflc_wage (hourly, plus fy) -> prevailing_wage, annualized x2080. One row per area x SOC x year."""
    hourly = lambda c: F.round(to_num(F.col(c)) * 2080, 2)
    w = Window.partitionBy("area_code", "soc_code", "wage_year").orderBy(F.asc_nulls_last("_geo"))
    return (raw.select(trimmed(F.col("Area")).alias("area_code"), soc6(F.col("SocCode")).alias("soc_code"),
                       F.col("fy").cast(T.ShortType()).alias("wage_year"), to_int(F.col("GeoLvl")).alias("_geo"),
                       hourly("Level1").alias("level1_annual"), hourly("Level2").alias("level2_annual"),
                       hourly("Level3").alias("level3_annual"), hourly("Level4").alias("level4_annual"),
                       hourly("Average").alias("average_annual"))
               .where(F.col("area_code").isNotNull() & F.col("soc_code").isNotNull())
               .withColumn("_r", F.row_number().over(w)).where("_r = 1").drop("_r", "_geo"))


def build_occupations(lca: DataFrame, prevailing_wage: DataFrame) -> DataFrame:
    """SOC codes from LCA (title = most frequent SOC_TITLE) and OFLC, so every soc_code in the facts exists here."""
    socs = lca.select(soc6(F.col("SOC_CODE")).alias("soc_code"), trimmed(F.col("SOC_TITLE")).alias("_t"))
    codes = (socs.select("soc_code").unionByName(prevailing_wage.select("soc_code"))
                 .where(F.col("soc_code").isNotNull()).distinct())
    return codes.join(most_frequent(socs, "soc_code", "_t", "soc_title"), "soc_code", "left")


def build_all(lca_raw, uscis_raw, oflc_raw, crosswalk, targets):
    """Every silver table, as {name: DataFrame}. Inputs are bronze DataFrames (all string) plus fy/q/_source_file."""
    lca = normalized_lca(lca_raw)
    uscis = add_normalized(uscis_raw, "Employer", "name_normalized")
    targets = prepare_targets(targets)
    dol_alias, uscis_alias = build_aliases(lca, uscis, crosswalk, targets)
    prevailing_wage = clean_oflc(oflc_raw)
    return {
        "occupation": build_occupations(lca, prevailing_wage),
        "employer": build_employers(lca, uscis, dol_alias, uscis_alias, crosswalk, targets),
        "employer_alias": dol_alias.unionByName(uscis_alias),
        "job_board": build_job_boards(targets),
        "lca_filing": clean_lca(lca, dol_alias),
        "uscis_outcome": clean_uscis(uscis, uscis_alias),
        "prevailing_wage": prevailing_wage,
    }
