-- Build the MART from STAGING. Idempotent: every table is fully rewritten (INSERT OVERWRITE),
-- so re-running after a new load is always safe. Run after 02_mart_ddl.sql.

-- ---------- Helper functions (STAGING, used only during the build) ----------
CREATE OR REPLACE FUNCTION WHO_SPONSORS.STAGING.TO_NUM(s VARCHAR) RETURNS FLOAT
  AS $$ TRY_TO_DOUBLE(NULLIF(REGEXP_REPLACE(s, '[^0-9.]', ''), '')) $$;

-- DOL wage units -> annual multiplier. Unknown unit -> NULL (counted by the DQ checks).
CREATE OR REPLACE FUNCTION WHO_SPONSORS.STAGING.ANNUALIZE(amount VARCHAR, unit VARCHAR) RETURNS FLOAT
  AS $$ WHO_SPONSORS.STAGING.TO_NUM(amount) *
        CASE UPPER(TRIM(unit)) WHEN 'YEAR' THEN 1 WHEN 'MONTH' THEN 12 WHEN 'BI-WEEKLY' THEN 26
                               WHEN 'WEEK' THEN 52 WHEN 'HOUR' THEN 2080 END $$;

-- Bronze dates are strings like "2024-12-31 00:00:00" (pandas) or "12/31/2024".
CREATE OR REPLACE FUNCTION WHO_SPONSORS.STAGING.LOOSE_DATE(s VARCHAR) RETURNS DATE
  AS $$ COALESCE(TRY_TO_DATE(LEFT(TRIM(s), 10), 'YYYY-MM-DD'), TRY_TO_DATE(TRIM(s), 'MM/DD/YYYY')) $$;

CREATE OR REPLACE FUNCTION WHO_SPONSORS.STAGING.DATE_KEY(d DATE) RETURNS NUMBER
  AS $$ TO_NUMBER(TO_CHAR(d, 'YYYYMMDD')) $$;

-- "15-1252.00" -> "15-1252"
CREATE OR REPLACE FUNCTION WHO_SPONSORS.STAGING.SOC6(s VARCHAR) RETURNS VARCHAR
  AS $$ REGEXP_SUBSTR(TRIM(s), '[0-9]{2}-[0-9]{4}') $$;

CREATE OR REPLACE FUNCTION WHO_SPONSORS.STAGING.CITY_CLEAN(s VARCHAR) RETURNS VARCHAR
  AS $$ NULLIF(INITCAP(TRIM(REGEXP_REPLACE(s, ' +', ' '))), '') $$;

USE SCHEMA WHO_SPONSORS.MART;

-- ---------- Static dimensions ----------
INSERT OVERWRITE INTO DIM_DATE
SELECT STAGING.DATE_KEY(d), d,
       IFF(MONTH(d) >= 10, YEAR(d) + 1, YEAR(d)),
       CASE WHEN MONTH(d) >= 10 THEN 1 WHEN MONTH(d) <= 3 THEN 2 WHEN MONTH(d) <= 6 THEN 3 ELSE 4 END,
       YEAR(d), MONTH(d), DATE_TRUNC('week', d)
FROM (SELECT DATEADD(day, ROW_NUMBER() OVER (ORDER BY SEQ4()) - 1, '2019-10-01'::DATE) AS d
      FROM TABLE(GENERATOR(ROWCOUNT => 3380)));          -- 2019-10-01 .. 2028-12

INSERT OVERWRITE INTO DIM_WAGE_LEVEL VALUES
  (1, 'I',   1, 'Entry level (about 17th percentile of local wages)'),
  (2, 'II',  2, 'Qualified (about 34th percentile)'),
  (3, 'III', 3, 'Experienced (about 50th percentile)'),
  (4, 'IV',  4, 'Fully competent (about 67th percentile)'),
  (0, 'UNKNOWN', NULL, 'No PW_WAGE_LEVEL on the LCA (e.g. survey-based prevailing wage)');

