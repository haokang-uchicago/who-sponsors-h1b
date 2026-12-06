-- MART star schema (docs/data_contracts.md section 5): 5 dimensions, 3 facts, plus a bridge and
-- reference tables. Surrogate keys are HASH() of the natural key, so they stay the same across rebuilds
-- (the app and MCP server can cache them). Constraints are informational (Snowflake does not enforce
-- PK/FK), the DQ checks in 05_dq.sql verify them.
-- Tables are CREATE OR REPLACE: the MART is rebuilt from STAGING by 03_mart_build.sql.

USE SCHEMA WHO_SPONSORS.MART;

-- ---------- Dimensions ----------
CREATE OR REPLACE TABLE DIM_DATE (
  date_key        NUMBER(8,0) PRIMARY KEY,   -- YYYYMMDD
  date            DATE NOT NULL,
  fiscal_year     NUMBER(4,0) NOT NULL,      -- US federal FY: Oct 1 - Sep 30
  fiscal_quarter  NUMBER(1,0) NOT NULL,      -- Q1 = Oct-Dec
  calendar_year   NUMBER(4,0), month NUMBER(2,0), week_start DATE
);

CREATE OR REPLACE TABLE DIM_WAGE_LEVEL (
  wage_level_key  NUMBER(1,0) PRIMARY KEY,   -- 1-4, 0 = unknown
  wage_level      VARCHAR NOT NULL,          -- I, II, III, IV, UNKNOWN
  lottery_entries NUMBER(1,0),               -- FY2027 weighted lottery: I=1 ... IV=4
  description     VARCHAR
);

CREATE OR REPLACE TABLE DIM_EMPLOYER (
  employer_key        NUMBER(19,0) PRIMARY KEY,
  employer_id         VARCHAR NOT NULL UNIQUE,  -- our key: crosswalk id, target-board id, or normalized DOL name
  name                VARCHAR,                  -- most frequent raw DOL spelling
  naics               VARCHAR,
  hq_state            VARCHAR,
  platform            VARCHAR,                  -- greenhouse / lever if we poll a board
  slug                VARCHAR,
  fein_count          NUMBER,                   -- distinct EMPLOYER_FEIN values in DOL
  name_variant_count  NUMBER,                   -- distinct raw names across DOL and USCIS
  id_source           VARCHAR                   -- crosswalk / target_list / dol_norm / uscis_norm
);

CREATE OR REPLACE TABLE DIM_OCCUPATION (
  occupation_key   NUMBER(19,0) PRIMARY KEY,
  soc_code         VARCHAR NOT NULL UNIQUE,     -- 6-digit, e.g. 15-1252
  soc_title        VARCHAR,
  soc_major_group  VARCHAR,                     -- e.g. 15
  major_group_name VARCHAR
);

CREATE OR REPLACE TABLE DIM_GEO (
  geo_key      NUMBER(19,0) PRIMARY KEY,
  city         VARCHAR,
  state        VARCHAR,
  county       VARCHAR,
  postal_code  VARCHAR,
  area_code    VARCHAR                          -- OFLC wage area; null until the county->area crosswalk is landed
);

-- ---------- Bridge / reference ----------
CREATE OR REPLACE TABLE BRIDGE_EMPLOYER_ALIAS (
  source_system  VARCHAR NOT NULL,              -- dol / uscis / board
  raw_name_norm  VARCHAR NOT NULL,              -- normalized raw name (or platform:slug for boards)
  employer_id    VARCHAR NOT NULL,
  match_method   VARCHAR NOT NULL,              -- crosswalk method / target_list / exact_norm / self
  PRIMARY KEY (source_system, raw_name_norm)
);

CREATE OR REPLACE TABLE REF_TITLE_SOC_RULE (   -- posting titles have no SOC code; first matching rule wins
  priority NUMBER, pattern VARCHAR, soc_code VARCHAR, note VARCHAR
);

CREATE OR REPLACE TABLE REF_PREVAILING_WAGE (
  area_code VARCHAR, soc_code VARCHAR, wage_year NUMBER(4,0),
  level1_annual FLOAT, level2_annual FLOAT, level3_annual FLOAT, level4_annual FLOAT, average_annual FLOAT,
  PRIMARY KEY (area_code, soc_code, wage_year)
);

CREATE OR REPLACE TABLE REF_DOL_SELECTED_STATISTICS (
  fiscal_year NUMBER(4,0), fiscal_quarter NUMBER(1,0), metric VARCHAR, value NUMBER, source_url VARCHAR
);

