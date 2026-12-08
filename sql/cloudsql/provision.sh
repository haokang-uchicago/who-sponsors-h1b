#!/usr/bin/env bash
# Create the Cloud SQL instance and the app user (issue #5). Run once, from the repo root:
#
#   REGION=us-central1 bash sql/cloudsql/provision.sh
#
# Needs roles/cloudsql.admin on the project and the Cloud SQL Admin API (sqladmin.googleapis.com) enabled.
# Passwords come from .env (CLOUDSQL_ROOT_PASSWORD, CLOUDSQL_USER, CLOUDSQL_PASSWORD); they never go into git.
# Then start the Auth Proxy and create the tables (see README.md):
#   cloud-sql-proxy <connection name printed below> --port 3306 &
#   python -m batch.load_cloudsql --apply-schema && python -m batch.load_cloudsql
#
# Cost: db-g1-small (shared core, 1.7 GB) + 10 GB SSD, zonal, no backups: roughly $1 a day.
# Stop it when idle:  gcloud sql instances patch "$INSTANCE" --activation-policy NEVER   (ALWAYS to start again)
set -euo pipefail

PROJECT=${PROJECT:-who-sponsors-h1b-516901}
REGION=${REGION:-us-central1}          # same region as the bucket
INSTANCE=${INSTANCE:-who-sponsors-mysql}
TIER=${TIER:-db-g1-small}

set -a; source .env; set +a
: "${CLOUDSQL_ROOT_PASSWORD:?set CLOUDSQL_ROOT_PASSWORD in .env}"
: "${CLOUDSQL_USER:?set CLOUDSQL_USER in .env}"
: "${CLOUDSQL_PASSWORD:?set CLOUDSQL_PASSWORD in .env}"

# --edition ENTERPRISE: new projects default to Enterprise Plus, which has no shared-core tiers.
gcloud sql instances create "$INSTANCE" --project "$PROJECT" --region "$REGION" \
  --database-version MYSQL_8_0 --edition ENTERPRISE --tier "$TIER" \
  --storage-type SSD --storage-size 10 --storage-auto-increase \
  --availability-type zonal --no-backup \
  --root-password "$CLOUDSQL_ROOT_PASSWORD"

gcloud sql users create "$CLOUDSQL_USER" --instance "$INSTANCE" --project "$PROJECT" \
  --host % --password "$CLOUDSQL_PASSWORD"

echo "connection name / public IP:"
gcloud sql instances describe "$INSTANCE" --project "$PROJECT" --format 'value(connectionName,ipAddresses[0].ipAddress)'