INSERT OVERWRITE INTO REF_TITLE_SOC_RULE VALUES
  (10, 'data scientist|applied scientist|research scientist|machine learning scientist|quantitative researcher', '15-2051', 'Data Scientists'),
  (20, 'data engineer|analytics engineer|database|data architect|data platform', '15-1243', 'Database Architects'),
  (30, 'security engineer|security analyst|cybersecurity|information security', '15-1212', 'Information Security Analysts'),
  (40, 'hardware|asic|silicon|fpga|chip design|electrical engineer|rf engineer', '17-2072', 'Electronics Engineers, Except Computer'),
  (50, 'mechanical engineer', '17-2141', 'Mechanical Engineers'),
  (60, 'data analyst|business intelligence|bi analyst|analytics manager', '15-2051', 'Data Scientists (incl. BI analysts, 15-2051.01)'),
  (70, 'software|developer|swe|sre|site reliability|devops|machine learning engineer|ml engineer|frontend|backend|full stack|fullstack|mobile engineer|ios|android', '15-1252', 'Software Developers'),
  (75, 'solutions architect|technical architect|cloud architect|systems architect|enterprise architect|solutions engineer|sales engineer|presales|forward deployed|deployment strategist', '15-1299', 'Computer Occupations, All Other (incl. computer systems engineers/architects)'),
  (80, 'product manager|product management|program manager|programme manager|project manager|technical program', '15-1299', 'Computer Occupations, All Other (incl. IT project managers)'),
  (85, 'product designer|ux designer|ui designer|user experience', '15-1255', 'Web and Digital Interface Designers'),
  (90, 'accountant|accounting|financial analyst', '13-2011', 'Accountants and Auditors'),
  (92, 'account executive|account manager|account director|sales|business development|customer success|partner manager', '41-3091', 'Sales Representatives of Services (rarely H-1B)'),
  (94, 'counsel|attorney|lawyer|legal', '23-1011', 'Lawyers'),
  (96, 'recruiter|talent acquisition|people partner|human resources', '13-1071', 'Human Resources Specialists'),
  (99, 'engineer', '15-1252', 'Generic "engineer" falls back to Software Developers');

INSERT OVERWRITE INTO REF_DOL_SELECTED_STATISTICS
SELECT TRY_TO_NUMBER(FISCAL_YEAR), TRY_TO_NUMBER(FISCAL_QUARTER), TRIM(METRIC), TRY_TO_NUMBER(VALUE), SOURCE_URL
FROM STAGING.DOL_SELECTED_STATISTICS;

-- ---------- LCA: one row per case, latest quarterly file wins ----------
CREATE OR REPLACE TEMPORARY TABLE LCA_DEDUP AS
SELECT r.*, COUNT(*) OVER (PARTITION BY CASE_NUMBER) AS N_FILES
FROM STAGING.LCA_RAW r
WHERE NULLIF(TRIM(CASE_NUMBER), '') IS NOT NULL
QUALIFY ROW_NUMBER() OVER (PARTITION BY CASE_NUMBER ORDER BY _FY DESC, _Q DESC, _LOADED_AT DESC) = 1;

-- ---------- Employer resolution -> BRIDGE_EMPLOYER_ALIAS ----------
-- Priority: hand-checked crosswalk > target-board list > the normalized name itself.
CREATE OR REPLACE TEMPORARY TABLE BR_DOL AS
SELECT raw_name_norm, employer_id, match_method FROM (
  SELECT DOL_NAME_NORMALIZED AS raw_name_norm, EMPLOYER_ID AS employer_id,
         COALESCE(NULLIF(MATCH_METHOD, ''), 'crosswalk') AS match_method, 1 AS prio
  FROM STAGING.EMPLOYER_CROSSWALK WHERE NULLIF(DOL_NAME_NORMALIZED, '') IS NOT NULL
  UNION ALL
  SELECT EMPLOYER_NAME_NORM, EMPLOYER_ID, 'target_list', 2
  FROM STAGING.TARGET_EMPLOYERS WHERE NULLIF(EMPLOYER_NAME_NORM, '') IS NOT NULL
  UNION ALL
  SELECT DISTINCT COALESCE(NULLIF(EMPLOYER_NAME_NORM, ''), '(blank name)'),
                  COALESCE(NULLIF(EMPLOYER_NAME_NORM, ''), '(blank name)'), 'self', 3
  FROM LCA_DEDUP
) QUALIFY ROW_NUMBER() OVER (PARTITION BY raw_name_norm ORDER BY prio, employer_id) = 1;