CREATE OR REPLACE TABLE LCA_LOAD_SUMMARY (       -- what we loaded per quarterly file, by the DOL metrics
  fiscal_year NUMBER(4,0), fiscal_quarter NUMBER(1,0), metric VARCHAR, staging_value NUMBER, mart_value NUMBER,
  is_sample BOOLEAN                              -- loaded from snowflake/sample/, not a real DOL file
);

-- ---------- Facts ----------
CREATE OR REPLACE TABLE FACT_LCA (                -- grain: one LCA case (latest quarterly file wins)
  case_number             VARCHAR PRIMARY KEY,
  employer_key            NUMBER(19,0) REFERENCES DIM_EMPLOYER (employer_key),
  occupation_key          NUMBER(19,0) REFERENCES DIM_OCCUPATION (occupation_key),
  geo_key                 NUMBER(19,0) REFERENCES DIM_GEO (geo_key),          -- primary worksite
  wage_level_key          NUMBER(1,0)  REFERENCES DIM_WAGE_LEVEL (wage_level_key),
  received_date_key       NUMBER(8,0)  REFERENCES DIM_DATE (date_key),
  decision_date_key       NUMBER(8,0)  REFERENCES DIM_DATE (date_key),
  original_cert_date_key  NUMBER(8,0)  REFERENCES DIM_DATE (date_key),  -- set for Certified - Withdrawn
  fiscal_year             NUMBER(4,0),     -- FY of the DOL file (= FY of the decision)
  fiscal_quarter          NUMBER(1,0),
  case_status             VARCHAR,
  visa_class              VARCHAR,
  job_title               VARCHAR,
  employer_name_raw       VARCHAR,
  employer_fein           VARCHAR,
  is_certified            BOOLEAN,         -- Certified or Certified - Withdrawn: the employer did get a certified LCA
  is_full_time            BOOLEAN,
  is_new_employment       BOOLEAN,         -- NEW_EMPLOYMENT > 0: the people who enter the cap lottery
  n_workers               NUMBER,
  offered_wage_annual     FLOAT,
  offered_wage_annual_to  FLOAT,
  prevailing_wage_annual  FLOAT,
  wage_premium_pct        FLOAT,           -- offered / prevailing - 1
  wage_level              VARCHAR,
  source_file             VARCHAR,
  n_source_files          NUMBER           -- >1 when the case appeared in several quarterly files
);

CREATE OR REPLACE TABLE FACT_USCIS_OUTCOME (      -- grain: employer x fiscal year x state
  employer_key          NUMBER(19,0) REFERENCES DIM_EMPLOYER (employer_key),
  fiscal_year           NUMBER(4,0),
  state                 VARCHAR,
  initial_approvals     NUMBER,
  initial_denials       NUMBER,
  continuing_approvals  NUMBER,
  continuing_denials    NUMBER,
  tax_id_last4          VARCHAR,           -- comma list if several
  n_source_rows         NUMBER,
  PRIMARY KEY (employer_key, fiscal_year, state)
);

CREATE OR REPLACE TABLE FACT_JOB_POSTING_EVENT (  -- grain: one posting event (contract section 2)
  event_id                VARCHAR PRIMARY KEY,
  employer_key            NUMBER(19,0) REFERENCES DIM_EMPLOYER (employer_key),
  occupation_key          NUMBER(19,0) REFERENCES DIM_OCCUPATION (occupation_key),  -- from title rules, nullable
  geo_key                 NUMBER(19,0) REFERENCES DIM_GEO (geo_key),                -- parsed "City, ST", nullable
  event_date_key          NUMBER(8,0)  REFERENCES DIM_DATE (date_key),
  source                  VARCHAR,
  slug                    VARCHAR,
  job_id                  VARCHAR,
  event_type              VARCHAR,         -- OPENED / CHANGED / CLOSED
  title                   VARCHAR,
  location_raw            VARCHAR,
  salary_min              FLOAT,
  salary_max              FLOAT,
  mentions_no_sponsorship BOOLEAN,
  updated_at              TIMESTAMP_TZ,
  polled_at               TIMESTAMP_TZ,
  event_count             NUMBER(1,0)      -- always 1, for SUM()
);

-- DQ results keep their history across runs (not replaced).
CREATE TABLE IF NOT EXISTS DQ_CHECK_RESULT (
  run_id VARCHAR, run_at TIMESTAMP_NTZ, check_group VARCHAR, check_name VARCHAR, object_name VARCHAR,
  expected VARCHAR, actual VARCHAR, status VARCHAR, detail VARCHAR
);
