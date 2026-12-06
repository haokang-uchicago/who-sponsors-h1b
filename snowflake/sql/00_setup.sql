-- One-off account setup. Run ONCE in Snowsight as ACCOUNTADMIN (Worksheets -> paste -> Run All).
-- Creates the database, schemas, an XS warehouse that suspends after 60 s, and two roles:
--   WHO_SPONSORS_RW : owns STAGING and MART; used by the warehouse scripts (snowflake/warehouse.py)
--   WHO_SPONSORS_RO : read-only on MART; used by the Streamlit app and the MCP server
-- No passwords or keys in this file. Users are created at the bottom, credentials set in Snowsight.

USE ROLE ACCOUNTADMIN;

CREATE WAREHOUSE IF NOT EXISTS WHO_SPONSORS_WH
  WAREHOUSE_SIZE = XSMALL AUTO_SUSPEND = 60 AUTO_RESUME = TRUE INITIALLY_SUSPENDED = TRUE
  COMMENT = 'Who Sponsors? final project';

CREATE DATABASE IF NOT EXISTS WHO_SPONSORS;
CREATE SCHEMA IF NOT EXISTS WHO_SPONSORS.STAGING COMMENT = 'Raw loads from GCS bronze/silver, all strings';
CREATE SCHEMA IF NOT EXISTS WHO_SPONSORS.MART    COMMENT = 'Star schema + serving views';

CREATE ROLE IF NOT EXISTS WHO_SPONSORS_RW;
CREATE ROLE IF NOT EXISTS WHO_SPONSORS_RO;
GRANT ROLE WHO_SPONSORS_RO TO ROLE WHO_SPONSORS_RW;   -- RW can do everything RO can
GRANT ROLE WHO_SPONSORS_RW TO ROLE SYSADMIN;          -- keep the role hierarchy tidy

GRANT USAGE ON WAREHOUSE WHO_SPONSORS_WH TO ROLE WHO_SPONSORS_RO;
GRANT USAGE ON WAREHOUSE WHO_SPONSORS_WH TO ROLE WHO_SPONSORS_RW;
GRANT USAGE ON DATABASE WHO_SPONSORS TO ROLE WHO_SPONSORS_RO;
GRANT USAGE ON DATABASE WHO_SPONSORS TO ROLE WHO_SPONSORS_RW;

-- RW owns both schemas, so it can create / replace any table, view or function in them.
GRANT OWNERSHIP ON SCHEMA WHO_SPONSORS.STAGING TO ROLE WHO_SPONSORS_RW COPY CURRENT GRANTS;
GRANT OWNERSHIP ON SCHEMA WHO_SPONSORS.MART    TO ROLE WHO_SPONSORS_RW COPY CURRENT GRANTS;

-- RO reads MART only (current and future tables and views).
GRANT USAGE ON SCHEMA WHO_SPONSORS.MART TO ROLE WHO_SPONSORS_RO;
GRANT SELECT ON ALL TABLES    IN SCHEMA WHO_SPONSORS.MART TO ROLE WHO_SPONSORS_RO;
GRANT SELECT ON ALL VIEWS     IN SCHEMA WHO_SPONSORS.MART TO ROLE WHO_SPONSORS_RO;
GRANT SELECT ON FUTURE TABLES IN SCHEMA WHO_SPONSORS.MART TO ROLE WHO_SPONSORS_RO;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA WHO_SPONSORS.MART TO ROLE WHO_SPONSORS_RO;

-- ---------------------------------------------------------------------------------------------
-- Users. Uncomment what you need, run, then set credentials in Snowsight (Admin -> Users & Roles).
-- Snowflake requires MFA for password users, so scripts and the app should use KEY-PAIR auth:
--   openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out rsa_key.p8 -nocrypt
--   openssl rsa -in rsa_key.p8 -pubout -out rsa_key.pub
--   ALTER USER <name> SET RSA_PUBLIC_KEY = '<contents of rsa_key.pub without the BEGIN/END lines>';
-- Keep rsa_key.p8 out of git; point SNOWFLAKE_PRIVATE_KEY_FILE in .env at it.
-- ---------------------------------------------------------------------------------------------
-- CREATE USER IF NOT EXISTS WS_APP TYPE = SERVICE DEFAULT_ROLE = WHO_SPONSORS_RO DEFAULT_WAREHOUSE = WHO_SPONSORS_WH
--   COMMENT = 'Streamlit app + MCP server (Hao)';
-- GRANT ROLE WHO_SPONSORS_RO TO USER WS_APP;
--
-- CREATE USER IF NOT EXISTS WS_LOADER TYPE = SERVICE DEFAULT_ROLE = WHO_SPONSORS_RW DEFAULT_WAREHOUSE = WHO_SPONSORS_WH
--   COMMENT = 'Warehouse load / build / DQ scripts';
-- GRANT ROLE WHO_SPONSORS_RW TO USER WS_LOADER;