-- A USCIS name that equals a DOL name inherits the DOL employer_id.
CREATE OR REPLACE TEMPORARY TABLE BR_USCIS AS
SELECT raw_name_norm, employer_id, match_method FROM (
  SELECT USCIS_NAME_NORMALIZED AS raw_name_norm, EMPLOYER_ID AS employer_id,
         COALESCE(NULLIF(MATCH_METHOD, ''), 'crosswalk') AS match_method, 1 AS prio
  FROM STAGING.EMPLOYER_CROSSWALK WHERE NULLIF(USCIS_NAME_NORMALIZED, '') IS NOT NULL
  UNION ALL
  SELECT u.n, d.employer_id, 'exact_norm', 2
  FROM (SELECT DISTINCT EMPLOYER_NAME_NORM AS n FROM STAGING.USCIS_RAW) u JOIN BR_DOL d ON d.raw_name_norm = u.n
  UNION ALL
  SELECT EMPLOYER_NAME_NORM, EMPLOYER_ID, 'target_list', 3
  FROM STAGING.TARGET_EMPLOYERS WHERE NULLIF(EMPLOYER_NAME_NORM, '') IS NOT NULL
  UNION ALL
  SELECT DISTINCT COALESCE(NULLIF(EMPLOYER_NAME_NORM, ''), '(blank name)'),
                  COALESCE(NULLIF(EMPLOYER_NAME_NORM, ''), '(blank name)'), 'self', 4
  FROM STAGING.USCIS_RAW
) QUALIFY ROW_NUMBER() OVER (PARTITION BY raw_name_norm ORDER BY prio, employer_id) = 1;

-- Same normalized USCIS name, unrelated company: rows with this tax ID (last 4 digits) get their own employer.
-- Only for confirmed cases. Other unlisted tax IDs under crosswalk names are the same company with a mistyped
-- tax ID (e.g. Riot Games 8567 vs 8564), so a strict tax-ID join would split real employers.
CREATE OR REPLACE TEMPORARY TABLE USCIS_TAX_ID_OVERRIDE (raw_name_norm VARCHAR, tax_id_last4 VARCHAR, employer_id VARCHAR, note VARCHAR);
INSERT INTO USCIS_TAX_ID_OVERRIDE VALUES
  ('lucid', '8992', 'lucid_holdings', 'Lucid Holdings LLC, New Orleans LA: not Lucid Motors (Newark CA)');

-- Every USCIS row with its resolved employer_id (name bridge, then the tax-ID override).
CREATE OR REPLACE TEMPORARY TABLE USCIS_EMP AS
SELECT u.*, COALESCE(o.employer_id, b.employer_id) AS RESOLVED_EMPLOYER_ID
FROM STAGING.USCIS_RAW u
JOIN BR_USCIS b ON b.raw_name_norm = COALESCE(NULLIF(u.EMPLOYER_NAME_NORM, ''), '(blank name)')
LEFT JOIN USCIS_TAX_ID_OVERRIDE o
  ON o.raw_name_norm = b.raw_name_norm
 AND o.tax_id_last4 = LPAD(RIGHT(REGEXP_REPLACE(COALESCE(u.TAX_ID, ''), '[^0-9]', ''), 4), 4, '0');

-- A polled board maps to the employer its company name resolves to in DOL, so board and LCA ids agree.
CREATE OR REPLACE TEMPORARY TABLE BR_BOARD AS
SELECT platform, slug, employer_id, match_method FROM (
  SELECT LOWER(PLATFORM) AS platform, LOWER(SLUG) AS slug, EMPLOYER_ID AS employer_id, 'crosswalk' AS match_method, 1 AS prio
  FROM STAGING.EMPLOYER_CROSSWALK WHERE NULLIF(SLUG, '') IS NOT NULL
  UNION ALL
  SELECT LOWER(t.PLATFORM), LOWER(t.SLUG), d.employer_id, 'target_list->dol', 2
  FROM STAGING.TARGET_EMPLOYERS t JOIN BR_DOL d ON d.raw_name_norm = t.EMPLOYER_NAME_NORM
  UNION ALL
  SELECT LOWER(PLATFORM), LOWER(SLUG), EMPLOYER_ID, 'target_list', 3 FROM STAGING.TARGET_EMPLOYERS
) QUALIFY ROW_NUMBER() OVER (PARTITION BY platform, slug ORDER BY prio, employer_id) = 1;

INSERT OVERWRITE INTO BRIDGE_EMPLOYER_ALIAS
SELECT 'dol', raw_name_norm, employer_id, match_method FROM BR_DOL
UNION ALL SELECT 'uscis', raw_name_norm, employer_id, match_method FROM BR_USCIS
UNION ALL SELECT 'uscis', raw_name_norm || ' [tax id ' || tax_id_last4 || ']', employer_id, 'tax_id_override' FROM USCIS_TAX_ID_OVERRIDE
UNION ALL SELECT 'board', platform || ':' || slug, employer_id, match_method FROM BR_BOARD;

