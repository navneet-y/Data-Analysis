-- =============================================================================
-- 01_data_quality_and_grain.sql
-- Purpose : Verify database row counts, event-vs-incident grain, data quality
--           checks, and reproduce the +30.1 pp SLA "grain trap" directly in SQL.
-- Engine  : SQLite 3
-- =============================================================================

-- Q1: Row count & unique incident check across both tables
SELECT
    'events' AS table_name,
    COUNT(*) AS total_rows,
    COUNT(DISTINCT number) AS unique_incidents,
    ROUND(1.0 * COUNT(*) / NULLIF(COUNT(DISTINCT number), 0), 2) AS avg_rows_per_incident
FROM events
UNION ALL
SELECT
    'incidents' AS table_name,
    COUNT(*) AS total_rows,
    COUNT(DISTINCT number) AS unique_incidents,
    ROUND(1.0 * COUNT(*) / NULLIF(COUNT(DISTINCT number), 0), 2) AS avg_rows_per_incident
FROM incidents;

-- Q2: The SLA Grain Trap — naive event log vs. deduplicated Closed incidents
-- Note: made_sla starts True and flips False at closure in 9,114 incidents.
SELECT
    'Naive Event Log (events table)' AS grain,
    COUNT(*) AS row_count,
    ROUND(AVG(made_sla) * 100.0, 2) AS sla_met_pct,
    ROUND((1.0 - AVG(made_sla)) * 100.0, 2) AS sla_breach_pct
FROM events
UNION ALL
SELECT
    'Closed Incident Snapshot (incidents table)' AS grain,
    COUNT(*) AS row_count,
    ROUND(AVG(made_sla) * 100.0, 2) AS sla_met_pct,
    ROUND(AVG(is_sla_breached) * 100.0, 2) AS sla_breach_pct
FROM incidents;

-- Q3: Verify corrupted incident_state='-100' was removed cleanly during ETL
SELECT
    COUNT(*) AS remaining_corrupted_state_rows
FROM events
WHERE incident_state = '-100';

-- Q4: Audit missing resolved_at at closure (confirm 0 Critical/High impacted)
SELECT
    priority,
    COUNT(*) AS total_closed,
    SUM(CASE WHEN has_valid_resolution_time = 0 THEN 1 ELSE 0 END) AS missing_resolved_at,
    ROUND(
        100.0 * SUM(CASE WHEN has_valid_resolution_time = 0 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0),
        2
    ) AS missing_pct,
    SUM(CASE WHEN has_valid_resolution_time = 0 AND made_sla = 1 THEN 1 ELSE 0 END) AS missing_but_met_sla
FROM incidents
GROUP BY priority, priority_rank
ORDER BY priority_rank;
