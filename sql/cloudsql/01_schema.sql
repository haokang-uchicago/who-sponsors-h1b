-- Who Sponsors? -- Cloud SQL (MySQL 8.0) operational store. Contract: docs/data_contracts.md section 4.
--
-- Normalized (3NF), current-state tables. The app and MCP server read the warehouse views for analytics;
-- this store holds the cleaned records keyed the same way, plus job_posting, the currently open postings.
--
-- Keys follow the other stages so numbers can be traced end to end:
--   employer_id  = our key from ref/employer_crosswalk.csv (same ids as Snowflake DIM_EMPLOYER.employer_id)
--   (platform, slug) = a polled board, ref/target_employers.csv
--   case_number  = DOL LCA case, one row per case (latest quarterly file wins, as in Snowflake FACT_LCA)
--   name_normalized = output of normalize() in ingestion/coverage_check/check_coverage.py
--
-- Load order (foreign keys): occupation -> employer -> employer_alias, job_board -> everything else.
-- CREATE TABLE IF NOT EXISTS: re-running this file never drops data. Note it also never alters an existing
-- table: if job_posting was created earlier by upsert_job_postings.py --create-table, drop it once and re-run.
-- Wages are annual USD: hourly x 2080, weekly x 52, bi-weekly x 26, monthly x 12 (same as Snowflake).

CREATE DATABASE IF NOT EXISTS who_sponsors CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE who_sponsors;

-- ---------------------------------------------------------------- reference

-- SOC occupations seen in LCA filings or the OFLC wage library. 6-digit codes, e.g. 15-1252.
CREATE TABLE IF NOT EXISTS occupation (
  soc_code    CHAR(7)      NOT NULL,
  soc_title   VARCHAR(255) NULL,
  loaded_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (soc_code),
  CONSTRAINT chk_occupation_soc CHECK (REGEXP_LIKE(soc_code, '^[0-9]{2}-[0-9]{4}$'))
) ENGINE = InnoDB;

-- ---------------------------------------------------------------- employers

-- One row per employer_id. Every id used in lca_filing / uscis_outcome / job_board must exist here.
CREATE TABLE IF NOT EXISTS employer (
  employer_id     VARCHAR(255) NOT NULL,          -- crosswalk id ('stripe') or, if unmatched, the normalized DOL name
  name            VARCHAR(255) NOT NULL,          -- canonical name from the crosswalk, else most frequent DOL spelling
  naics_code      VARCHAR(10)  NULL,
  hq_state        CHAR(2)      NULL,
  id_source       VARCHAR(16)  NOT NULL,          -- crosswalk / target_list / dol_norm / uscis_norm
  loaded_at       TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (employer_id),
  CONSTRAINT chk_employer_id_source CHECK (id_source IN ('crosswalk', 'target_list', 'dol_norm', 'uscis_norm'))
) ENGINE = InnoDB;

-- Every normalized spelling we have seen, per source, and the employer it resolves to.
-- One normalized name -> exactly one employer (the PK enforces it). Mirrors Snowflake BRIDGE_EMPLOYER_ALIAS.
CREATE TABLE IF NOT EXISTS employer_alias (
  source_system    VARCHAR(8)   NOT NULL,         -- dol / uscis
  name_normalized  VARCHAR(255) NOT NULL,
  employer_id      VARCHAR(255) NOT NULL,
  example_raw_name VARCHAR(255) NULL,             -- most frequent raw spelling with this normalized form
  tax_id_last4     CHAR(4)      NULL,             -- USCIS only
  match_method     VARCHAR(16)  NOT NULL,         -- crosswalk: exact_norm / manual / fuzzy; else target_list / self
  loaded_at        TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (source_system, name_normalized),
  KEY idx_alias_employer (employer_id),
  CONSTRAINT fk_alias_employer FOREIGN KEY (employer_id) REFERENCES employer (employer_id) ON UPDATE CASCADE,
  CONSTRAINT chk_alias_source CHECK (source_system IN ('dol', 'uscis')),
  CONSTRAINT chk_alias_method CHECK (match_method IN ('exact_norm', 'manual', 'fuzzy', 'target_list', 'self')),
  CONSTRAINT chk_alias_tax_id CHECK (tax_id_last4 IS NULL OR REGEXP_LIKE(tax_id_last4, '^[0-9]{4}$'))
) ENGINE = InnoDB;