-- ---------- DIM_EMPLOYER ----------
-- Name, NAICS and HQ state = the most common value per employer. MODE() picks a random winner on a tie,
-- which made about 1,700 small employers change name between rebuilds, so ties go to the smallest value.
INSERT OVERWRITE INTO DIM_EMPLOYER
WITH ids AS (SELECT DISTINCT employer_id FROM BRIDGE_EMPLOYER_ALIAS),
dol_rows AS (
  SELECT b.employer_id, l.EMPLOYER_NAME AS name, l.NAICS_CODE AS naics, UPPER(TRIM(l.EMPLOYER_STATE)) AS hq_state, l.EMPLOYER_FEIN AS fein
  FROM LCA_DEDUP l JOIN BR_DOL b ON b.raw_name_norm = COALESCE(NULLIF(l.EMPLOYER_NAME_NORM, ''), '(blank name)')),
dol_mode AS (
  SELECT employer_id, attr, val FROM (
    SELECT employer_id, 'name' AS attr, name AS val FROM dol_rows UNION ALL
    SELECT employer_id, 'naics', naics FROM dol_rows UNION ALL
    SELECT employer_id, 'hq_state', hq_state FROM dol_rows)
  WHERE val IS NOT NULL GROUP BY 1, 2, 3
  QUALIFY ROW_NUMBER() OVER (PARTITION BY employer_id, attr ORDER BY COUNT(*) DESC, val) = 1),
dol AS (
  SELECT r.employer_id, MAX(IFF(m.attr = 'name', m.val, NULL)) AS name, MAX(IFF(m.attr = 'naics', m.val, NULL)) AS naics,
         MAX(IFF(m.attr = 'hq_state', m.val, NULL)) AS hq_state, r.fein_count
  FROM (SELECT employer_id, COUNT(DISTINCT fein) AS fein_count FROM dol_rows GROUP BY 1) r
  LEFT JOIN dol_mode m ON m.employer_id = r.employer_id GROUP BY r.employer_id, r.fein_count),
usc_mode AS (
  SELECT employer_id, attr, val FROM (
    SELECT RESOLVED_EMPLOYER_ID AS employer_id, 'name' AS attr, EMPLOYER AS val FROM USCIS_EMP UNION ALL
    SELECT RESOLVED_EMPLOYER_ID, 'naics', NAICS FROM USCIS_EMP UNION ALL
    SELECT RESOLVED_EMPLOYER_ID, 'hq_state', UPPER(TRIM(STATE)) FROM USCIS_EMP)
  WHERE val IS NOT NULL GROUP BY 1, 2, 3
  QUALIFY ROW_NUMBER() OVER (PARTITION BY employer_id, attr ORDER BY COUNT(*) DESC, val) = 1),
usc AS (
  SELECT employer_id, MAX(IFF(attr = 'name', val, NULL)) AS name, MAX(IFF(attr = 'naics', val, NULL)) AS naics,
         MAX(IFF(attr = 'hq_state', val, NULL)) AS hq_state
  FROM usc_mode GROUP BY 1),
variants AS (
  SELECT employer_id, COUNT(DISTINCT raw) AS n FROM (
    SELECT b.employer_id, l.EMPLOYER_NAME AS raw FROM LCA_DEDUP l
    JOIN BR_DOL b ON b.raw_name_norm = COALESCE(NULLIF(l.EMPLOYER_NAME_NORM, ''), '(blank name)')
    UNION ALL
    SELECT u.RESOLVED_EMPLOYER_ID, u.EMPLOYER FROM USCIS_EMP u)
  GROUP BY 1),
xw AS (SELECT EMPLOYER_ID AS employer_id, MAX(EMPLOYER_NAME_CANONICAL) AS name FROM STAGING.EMPLOYER_CROSSWALK GROUP BY 1),
tgt AS (SELECT EMPLOYER_ID AS employer_id, MAX(EMPLOYER_NAME) AS name FROM STAGING.TARGET_EMPLOYERS GROUP BY 1),
board AS (SELECT employer_id, MIN(platform) AS platform, MIN_BY(slug, platform || slug) AS slug FROM BR_BOARD GROUP BY 1)
SELECT HASH(i.employer_id), i.employer_id,
       COALESCE(xw.name, dol.name, tgt.name, usc.name, i.employer_id),
       COALESCE(dol.naics, usc.naics), COALESCE(dol.hq_state, usc.hq_state),
       board.platform, board.slug, COALESCE(dol.fein_count, 0), COALESCE(variants.n, 0),
       CASE WHEN xw.employer_id IS NOT NULL THEN 'crosswalk'
            WHEN tgt.employer_id IS NOT NULL THEN 'target_list'
            WHEN dol.employer_id IS NOT NULL THEN 'dol_norm' ELSE 'uscis_norm' END
