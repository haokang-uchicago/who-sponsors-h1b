-- Serving views read by the Streamlit app and the MCP server (WHO_SPONSORS_RO can SELECT them).
-- Keep column names stable: app/ and mcp_server/ depend on them. Column reference: snowflake/README.md.
-- "Sponsorship history" everywhere = certified H-1B LCAs (visa_class 'H-1B', Certified or Certified - Withdrawn).

USE SCHEMA WHO_SPONSORS.MART;

-- 1. One row per employer.
CREATE OR REPLACE VIEW V_EMPLOYER_SPONSOR_PROFILE AS
WITH h1b AS (
  SELECT f.*, w.lottery_entries, o.soc_code, o.soc_title
  FROM FACT_LCA f
  JOIN DIM_WAGE_LEVEL w ON w.wage_level_key = f.wage_level_key
  LEFT JOIN DIM_OCCUPATION o ON o.occupation_key = f.occupation_key
  WHERE f.visa_class = 'H-1B' AND f.is_certified),
agg AS (
  SELECT employer_key,
         COUNT(*)                                        AS lca_certified_total,
         COUNT_IF(is_new_employment)                     AS lca_new_employment,
         MIN(fiscal_year)                                AS lca_fy_min,
         MAX(fiscal_year)                                AS lca_fy_max,
         MEDIAN(offered_wage_annual)                     AS median_offered_wage,
         MEDIAN(prevailing_wage_annual)                  AS median_prevailing_wage,
         AVG(IFF(wage_level = 'I', 1, 0))                AS share_level_i,
         AVG(IFF(wage_level = 'II', 1, 0))               AS share_level_ii,
         AVG(IFF(wage_level = 'III', 1, 0))              AS share_level_iii,
         AVG(IFF(wage_level = 'IV', 1, 0))               AS share_level_iv,
         AVG(IFF(wage_level = 'UNKNOWN', 1, 0))          AS share_level_unknown,
         AVG(lottery_entries)                            AS avg_lottery_entries   -- over known levels only
  FROM h1b GROUP BY 1),
by_fy AS (
  SELECT employer_key, OBJECT_AGG(fiscal_year::VARCHAR, n::VARIANT) AS lca_by_fy
  FROM (SELECT employer_key, fiscal_year, COUNT(*) AS n FROM h1b GROUP BY 1, 2) GROUP BY 1),
top_soc AS (
  SELECT employer_key,
         ARRAY_AGG(OBJECT_CONSTRUCT('soc_code', soc_code, 'soc_title', soc_title, 'lca_count', n))
           WITHIN GROUP (ORDER BY n DESC, soc_code) AS top_soc_codes
  FROM (SELECT employer_key, soc_code, ANY_VALUE(soc_title) AS soc_title, COUNT(*) AS n
        FROM h1b WHERE soc_code IS NOT NULL GROUP BY 1, 2
        QUALIFY ROW_NUMBER() OVER (PARTITION BY employer_key ORDER BY COUNT(*) DESC, soc_code) <= 3)
  GROUP BY 1),
uscis AS (
  SELECT employer_key,
         SUM(initial_approvals) AS uscis_initial_approvals, SUM(initial_denials) AS uscis_initial_denials,
         SUM(continuing_approvals) AS uscis_continuing_approvals, SUM(continuing_denials) AS uscis_continuing_denials,
         MIN(fiscal_year) AS uscis_fy_min, MAX(fiscal_year) AS uscis_fy_max
  FROM FACT_USCIS_OUTCOME GROUP BY 1)
SELECT e.employer_key, e.employer_id, e.name AS employer_name, e.naics, e.hq_state, e.platform, e.slug,
       e.platform IS NOT NULL                              AS has_job_board,
       COALESCE(a.lca_certified_total, 0)                  AS lca_certified_total,
       COALESCE(a.lca_new_employment, 0)                   AS lca_new_employment,
       b.lca_by_fy, a.lca_fy_min, a.lca_fy_max, t.top_soc_codes,
       a.median_offered_wage, a.median_prevailing_wage,
       a.share_level_i, a.share_level_ii, a.share_level_iii, a.share_level_iv, a.share_level_unknown,
       a.avg_lottery_entries,
       u.uscis_initial_approvals, u.uscis_initial_denials, u.uscis_continuing_approvals, u.uscis_continuing_denials,
       u.uscis_initial_approvals / NULLIF(u.uscis_initial_approvals + u.uscis_initial_denials, 0) AS initial_approval_rate,
       u.uscis_fy_min, u.uscis_fy_max
FROM DIM_EMPLOYER e
LEFT JOIN agg a     ON a.employer_key = e.employer_key
LEFT JOIN by_fy b   ON b.employer_key = e.employer_key
LEFT JOIN top_soc t ON t.employer_key = e.employer_key
LEFT JOIN uscis u   ON u.employer_key = e.employer_key
WHERE a.employer_key IS NOT NULL OR u.employer_key IS NOT NULL OR e.platform IS NOT NULL;

-- 2. One row per currently open posting, with its employer's sponsorship history for the same SOC.
--    Open = the latest event for (source, slug, job_id) is not CLOSED.
CREATE OR REPLACE VIEW V_OPEN_ROLES_WITH_HISTORY AS
WITH latest AS (
  SELECT * FROM FACT_JOB_POSTING_EVENT
  QUALIFY ROW_NUMBER() OVER (PARTITION BY source, slug, job_id
                             ORDER BY polled_at DESC, IFF(event_type = 'CLOSED', 0, 1)) = 1),
first_seen AS (
  SELECT source, slug, job_id, MIN(polled_at) AS first_seen_at FROM FACT_JOB_POSTING_EVENT GROUP BY 1, 2, 3),
