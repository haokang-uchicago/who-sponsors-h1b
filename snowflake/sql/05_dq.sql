-- Data quality checks. Each check writes one row to MART.DQ_CHECK_RESULT with status PASS / WARN / FAIL.
-- FAIL = the numbers are wrong (duplicate keys, lost rows, broken joins); WARN = worth explaining.
-- Run through `python snowflake/warehouse.py dq`, which prints the results and exits 1 on any FAIL.

USE SCHEMA WHO_SPONSORS.MART;
SET run_id = (SELECT UUID_STRING());
SET run_at = (SELECT CURRENT_TIMESTAMP()::TIMESTAMP_NTZ);

-- ---------- 1. Row counts: every table must have rows ----------
INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'row_count', 'table_not_empty', t, '> 0', n::VARCHAR, IFF(n > 0, 'PASS', 'FAIL'), NULL
FROM (
  SELECT 'STAGING.LCA_RAW' t, COUNT(*) n FROM STAGING.LCA_RAW UNION ALL
  SELECT 'STAGING.USCIS_RAW', COUNT(*) FROM STAGING.USCIS_RAW UNION ALL
  SELECT 'STAGING.JOB_POSTING_EVENT', COUNT(*) FROM STAGING.JOB_POSTING_EVENT UNION ALL
  SELECT 'DIM_DATE', COUNT(*) FROM DIM_DATE UNION ALL
  SELECT 'DIM_EMPLOYER', COUNT(*) FROM DIM_EMPLOYER UNION ALL
  SELECT 'DIM_OCCUPATION', COUNT(*) FROM DIM_OCCUPATION UNION ALL
  SELECT 'DIM_GEO', COUNT(*) FROM DIM_GEO UNION ALL
  SELECT 'DIM_WAGE_LEVEL', COUNT(*) FROM DIM_WAGE_LEVEL UNION ALL
  SELECT 'FACT_LCA', COUNT(*) FROM FACT_LCA UNION ALL
  SELECT 'FACT_USCIS_OUTCOME', COUNT(*) FROM FACT_USCIS_OUTCOME UNION ALL
  SELECT 'FACT_JOB_POSTING_EVENT', COUNT(*) FROM FACT_JOB_POSTING_EVENT UNION ALL
  SELECT 'V_EMPLOYER_SPONSOR_PROFILE', COUNT(*) FROM V_EMPLOYER_SPONSOR_PROFILE UNION ALL
  SELECT 'V_OPEN_ROLES_WITH_HISTORY', COUNT(*) FROM V_OPEN_ROLES_WITH_HISTORY UNION ALL
  SELECT 'V_DQ_RECONCILIATION', COUNT(*) FROM V_DQ_RECONCILIATION);

-- ---------- 2. Primary-key / natural-key duplicates ----------
INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'duplicates', 'no_duplicate_keys', t, '0', d::VARCHAR, IFF(d = 0, 'PASS', 'FAIL'),
       'rows minus distinct key values'