FROM ids i
LEFT JOIN dol ON dol.employer_id = i.employer_id
LEFT JOIN usc ON usc.employer_id = i.employer_id
LEFT JOIN variants ON variants.employer_id = i.employer_id
LEFT JOIN xw ON xw.employer_id = i.employer_id
LEFT JOIN tgt ON tgt.employer_id = i.employer_id
LEFT JOIN board ON board.employer_id = i.employer_id;

-- ---------- DIM_OCCUPATION ----------
INSERT OVERWRITE INTO DIM_OCCUPATION
WITH socs AS (
  SELECT STAGING.SOC6(SOC_CODE) AS soc_code, SOC_TITLE AS title, 1 AS prio FROM LCA_DEDUP
  UNION ALL SELECT STAGING.SOC6(SOC_CODE), NULL, 2 FROM STAGING.OFLC_WAGE_RAW
  UNION ALL SELECT soc_code, note, 3 FROM REF_TITLE_SOC_RULE),
-- Most common LCA title, else the most common title from any source; ties go to the smallest title.
t AS (SELECT soc_code, title AS soc_title FROM socs WHERE soc_code IS NOT NULL AND title IS NOT NULL GROUP BY soc_code, title
      QUALIFY ROW_NUMBER() OVER (PARTITION BY soc_code ORDER BY COUNT_IF(prio = 1) DESC, COUNT(*) DESC, title) = 1
      UNION ALL
      SELECT soc_code, NULL FROM socs WHERE soc_code IS NOT NULL GROUP BY 1 HAVING COUNT(title) = 0)
SELECT HASH(soc_code), soc_code, soc_title, LEFT(soc_code, 2),
       CASE LEFT(soc_code, 2)
         WHEN '11' THEN 'Management' WHEN '13' THEN 'Business and Financial Operations'
         WHEN '15' THEN 'Computer and Mathematical' WHEN '17' THEN 'Architecture and Engineering'
         WHEN '19' THEN 'Life, Physical, and Social Science' WHEN '25' THEN 'Educational Instruction and Library'
         WHEN '27' THEN 'Arts, Design, Entertainment, Sports, and Media' WHEN '29' THEN 'Healthcare Practitioners and Technical'
         ELSE 'Other' END
FROM t;

-- ---------- DIM_GEO (city x state) ----------
CREATE OR REPLACE TEMPORARY TABLE US_STATES (code VARCHAR) AS
SELECT VALUE::VARCHAR FROM TABLE(FLATTEN(INPUT => SPLIT(
  'AL,AK,AZ,AR,CA,CO,CT,DE,DC,FL,GA,HI,ID,IL,IN,IA,KS,KY,LA,ME,MD,MA,MI,MN,MS,MO,MT,NE,NV,NH,NJ,NM,NY,NC,ND,OH,OK,OR,PA,RI,SC,SD,TN,TX,UT,VT,VA,WA,WV,WI,WY,PR,GU,VI,MP,AS', ',')));

-- Posting locations: "San Francisco, CA" / "New York, NY; Remote" -> city + state, US only.
CREATE OR REPLACE TEMPORARY TABLE POSTING_GEO AS
SELECT DISTINCT LOCATION_RAW,
       STAGING.CITY_CLEAN(REGEXP_SUBSTR(LOCATION_RAW, '^([^,;|/(]+), ?([A-Z]{2})([^A-Za-z]|$)', 1, 1, 'e', 1)) AS city,
       REGEXP_SUBSTR(LOCATION_RAW, '^([^,;|/(]+), ?([A-Z]{2})([^A-Za-z]|$)', 1, 1, 'e', 2) AS state
FROM STAGING.JOB_POSTING_EVENT
WHERE LOCATION_RAW IS NOT NULL;

