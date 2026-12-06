"""Stage 3 (warehouse & data quality) in one command.

  python snowflake/warehouse.py staging-ddl         # create STAGING tables (safe to re-run, keeps data)
  python snowflake/warehouse.py load --bronze       # GCS bronze/silver -> STAGING (any load_staging.py args)
  python snowflake/warehouse.py build               # STAGING -> MART star schema + serving views
  python snowflake/warehouse.py dq                  # data quality checks; exits 1 if any check FAILs
  python snowflake/warehouse.py all --sample        # staging-ddl + load + build + dq in one go

Connection settings come from .env (see .env.example):
  SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, and SNOWFLAKE_PRIVATE_KEY_FILE (key-pair, recommended) or SNOWFLAKE_PASSWORD;
  SNOWFLAKE_ROLE (WHO_SPONSORS_RW for these scripts), SNOWFLAKE_WAREHOUSE, SNOWFLAKE_DATABASE.
Or set SNOWFLAKE_CONNECTION_NAME to use a named connection from ~/.snowflake/connections.toml or config.toml;
SNOWFLAKE_ROLE / SNOWFLAKE_WAREHOUSE still override it.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
SQL = HERE / "sql"

try:
    from dotenv import load_dotenv
    load_dotenv(HERE.parent / ".env")
except ImportError:
    pass


def connect():
    import snowflake.connector
    env = os.environ.get
    overrides = {k: env(v) for k, v in [("role", "SNOWFLAKE_ROLE"), ("warehouse", "SNOWFLAKE_WAREHOUSE")] if env(v)}
    overrides["database"] = env("SNOWFLAKE_DATABASE") or "WHO_SPONSORS"
    overrides["session_parameters"] = {"QUERY_TAG": "who_sponsors_warehouse"}
    if env("SNOWFLAKE_CONNECTION_NAME"):
        return snowflake.connector.connect(connection_name=env("SNOWFLAKE_CONNECTION_NAME"), **overrides)
    params = {"account": env("SNOWFLAKE_ACCOUNT"), "user": env("SNOWFLAKE_USER"), **overrides}
    if env("SNOWFLAKE_PRIVATE_KEY_FILE"):
        params.update(authenticator="SNOWFLAKE_JWT", private_key_file=env("SNOWFLAKE_PRIVATE_KEY_FILE"))
    else:
        params["password"] = env("SNOWFLAKE_PASSWORD")
    missing = [k for k in ("account", "user") if not params.get(k)]
    if missing:
        sys.exit(f"Missing Snowflake settings: {missing}. Fill in .env (see .env.example).")
    return snowflake.connector.connect(**params)


def run_sql(conn, name):
    """Run every statement in snowflake/sql/<name> in one session. Returns the cursors."""
    text = (SQL / name).read_text()
    print(f"Running {name}")
    return list(conn.execute_string(text, remove_comments=True))


def build(conn):
    for name in ("02_mart_ddl.sql", "03_mart_build.sql", "04_views.sql"):
        run_sql(conn, name)
    cur = conn.cursor()
    for t in ("DIM_EMPLOYER", "DIM_OCCUPATION", "DIM_GEO", "DIM_DATE", "FACT_LCA", "FACT_USCIS_OUTCOME",
              "FACT_JOB_POSTING_EVENT", "V_EMPLOYER_SPONSOR_PROFILE", "V_OPEN_ROLES_WITH_HISTORY",
              "V_DQ_RECONCILIATION"):
        n = cur.execute(f"SELECT COUNT(*) FROM WHO_SPONSORS.MART.{t}").fetchone()[0]
        print(f"  MART.{t:<28} {n:>12,}")


def dq(conn):
    rows = run_sql(conn, "05_dq.sql")[-1].fetchall()
    counts = {s: sum(r[5] == s for r in rows) for s in ("PASS", "WARN", "FAIL")}
    width = max(len(r[2]) for r in rows) if rows else 10
    for group, check, obj, expected, actual, status, detail in rows:
        if status != "PASS":
            print(f"  {status:<4} {group:<14} {obj:<{width}}  expected {expected}, got {actual}"
                  + (f"  [{detail}]" if detail else ""))
    print(f"DQ: {counts['PASS']} pass, {counts['WARN']} warn, {counts['FAIL']} fail "
          f"(all rows: SELECT * FROM WHO_SPONSORS.MART.V_DQ_CHECKS_LATEST)")
    return counts["FAIL"] == 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd in ("load", "all"):
        import load_staging
    with connect() as conn:
        if cmd in ("staging-ddl", "all"):
            run_sql(conn, "01_staging.sql")
    if cmd in ("load", "all"):
        load_staging.main(rest)
    with connect() as conn:
        if cmd in ("build", "all"):
            build(conn)
        if cmd in ("dq", "all"):
            return 0 if dq(conn) else 1
    if cmd not in ("staging-ddl", "load", "build", "all"):
        print(f"unknown command {cmd!r}\n{__doc__}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