FROM (
  SELECT 'FACT_LCA(case_number)' t, COUNT(*) - COUNT(DISTINCT case_number) d FROM FACT_LCA UNION ALL
  SELECT 'FACT_USCIS_OUTCOME(employer_key,fiscal_year,state)',
         COUNT(*) - COUNT(DISTINCT employer_key, fiscal_year, state) FROM FACT_USCIS_OUTCOME UNION ALL
  SELECT 'FACT_JOB_POSTING_EVENT(event_id)', COUNT(*) - COUNT(DISTINCT event_id) FROM FACT_JOB_POSTING_EVENT UNION ALL
  SELECT 'DIM_EMPLOYER(employer_key)', COUNT(*) - COUNT(DISTINCT employer_key) FROM DIM_EMPLOYER UNION ALL
  SELECT 'DIM_EMPLOYER(employer_id)', COUNT(*) - COUNT(DISTINCT employer_id) FROM DIM_EMPLOYER UNION ALL
  SELECT 'DIM_OCCUPATION(soc_code)', COUNT(*) - COUNT(DISTINCT soc_code) FROM DIM_OCCUPATION UNION ALL
  SELECT 'DIM_GEO(geo_key)', COUNT(*) - COUNT(DISTINCT geo_key) FROM DIM_GEO UNION ALL
  SELECT 'DIM_DATE(date_key)', COUNT(*) - COUNT(DISTINCT date_key) FROM DIM_DATE UNION ALL
  SELECT 'BRIDGE_EMPLOYER_ALIAS(source_system,raw_name_norm)',
         COUNT(*) - COUNT(DISTINCT source_system, raw_name_norm) FROM BRIDGE_EMPLOYER_ALIAS UNION ALL
  SELECT 'V_EMPLOYER_SPONSOR_PROFILE(employer_key)', COUNT(*) - COUNT(DISTINCT employer_key) FROM V_EMPLOYER_SPONSOR_PROFILE UNION ALL
  SELECT 'V_OPEN_ROLES_WITH_HISTORY(source,slug,job_id)',
         COUNT(*) - COUNT(DISTINCT source, slug, job_id) FROM V_OPEN_ROLES_WITH_HISTORY);

-- ---------- 3. Nulls in required columns (FAIL above the threshold) ----------
INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'nulls', 'null_share', c, '<= ' || thr::VARCHAR || '%',
       ROUND(100 * nulls / NULLIF(n, 0), 3)::VARCHAR || '% (' || nulls::VARCHAR || ' rows)',
       IFF(100 * nulls / NULLIF(n, 0) <= thr, 'PASS', sev), NULL
FROM (
  SELECT 'FACT_LCA.employer_key' c, COUNT_IF(employer_key IS NULL) nulls, COUNT(*) n, 0 thr, 'FAIL' sev FROM FACT_LCA UNION ALL
  SELECT 'FACT_LCA.case_status', COUNT_IF(case_status IS NULL), COUNT(*), 0, 'FAIL' FROM FACT_LCA UNION ALL
  SELECT 'FACT_LCA.decision_date_key', COUNT_IF(decision_date_key IS NULL), COUNT(*), 0.1, 'FAIL' FROM FACT_LCA UNION ALL
  SELECT 'FACT_LCA.received_date_key', COUNT_IF(received_date_key IS NULL), COUNT(*), 0.1, 'WARN' FROM FACT_LCA UNION ALL
  SELECT 'FACT_LCA.occupation_key', COUNT_IF(occupation_key IS NULL), COUNT(*), 1, 'WARN' FROM FACT_LCA UNION ALL
  SELECT 'FACT_LCA.geo_key', COUNT_IF(geo_key IS NULL), COUNT(*), 1, 'WARN' FROM FACT_LCA UNION ALL
  SELECT 'FACT_LCA.offered_wage_annual (certified H-1B)', COUNT_IF(offered_wage_annual IS NULL), COUNT(*), 1, 'WARN'
    FROM FACT_LCA WHERE visa_class = 'H-1B' AND is_certified UNION ALL
  SELECT 'FACT_LCA.wage_level = UNKNOWN (certified H-1B)', COUNT_IF(wage_level = 'UNKNOWN'), COUNT(*), 15, 'WARN'
    FROM FACT_LCA WHERE visa_class = 'H-1B' AND is_certified UNION ALL
  SELECT 'FACT_USCIS_OUTCOME.employer_key', COUNT_IF(employer_key IS NULL), COUNT(*), 0, 'FAIL' FROM FACT_USCIS_OUTCOME UNION ALL
  SELECT 'FACT_JOB_POSTING_EVENT.employer_key', COUNT_IF(employer_key IS NULL), COUNT(*), 0, 'WARN' FROM FACT_JOB_POSTING_EVENT UNION ALL
  SELECT 'FACT_JOB_POSTING_EVENT.polled_at', COUNT_IF(polled_at IS NULL), COUNT(*), 0, 'FAIL' FROM FACT_JOB_POSTING_EVENT UNION ALL
  SELECT 'FACT_JOB_POSTING_EVENT.occupation_key (title -> SOC)', COUNT_IF(occupation_key IS NULL), COUNT(*), 40, 'WARN'
    FROM FACT_JOB_POSTING_EVENT);