INSERT OVERWRITE INTO DIM_GEO
WITH g AS (
  SELECT UPPER(TRIM(WORKSITE_STATE)) AS state, STAGING.CITY_CLEAN(WORKSITE_CITY) AS city,
         INITCAP(TRIM(WORKSITE_COUNTY)) AS county, LEFT(TRIM(WORKSITE_POSTAL_CODE), 5) AS postal
  FROM LCA_DEDUP
  UNION ALL SELECT UPPER(TRIM(STATE)), STAGING.CITY_CLEAN(CITY), NULL, LEFT(TRIM(ZIP), 5) FROM STAGING.USCIS_RAW
  UNION ALL SELECT p.state, p.city, NULL, NULL FROM POSTING_GEO p JOIN US_STATES s ON s.code = p.state)
, gk AS (SELECT state, UPPER(city) AS ucity, city, county, postal FROM g
         WHERE state IS NOT NULL AND state <> '' AND city IS NOT NULL),
-- Most common spelling / county / ZIP per city; ties go to the smallest value (MODE() picked at random).
m AS (
  SELECT state, ucity, attr, val FROM (
    SELECT state, ucity, 'city' AS attr, city AS val FROM gk UNION ALL
    SELECT state, ucity, 'county', county FROM gk UNION ALL
    SELECT state, ucity, 'postal', postal FROM gk)
  WHERE val IS NOT NULL GROUP BY 1, 2, 3, 4
  QUALIFY ROW_NUMBER() OVER (PARTITION BY state, ucity, attr ORDER BY COUNT(*) DESC, val) = 1)
SELECT HASH(state, ucity), MAX(IFF(attr = 'city', val, NULL)), state,
       MAX(IFF(attr = 'county', val, NULL)), MAX(IFF(attr = 'postal', val, NULL)), NULL
FROM m GROUP BY state, ucity;

-- ---------- REF_PREVAILING_WAGE (OFLC wages are hourly) ----------
INSERT OVERWRITE INTO REF_PREVAILING_WAGE
SELECT TRIM(AREA), STAGING.SOC6(SOC_CODE), _FY,
       STAGING.TO_NUM(LEVEL1) * 2080, STAGING.TO_NUM(LEVEL2) * 2080, STAGING.TO_NUM(LEVEL3) * 2080,
       STAGING.TO_NUM(LEVEL4) * 2080, STAGING.TO_NUM(AVERAGE) * 2080
FROM STAGING.OFLC_WAGE_RAW
WHERE STAGING.SOC6(SOC_CODE) IS NOT NULL
QUALIFY ROW_NUMBER() OVER (PARTITION BY TRIM(AREA), STAGING.SOC6(SOC_CODE), _FY ORDER BY _LOADED_AT DESC) = 1;

-- ---------- FACT_LCA ----------
INSERT OVERWRITE INTO FACT_LCA
SELECT l.CASE_NUMBER,
       HASH(b.employer_id),
       IFF(STAGING.SOC6(l.SOC_CODE) IS NULL, NULL, HASH(STAGING.SOC6(l.SOC_CODE))),
       IFF(STAGING.CITY_CLEAN(l.WORKSITE_CITY) IS NULL OR NULLIF(TRIM(l.WORKSITE_STATE), '') IS NULL, NULL,
           HASH(UPPER(TRIM(l.WORKSITE_STATE)), UPPER(STAGING.CITY_CLEAN(l.WORKSITE_CITY)))),
       CASE UPPER(TRIM(l.PW_WAGE_LEVEL)) WHEN 'I' THEN 1 WHEN 'II' THEN 2 WHEN 'III' THEN 3 WHEN 'IV' THEN 4 ELSE 0 END,
       STAGING.DATE_KEY(STAGING.LOOSE_DATE(l.RECEIVED_DATE)),
       STAGING.DATE_KEY(STAGING.LOOSE_DATE(l.DECISION_DATE)),
       STAGING.DATE_KEY(STAGING.LOOSE_DATE(l.ORIGINAL_CERT_DATE)),
       l._FY, l._Q, TRIM(l.CASE_STATUS), TRIM(l.VISA_CLASS), l.JOB_TITLE, l.EMPLOYER_NAME, l.EMPLOYER_FEIN,
       TRIM(l.CASE_STATUS) ILIKE 'Certified%',
       UPPER(TRIM(l.FULL_TIME_POSITION)) IN ('Y', 'YES'),
       COALESCE(STAGING.TO_NUM(l.NEW_EMPLOYMENT), 0) > 0,
       STAGING.TO_NUM(l.TOTAL_WORKER_POSITIONS)::NUMBER,
       STAGING.ANNUALIZE(l.WAGE_RATE_OF_PAY_FROM, l.WAGE_UNIT_OF_PAY),
       STAGING.ANNUALIZE(l.WAGE_RATE_OF_PAY_TO, l.WAGE_UNIT_OF_PAY),
       STAGING.ANNUALIZE(l.PREVAILING_WAGE, l.PW_UNIT_OF_PAY),
       STAGING.ANNUALIZE(l.WAGE_RATE_OF_PAY_FROM, l.WAGE_UNIT_OF_PAY)
         / NULLIF(STAGING.ANNUALIZE(l.PREVAILING_WAGE, l.PW_UNIT_OF_PAY), 0) - 1,
       CASE UPPER(TRIM(l.PW_WAGE_LEVEL)) WHEN 'I' THEN 'I' WHEN 'II' THEN 'II' WHEN 'III' THEN 'III' WHEN 'IV' THEN 'IV' ELSE 'UNKNOWN' END,
       l._SOURCE_FILE, l.N_FILES