h1b AS (
  SELECT f.employer_key, f.occupation_key, g.state, f.offered_wage_annual, f.wage_level
  FROM FACT_LCA f LEFT JOIN DIM_GEO g ON g.geo_key = f.geo_key
  WHERE f.visa_class = 'H-1B' AND f.is_certified),
emp AS (SELECT employer_key, COUNT(*) AS n FROM h1b GROUP BY 1),
emp_soc AS (
  SELECT employer_key, occupation_key, COUNT(*) AS n, MEDIAN(offered_wage_annual) AS median_wage,
         AVG(IFF(wage_level IN ('III', 'IV'), 1, 0)) AS share_level_3_4
  FROM h1b GROUP BY 1, 2),
emp_soc_state AS (SELECT employer_key, occupation_key, state, COUNT(*) AS n FROM h1b GROUP BY 1, 2, 3)
SELECT l.source, l.slug, l.job_id, l.title, l.location_raw, g.city AS posting_city, g.state AS posting_state,
       l.salary_min, l.salary_max, l.mentions_no_sponsorship,
       fs.first_seen_at, l.polled_at AS last_event_at, l.event_type AS last_event_type,
       e.employer_key, e.employer_id, e.name AS employer_name,
       o.soc_code AS mapped_soc_code, o.soc_title AS mapped_soc_title,
       COALESCE(emp.n, 0)                AS employer_lca_total,
       COALESCE(es.n, 0)                 AS employer_lca_same_soc,
       COALESCE(ess.n, 0)                AS employer_lca_same_soc_state,
       es.median_wage                    AS median_wage_same_soc,
       es.share_level_3_4                AS share_level_3_4_same_soc,
       p.initial_approval_rate,
       CASE WHEN l.mentions_no_sponsorship THEN 'SAYS_NO_SPONSORSHIP'
            WHEN COALESCE(es.n, 0) >= 10 THEN 'STRONG'
            WHEN COALESCE(es.n, 0) > 0 OR COALESCE(emp.n, 0) >= 10 THEN 'SOME'
            WHEN COALESCE(emp.n, 0) > 0 THEN 'WEAK'
            ELSE 'NONE' END              AS sponsorship_signal
FROM latest l
JOIN first_seen fs ON fs.source = l.source AND fs.slug = l.slug AND fs.job_id = l.job_id
LEFT JOIN DIM_EMPLOYER e   ON e.employer_key = l.employer_key
LEFT JOIN DIM_OCCUPATION o ON o.occupation_key = l.occupation_key
LEFT JOIN DIM_GEO g        ON g.geo_key = l.geo_key
LEFT JOIN emp              ON emp.employer_key = l.employer_key
LEFT JOIN emp_soc es       ON es.employer_key = l.employer_key AND es.occupation_key = l.occupation_key
LEFT JOIN emp_soc_state ess ON ess.employer_key = l.employer_key AND ess.occupation_key = l.occupation_key
                           AND ess.state = g.state
LEFT JOIN V_EMPLOYER_SPONSOR_PROFILE p ON p.employer_key = l.employer_key
WHERE l.event_type <> 'CLOSED';

-- 3. Our LCA totals vs DOL's published Selected Statistics, per fiscal year / quarter / metric.
--    fiscal_quarter 0 = full year. staging = rows in the quarterly files as loaded;
--    mart = FACT_LCA after removing cases that appear in more than one quarterly file.
CREATE OR REPLACE VIEW V_DQ_RECONCILIATION AS
WITH ours AS (
  SELECT fiscal_year, fiscal_quarter, metric, staging_value, mart_value, is_sample FROM LCA_LOAD_SUMMARY
  UNION ALL
  SELECT fiscal_year, 0, metric, SUM(staging_value), SUM(mart_value), BOOLOR_AGG(is_sample)
  FROM LCA_LOAD_SUMMARY GROUP BY 1, 3),
quarters AS (SELECT fiscal_year, COUNT(DISTINCT fiscal_quarter) AS n_q FROM LCA_LOAD_SUMMARY GROUP BY 1)
SELECT r.fiscal_year, r.fiscal_quarter, r.metric,
       r.value                                   AS dol_published,
       o.staging_value, o.mart_value,
       o.staging_value - r.value                 AS diff_staging_vs_dol,
       ROUND(100 * (o.staging_value - r.value) / NULLIF(r.value, 0), 3) AS pct_diff_staging_vs_dol,
       o.mart_value - o.staging_value            AS removed_as_cross_quarter_duplicates,
       CASE WHEN o.staging_value IS NULL THEN 'NOT_LOADED'
            WHEN o.is_sample THEN 'SAMPLE_DATA'
            WHEN r.fiscal_quarter = 0 AND q.n_q < 4 THEN 'PARTIAL_YEAR'
            WHEN o.staging_value = r.value THEN 'MATCH'
            WHEN ABS(o.staging_value - r.value) <= 0.02 * r.value THEN 'WITHIN_2PCT'
            ELSE 'MISMATCH' END                  AS status,
       r.source_url
FROM REF_DOL_SELECTED_STATISTICS r
LEFT JOIN ours o ON o.fiscal_year = r.fiscal_year AND o.fiscal_quarter = r.fiscal_quarter AND o.metric = r.metric
LEFT JOIN quarters q ON q.fiscal_year = r.fiscal_year
WHERE r.metric <> 'received';   -- "received" counts filings by receipt date; disclosure files are by decision

-- Latest DQ run, for the app's data-quality page.
CREATE OR REPLACE VIEW V_DQ_CHECKS_LATEST AS
SELECT * FROM DQ_CHECK_RESULT
WHERE run_id = (SELECT run_id FROM DQ_CHECK_RESULT ORDER BY run_at DESC LIMIT 1);