-- ---------- 4. Orphan foreign keys (a fact row whose key is not in the dimension) ----------
INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'referential', 'no_orphan_keys', c, '0', n::VARCHAR, IFF(n = 0, 'PASS', 'FAIL'), NULL
FROM (
  SELECT 'FACT_LCA.employer_key -> DIM_EMPLOYER' c, COUNT(*) n FROM FACT_LCA f
    WHERE f.employer_key IS NOT NULL AND NOT EXISTS (SELECT 1 FROM DIM_EMPLOYER d WHERE d.employer_key = f.employer_key) UNION ALL
  SELECT 'FACT_LCA.occupation_key -> DIM_OCCUPATION', COUNT(*) FROM FACT_LCA f
    WHERE f.occupation_key IS NOT NULL AND NOT EXISTS (SELECT 1 FROM DIM_OCCUPATION d WHERE d.occupation_key = f.occupation_key) UNION ALL
  SELECT 'FACT_LCA.geo_key -> DIM_GEO', COUNT(*) FROM FACT_LCA f
    WHERE f.geo_key IS NOT NULL AND NOT EXISTS (SELECT 1 FROM DIM_GEO d WHERE d.geo_key = f.geo_key) UNION ALL
  SELECT 'FACT_LCA.decision_date_key -> DIM_DATE', COUNT(*) FROM FACT_LCA f
    WHERE f.decision_date_key IS NOT NULL AND NOT EXISTS (SELECT 1 FROM DIM_DATE d WHERE d.date_key = f.decision_date_key) UNION ALL
  SELECT 'FACT_LCA.received_date_key -> DIM_DATE', COUNT(*) FROM FACT_LCA f
    WHERE f.received_date_key IS NOT NULL AND NOT EXISTS (SELECT 1 FROM DIM_DATE d WHERE d.date_key = f.received_date_key) UNION ALL
  SELECT 'FACT_USCIS_OUTCOME.employer_key -> DIM_EMPLOYER', COUNT(*) FROM FACT_USCIS_OUTCOME f
    WHERE NOT EXISTS (SELECT 1 FROM DIM_EMPLOYER d WHERE d.employer_key = f.employer_key) UNION ALL
  SELECT 'FACT_JOB_POSTING_EVENT.employer_key -> DIM_EMPLOYER', COUNT(*) FROM FACT_JOB_POSTING_EVENT f
    WHERE f.employer_key IS NOT NULL AND NOT EXISTS (SELECT 1 FROM DIM_EMPLOYER d WHERE d.employer_key = f.employer_key) UNION ALL
  SELECT 'FACT_JOB_POSTING_EVENT.event_date_key -> DIM_DATE', COUNT(*) FROM FACT_JOB_POSTING_EVENT f
    WHERE f.event_date_key IS NOT NULL AND NOT EXISTS (SELECT 1 FROM DIM_DATE d WHERE d.date_key = f.event_date_key));

-- ---------- 5. Year distribution: LCA cases per fiscal year, and decision dates inside their file's quarter ----------
INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'distribution', 'lca_cases_per_fiscal_year', 'FACT_LCA FY' || fiscal_year::VARCHAR,
       'between 2020 and 2027', COUNT(*)::VARCHAR, IFF(fiscal_year BETWEEN 2020 AND 2027, 'PASS', 'FAIL'), NULL
FROM FACT_LCA GROUP BY fiscal_year;

INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'distribution', 'decision_date_in_file_quarter', 'FACT_LCA',
       '<= 0.1% outside', ROUND(100 * bad / NULLIF(n, 0), 3)::VARCHAR || '% (' || bad::VARCHAR || ' rows)',
       IFF(100 * bad / NULLIF(n, 0) <= 0.1, 'PASS', 'WARN'),
       'decision date fiscal year/quarter differs from the quarterly file the row came from'
FROM (SELECT COUNT(*) n,
             COUNT_IF(d.fiscal_year <> f.fiscal_year OR d.fiscal_quarter <> f.fiscal_quarter) bad
      FROM FACT_LCA f JOIN DIM_DATE d ON d.date_key = f.decision_date_key);

-- ---------- 6. Wage sanity (certified H-1B) ----------
INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'wage', c, 'FACT_LCA (certified H-1B)', e, n::VARCHAR, IFF(ok, 'PASS', 'WARN'), detail
FROM (
  SELECT 'offered_below_prevailing' c, '<= 0.5% of rows' e,
         COUNT_IF(offered_wage_annual < prevailing_wage_annual * 0.995) n,
         COUNT_IF(offered_wage_annual < prevailing_wage_annual * 0.995) <= 0.005 * COUNT(*) ok,
         'LCAs must pay at least the prevailing wage; small gaps are unit typos' detail
  FROM FACT_LCA WHERE visa_class = 'H-1B' AND is_certified UNION ALL
  SELECT 'offered_wage_over_1m', '<= 0.5% of rows', COUNT_IF(offered_wage_annual > 1e6),
         COUNT_IF(offered_wage_annual > 1e6) <= 0.005 * COUNT(*),
         'usually an hourly wage entered with WAGE_UNIT_OF_PAY = Year or the reverse'
  FROM FACT_LCA WHERE visa_class = 'H-1B' AND is_certified UNION ALL
  SELECT 'offered_wage_under_30k', '<= 0.5% of rows', COUNT_IF(offered_wage_annual < 30000),
         COUNT_IF(offered_wage_annual < 30000) <= 0.005 * COUNT(*), 'part-time or unit errors'
  FROM FACT_LCA WHERE visa_class = 'H-1B' AND is_certified);