FROM LCA_DEDUP l
LEFT JOIN BR_DOL b ON b.raw_name_norm = COALESCE(NULLIF(l.EMPLOYER_NAME_NORM, ''), '(blank name)');

-- ---------- FACT_USCIS_OUTCOME ----------
INSERT OVERWRITE INTO FACT_USCIS_OUTCOME
SELECT HASH(u.RESOLVED_EMPLOYER_ID),
       COALESCE(TRY_TO_NUMBER(u.FISCAL_YEAR), u._FY),
       COALESCE(NULLIF(UPPER(TRIM(u.STATE)), ''), 'UNKNOWN'),
       SUM(COALESCE(STAGING.TO_NUM(u.INITIAL_APPROVALS), 0)),
       SUM(COALESCE(STAGING.TO_NUM(u.INITIAL_DENIALS), 0)),
       SUM(COALESCE(STAGING.TO_NUM(u.CONTINUING_APPROVALS), 0)),
       SUM(COALESCE(STAGING.TO_NUM(u.CONTINUING_DENIALS), 0)),
       LISTAGG(DISTINCT NULLIF(RIGHT(REGEXP_REPLACE(u.TAX_ID, '[^0-9]', ''), 4), ''), ',') WITHIN GROUP (ORDER BY NULLIF(RIGHT(REGEXP_REPLACE(u.TAX_ID, '[^0-9]', ''), 4), '')),
       COUNT(*)
FROM USCIS_EMP u
GROUP BY 1, 2, 3;

-- ---------- FACT_JOB_POSTING_EVENT ----------
INSERT OVERWRITE INTO FACT_JOB_POSTING_EVENT
WITH e AS (
  SELECT * FROM STAGING.JOB_POSTING_EVENT WHERE EVENT_ID IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (PARTITION BY EVENT_ID ORDER BY _LOADED_AT DESC) = 1)
SELECT e.EVENT_ID,
       HASH(bb.employer_id),
       IFF(r.soc_code IS NULL, NULL, HASH(r.soc_code)),
       IFF(s.code IS NULL OR pg.city IS NULL, NULL, HASH(pg.state, UPPER(pg.city))),
       STAGING.DATE_KEY(TRY_TO_TIMESTAMP_TZ(e.POLLED_AT)::DATE),
       LOWER(e.SOURCE), LOWER(e.SLUG), e.JOB_ID, UPPER(e.EVENT_TYPE), e.TITLE, e.LOCATION_RAW,
       TRY_TO_DOUBLE(e.SALARY_MIN), TRY_TO_DOUBLE(e.SALARY_MAX), TRY_TO_BOOLEAN(e.MENTIONS_NO_SPONSORSHIP),
       TRY_TO_TIMESTAMP_TZ(e.UPDATED_AT), TRY_TO_TIMESTAMP_TZ(e.POLLED_AT), 1
FROM e
LEFT JOIN BR_BOARD bb ON bb.platform = LOWER(e.SOURCE) AND bb.slug = LOWER(e.SLUG)
LEFT JOIN POSTING_GEO pg ON pg.LOCATION_RAW = e.LOCATION_RAW
LEFT JOIN US_STATES s ON s.code = pg.state
-- Whole words only (so 'swe' does not match 'Sweden', 'sales' not 'Salesforce', 'asic' not 'Basic');
-- a plural or -ing/-ure ending is allowed ('engineering', 'architecture').
LEFT JOIN REF_TITLE_SOC_RULE r
  ON REGEXP_LIKE(LOWER(e.TITLE), '(.*[^a-z0-9])?(' || r.pattern || ')(s|es|ing|ure)?([^a-z0-9].*)?', 's')