-- Job boards we poll (ref/target_employers.csv). Must be loaded before upsert_job_postings.py writes job_posting.
CREATE TABLE IF NOT EXISTS job_board (
  platform     VARCHAR(16)  NOT NULL,             -- greenhouse / lever
  slug         VARCHAR(128) NOT NULL,
  employer_id  VARCHAR(255) NOT NULL,
  loaded_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (platform, slug),
  KEY idx_board_employer (employer_id),
  CONSTRAINT fk_board_employer FOREIGN KEY (employer_id) REFERENCES employer (employer_id) ON UPDATE CASCADE,
  CONSTRAINT chk_board_platform CHECK (platform IN ('greenhouse', 'lever'))
) ENGINE = InnoDB;

-- ---------------------------------------------------------------- live postings (written by ingestion)

-- Currently open postings only. Written by ingestion/cloudsql/upsert_job_postings.py (Xinyao), which makes this
-- table equal to gs://.../silver/job_posting_state/ every 15 minutes: upsert every open posting, then delete
-- the ones that closed, in one transaction. Closed postings are not kept here; their history is the
-- OPENED / CHANGED / CLOSED events in Snowflake FACT_JOB_POSTING_EVENT.
-- Columns match that script's COLUMNS; change both together.
-- employer_id is copied in by the script (ref/target_employers.csv, slug -> employer_id) so the app can read
-- postings without a join. It must equal job_board.employer_id for the same board: load job_board from the same
-- target list. Both foreign keys fail the whole sync if a board or employer is missing, so load
-- employer and job_board first, and reload them whenever ref/target_employers.csv changes.
CREATE TABLE IF NOT EXISTS job_posting (
  source                  VARCHAR(16)  NOT NULL,      -- greenhouse / lever (= job_board.platform)
  slug                    VARCHAR(128) NOT NULL,
  job_id                  VARCHAR(64)  NOT NULL,      -- platform job id
  employer_id             VARCHAR(255) NULL,
  title                   VARCHAR(512) NULL,
  location_raw            TEXT         NULL,          -- free text; some boards list many offices (649 chars seen)
  salary_min              DOUBLE       NULL,          -- null if the posting shows no range
  salary_max              DOUBLE       NULL,
  mentions_no_sponsorship BOOLEAN      NULL,
  updated_at              DATETIME     NULL,          -- platform's own timestamp, UTC
  refreshed_at            TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (source, slug, job_id),
  KEY idx_posting_employer (employer_id),
  CONSTRAINT fk_posting_board FOREIGN KEY (source, slug) REFERENCES job_board (platform, slug) ON UPDATE CASCADE,
  CONSTRAINT fk_posting_employer FOREIGN KEY (employer_id) REFERENCES employer (employer_id) ON UPDATE CASCADE
) ENGINE = InnoDB;

-- ---------------------------------------------------------------- history (written by batch)