-- ---------- 7. Reconciliation ----------
-- 7a. Every row in each source file landed in STAGING (loader's own count vs the table).
-- One check per file, except the streaming output: it writes a small parquet file per micro-batch
-- (hundreds and growing), so all silver/job_posting_event/ files form one check. Any file that does
-- not match still fails it and is named in DETAIL.
INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'reconciliation', 'source_file_rows_landed', obj,
       SUM(source_rows)::VARCHAR, SUM(landed)::VARCHAR, IFF(COUNT_IF(source_rows <> landed) = 0, 'PASS', 'FAIL'),
       NULLIF(ARRAY_TO_STRING(ARRAY_CONSTRUCT_COMPACT(
         IFF(COUNT(*) > 1, COUNT(*) || ' files', NULL),
         IFF(COUNT_IF(source_rows <> landed) > 0,
             'not matching: ' || LISTAGG(IFF(source_rows <> landed, source_file, NULL), ', '), NULL),
         IFF(COUNT(missing) > 0, 'missing columns: ' || LISTAGG(DISTINCT missing, ', '), NULL)), '; '), '')
FROM (
SELECT a.SOURCE_FILE source_file, a.SOURCE_ROWS source_rows, COALESCE(s.n, 0) landed, NULLIF(a.MISSING_COLUMNS, '') missing,
       IFF(STARTSWITH(a.SOURCE_FILE, 'silver/job_posting_event/'), 'silver/job_posting_event/ (all files)', a.SOURCE_FILE) obj
FROM (SELECT * FROM STAGING.LOAD_AUDIT QUALIFY ROW_NUMBER() OVER (PARTITION BY SOURCE_FILE ORDER BY LOADED_AT DESC) = 1) a
LEFT JOIN (
  SELECT _SOURCE_FILE f, COUNT(*) n FROM STAGING.LCA_RAW GROUP BY 1 UNION ALL
  SELECT _SOURCE_FILE, COUNT(*) FROM STAGING.USCIS_RAW GROUP BY 1 UNION ALL
  SELECT _SOURCE_FILE, COUNT(*) FROM STAGING.OFLC_WAGE_RAW GROUP BY 1 UNION ALL
  SELECT _SOURCE_FILE, COUNT(*) FROM STAGING.JOB_POSTING_EVENT GROUP BY 1 UNION ALL
  SELECT _SOURCE_FILE, COUNT(*) FROM STAGING.TARGET_EMPLOYERS GROUP BY 1 UNION ALL
  SELECT _SOURCE_FILE, COUNT(*) FROM STAGING.EMPLOYER_CROSSWALK GROUP BY 1 UNION ALL
  SELECT _SOURCE_FILE, COUNT(*) FROM STAGING.DOL_SELECTED_STATISTICS GROUP BY 1) s ON s.f = a.SOURCE_FILE
) GROUP BY obj;

-- 7b. STAGING -> FACT_LCA: every distinct case number survives the dedupe.
INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'reconciliation', 'distinct_cases_staging_vs_fact', 'FACT_LCA',
       s.n::VARCHAR, f.n::VARCHAR, IFF(s.n = f.n, 'PASS', 'FAIL'),
       (s.n_rows - s.n)::VARCHAR || ' staging rows were repeats of a case seen in another quarterly file'
FROM (SELECT COUNT(DISTINCT CASE_NUMBER) n, COUNT(*) n_rows FROM STAGING.LCA_RAW WHERE NULLIF(TRIM(CASE_NUMBER), '') IS NOT NULL) s,
     (SELECT COUNT(*) n FROM FACT_LCA) f;

-- 7c. USCIS: approvals in STAGING = approvals in the fact (no rows lost in the employer join).
INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'reconciliation', 'uscis_initial_approvals_staging_vs_fact', 'FACT_USCIS_OUTCOME',
       s.n::VARCHAR, f.n::VARCHAR, IFF(s.n = f.n, 'PASS', 'FAIL'), NULL
FROM (SELECT COALESCE(SUM(STAGING.TO_NUM(INITIAL_APPROVALS)), 0) n FROM STAGING.USCIS_RAW) s,
     (SELECT COALESCE(SUM(initial_approvals), 0) n FROM FACT_USCIS_OUTCOME) f;

-- 7d. Our quarterly files vs DOL Selected Statistics (detail in V_DQ_RECONCILIATION).
INSERT INTO DQ_CHECK_RESULT
SELECT $run_id, $run_at, 'reconciliation', 'dol_selected_statistics',
       'FY' || fiscal_year::VARCHAR || IFF(fiscal_quarter = 0, ' full year', ' Q' || fiscal_quarter::VARCHAR) || ' ' || metric,
       dol_published::VARCHAR, staging_value::VARCHAR,
       CASE status WHEN 'MATCH' THEN 'PASS' WHEN 'WITHIN_2PCT' THEN 'WARN' ELSE 'FAIL' END,
       'diff ' || diff_staging_vs_dol::VARCHAR || ' (' || pct_diff_staging_vs_dol::VARCHAR || '%)'
FROM V_DQ_RECONCILIATION
WHERE status NOT IN ('NOT_LOADED', 'PARTIAL_YEAR', 'SAMPLE_DATA') AND metric IN ('determinations', 'certified', 'denied', 'withdrawn');

-- Return this run's results to the caller.
SELECT check_group, check_name, object_name, expected, actual, status, detail
FROM DQ_CHECK_RESULT WHERE run_id = $run_id
ORDER BY IFF(status = 'FAIL', 0, IFF(status = 'WARN', 1, 2)), check_group, object_name;