QUALIFY ROW_NUMBER() OVER (PARTITION BY e.EVENT_ID ORDER BY r.priority NULLS LAST, r.soc_code, r.pattern) = 1;

-- ---------- LCA_LOAD_SUMMARY: our counts per quarterly file, in DOL's metric names ----------
-- DOL's Selected Statistics count a "Certified - Withdrawn" case as CERTIFIED when it was certified in the
-- same fiscal year as the withdrawal, and as WITHDRAWN when it was certified in an earlier fiscal year
-- (that certification was already counted last year). Verified: it reproduces DOL's split in all 8 quarters.
CREATE OR REPLACE TEMPORARY TABLE LCA_DOL_STATUS AS
SELECT r._FY AS fy, r._Q AS q, r.CASE_NUMBER, STAGING.TO_NUM(r.TOTAL_WORKER_POSITIONS) AS positions,
       CASE WHEN TRIM(r.CASE_STATUS) = 'Certified' THEN 'certified'
            WHEN TRIM(r.CASE_STATUS) = 'Denied' THEN 'denied'
            WHEN TRIM(r.CASE_STATUS) = 'Withdrawn' THEN 'withdrawn'
            WHEN TRIM(r.CASE_STATUS) = 'Certified - Withdrawn'
              THEN IFF(d.fiscal_year < r._FY, 'withdrawn', 'certified')
            ELSE 'other' END AS dol_status,
       (r._SOURCE_FILE = l._SOURCE_FILE) AS kept_in_fact
FROM STAGING.LCA_RAW r
LEFT JOIN DIM_DATE d ON d.date = STAGING.LOOSE_DATE(r.ORIGINAL_CERT_DATE)
LEFT JOIN LCA_DEDUP l ON l.CASE_NUMBER = r.CASE_NUMBER;

INSERT OVERWRITE INTO LCA_LOAD_SUMMARY
WITH stg AS (
  SELECT fy, q,
         COUNT(*)::NUMBER(38,0) AS determinations,
         COUNT_IF(dol_status = 'certified')::NUMBER(38,0) AS certified,
         COUNT_IF(dol_status = 'denied')::NUMBER(38,0) AS denied,
         COUNT_IF(dol_status = 'withdrawn')::NUMBER(38,0) AS withdrawn,
         SUM(positions)::NUMBER(38,0) AS positions_requested,
         SUM(IFF(dol_status = 'certified', positions, 0))::NUMBER(38,0) AS positions_certified
  FROM LCA_DOL_STATUS GROUP BY 1, 2),
mart AS (   -- same rule, only the rows that survive the cross-quarter dedupe into FACT_LCA
  SELECT fy, q,
         COUNT(*)::NUMBER(38,0) AS determinations,
         COUNT_IF(dol_status = 'certified')::NUMBER(38,0) AS certified,
         COUNT_IF(dol_status = 'denied')::NUMBER(38,0) AS denied,
         COUNT_IF(dol_status = 'withdrawn')::NUMBER(38,0) AS withdrawn,
         SUM(positions)::NUMBER(38,0) AS positions_requested,
         SUM(IFF(dol_status = 'certified', positions, 0))::NUMBER(38,0) AS positions_certified
  FROM LCA_DOL_STATUS WHERE kept_in_fact GROUP BY 1, 2),
s AS (SELECT * FROM stg UNPIVOT (v FOR metric IN (determinations, certified, denied, withdrawn, positions_requested, positions_certified))),
m AS (SELECT * FROM mart UNPIVOT (v FOR metric IN (determinations, certified, denied, withdrawn, positions_requested, positions_certified)))
SELECT s.fy, s.q, LOWER(s.metric), s.v, m.v, f.is_sample
FROM s LEFT JOIN m ON m.fy = s.fy AND m.q = s.q AND m.metric = s.metric
LEFT JOIN (SELECT _FY AS fy, _Q AS q, BOOLOR_AGG(_SOURCE_FILE LIKE 'sample/%') AS is_sample
           FROM STAGING.LCA_RAW GROUP BY 1, 2) f ON f.fy = s.fy AND f.q = s.q;