-- One row per DOL LCA case. Cleaned by the PySpark batch job from bronze/dol_lca/.
CREATE TABLE IF NOT EXISTS lca_filing (
  case_number            VARCHAR(32)   NOT NULL,
  employer_id            VARCHAR(255)  NOT NULL,
  employer_name_raw      VARCHAR(255)  NULL,          -- spelling on this filing (an alias row has its normalized form)
  employer_fein          VARCHAR(16)   NULL,
  fiscal_year            SMALLINT      NOT NULL,      -- FY of the DOL file (= FY of the decision)
  fiscal_quarter         TINYINT       NOT NULL,
  case_status            VARCHAR(32)   NOT NULL,      -- Certified / Certified - Withdrawn / Denied / Withdrawn
  visa_class             VARCHAR(16)   NOT NULL,      -- H-1B / H-1B1 Chile / H-1B1 Singapore / E-3 Australian
  received_date          DATE          NULL,
  decision_date          DATE          NULL,
  original_cert_date     DATE          NULL,          -- set for Certified - Withdrawn
  job_title              VARCHAR(500)  NULL,
  soc_code               CHAR(7)       NULL,
  is_full_time           BOOLEAN       NULL,
  n_workers              SMALLINT UNSIGNED NULL,      -- TOTAL_WORKER_POSITIONS
  new_employment         SMALLINT UNSIGNED NULL,      -- > 0: new hires, the people who enter the cap lottery
  continued_employment   SMALLINT UNSIGNED NULL,
  change_employer        SMALLINT UNSIGNED NULL,
  worksite_city          VARCHAR(128)  NULL,          -- primary worksite, title case
  worksite_county        VARCHAR(128)  NULL,
  worksite_state         CHAR(2)       NULL,
  worksite_postal_code   CHAR(5)       NULL,
  offered_wage_annual    DECIMAL(12,2) NULL,          -- WAGE_RATE_OF_PAY_FROM, annualized
  offered_wage_annual_to DECIMAL(12,2) NULL,          -- WAGE_RATE_OF_PAY_TO, annualized; null if no range
  wage_unit_raw          VARCHAR(16)   NULL,          -- Year / Month / Bi-Weekly / Week / Hour, kept for DQ
  prevailing_wage_annual DECIMAL(12,2) NULL,
  pw_wage_level          VARCHAR(4)    NULL,          -- I / II / III / IV; null when no OES level (e.g. survey)
  is_h1b_dependent       BOOLEAN       NULL,
  is_willful_violator    BOOLEAN       NULL,
  source_file            VARCHAR(255)  NOT NULL,      -- bronze path the row came from
  loaded_at              TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (case_number),
  KEY idx_lca_employer_year (employer_id, fiscal_year),
  KEY idx_lca_soc_geo (soc_code, worksite_state, worksite_city),
  CONSTRAINT fk_lca_employer FOREIGN KEY (employer_id) REFERENCES employer (employer_id) ON UPDATE CASCADE,
  CONSTRAINT fk_lca_occupation FOREIGN KEY (soc_code) REFERENCES occupation (soc_code),
  CONSTRAINT chk_lca_quarter CHECK (fiscal_quarter BETWEEN 1 AND 4),
  CONSTRAINT chk_lca_level CHECK (pw_wage_level IS NULL OR pw_wage_level IN ('I', 'II', 'III', 'IV')),
  CONSTRAINT chk_lca_wage CHECK (offered_wage_annual IS NULL OR offered_wage_annual >= 0)
) ENGINE = InnoDB;

-- USCIS H-1B Employer Data Hub outcomes. Grain: employer x fiscal year x state, the same grain as
-- Snowflake FACT_USCIS_OUTCOME, so the two stores reconcile row for row.
CREATE TABLE IF NOT EXISTS uscis_outcome (
  employer_id           VARCHAR(255) NOT NULL,
  fiscal_year           SMALLINT     NOT NULL,
  state                 CHAR(2)      NOT NULL,      -- 'XX' when USCIS gives no state
  initial_approvals     INT UNSIGNED NOT NULL DEFAULT 0,
  initial_denials       INT UNSIGNED NOT NULL DEFAULT 0,
  continuing_approvals  INT UNSIGNED NOT NULL DEFAULT 0,
  continuing_denials    INT UNSIGNED NOT NULL DEFAULT 0,
  n_source_rows         INT UNSIGNED NOT NULL,      -- Data Hub rows (city/zip level) summed into this row
  loaded_at             TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (employer_id, fiscal_year, state),
  CONSTRAINT fk_uscis_employer FOREIGN KEY (employer_id) REFERENCES employer (employer_id) ON UPDATE CASCADE
) ENGINE = InnoDB;

-- OFLC prevailing wage library (ALC_Export), annualized from hourly (x 2080).
CREATE TABLE IF NOT EXISTS prevailing_wage (
  area_code      VARCHAR(16)   NOT NULL,            -- OFLC wage area (MSA / non-MSA code)
  soc_code       CHAR(7)       NOT NULL,
  wage_year      SMALLINT      NOT NULL,            -- 2026 = July 2025 - June 2026 wage year
  level1_annual  DECIMAL(12,2) NULL,
  level2_annual  DECIMAL(12,2) NULL,
  level3_annual  DECIMAL(12,2) NULL,
  level4_annual  DECIMAL(12,2) NULL,
  average_annual DECIMAL(12,2) NULL,
  loaded_at      TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (area_code, soc_code, wage_year),
  KEY idx_pw_soc (soc_code),
  CONSTRAINT fk_pw_occupation FOREIGN KEY (soc_code) REFERENCES occupation (soc_code),
  CONSTRAINT chk_pw_levels CHECK (level1_annual IS NULL OR level4_annual IS NULL OR level1_annual <= level4_annual)
) ENGINE = InnoDB;
