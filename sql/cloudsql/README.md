# Cloud SQL (MySQL 8.0) operational store (Stage 2)

Contract: [docs/data_contracts.md](../../docs/data_contracts.md) section 4. Schema: [01_schema.sql](01_schema.sql).

## Tables

| Table | Grain | Written by |
|---|---|---|
| `occupation` | one SOC code (6-digit) | batch |
| `employer` | one `employer_id` (our key, same as Snowflake `DIM_EMPLOYER.employer_id`) | batch, from the crosswalk |
| `employer_alias` | one normalized spelling per source (`dol` / `uscis`) → one employer | batch, from the crosswalk |
| `job_board` | one polled board (`platform`, `slug`) | batch, from `ref/target_employers.csv` |
| `job_posting` | one currently open posting (`source`, `slug`, `job_id`); closed ones are deleted | **`ingestion/cloudsql/upsert_job_postings.py` (Xinyao)**, every 15 min |
| `lca_filing` | one DOL LCA case | batch |
| `uscis_outcome` | employer × fiscal year × state (same grain as Snowflake `FACT_USCIS_OUTCOME`) | batch |
| `prevailing_wage` | OFLC area × SOC × wage year, annualized | batch |

Load order (foreign keys): `occupation` → `employer` → `employer_alias`, `job_board` → the rest.
`employer` and `job_board` must be loaded (from `ref/target_employers.csv`) before `upsert_job_postings.py` runs, or its sync fails the foreign keys. Reload them whenever that file changes.

Conventions: wages are annual USD (hour × 2080, week × 52, bi-weekly × 26, month × 12), timestamps are UTC
`DATETIME`, SOC codes are `NN-NNNN` (strip the `.00`), names in `*_normalized` come from `normalize()` in
`ingestion/coverage_check/check_coverage.py`.

## Create the instance (once)

Needs `roles/cloudsql.admin` on the project and the Cloud SQL Admin API enabled. Put `CLOUDSQL_ROOT_PASSWORD`, `CLOUDSQL_USER` and `CLOUDSQL_PASSWORD` in `.env`, then:

```bash
REGION=us-central1 bash sql/cloudsql/provision.sh     # MySQL 8.0, db-g1-small, 10 GB SSD, about $1/day
cloud-sql-proxy <connection name it prints> --port 3306 &   # brew install cloud-sql-proxy; uses your gcloud login
python -m batch.load_cloudsql --apply-schema          # creates who_sponsors and the 8 tables, no mysql client needed
python -m batch.load_cloudsql                         # loads silver (about 11 min over the proxy)
```

Run the Python steps in the environment from `requirements.txt` (`google-cloud-storage`, `pymysql`, `pyarrow`).

The team instance is `who-sponsors-h1b-516901:us-central1:who-sponsors-mysql`. It was created and loaded on 2026-12-08, and the row counts and trace match silver.

With the proxy, `.env` has `CLOUDSQL_HOST=127.0.0.1` and no authorized networks are needed. Stop the instance when it is not in use: `gcloud sql instances patch who-sponsors-mysql --activation-policy NEVER`.

## Apply the schema

Safe to re-run: every statement is `CREATE ... IF NOT EXISTS`, nothing is dropped.

- **Cloud SQL Studio** (GCP console → the instance → Cloud SQL Studio): paste `01_schema.sql` and run.
- **From your machine** with the [Cloud SQL Auth Proxy](https://cloud.google.com/sql/docs/mysql/sql-proxy):
  ```bash
  cloud-sql-proxy <PROJECT>:<REGION>:<INSTANCE> --port 3306 &
  mysql -h 127.0.0.1 -u "$CLOUDSQL_USER" -p < sql/cloudsql/01_schema.sql
  ```

## Load the batch tables

`python -m batch.load_cloudsql` writes every table except `job_posting` from `gs://<bucket>/silver/`. With the Auth Proxy running as above, set `CLOUDSQL_HOST=127.0.0.1` in `.env`. Over the public IP with SSL, set `CLOUDSQL_SSL_CA` to the server CA file instead. See [batch/README.md](../../batch/README.md) section 3.

To try it locally without GCP: `docker run -d --rm --name mysql-test -e MYSQL_ROOT_PASSWORD=test mysql:8.0`, then
`docker exec -i mysql-test mysql -uroot -ptest < sql/cloudsql/01_schema.sql`.
