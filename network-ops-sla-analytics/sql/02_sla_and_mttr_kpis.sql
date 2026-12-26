-- =============================================================================
-- 02_sla_and_mttr_kpis.sql
-- Purpose : Core executive KPIs — SLA compliance, MTTR (Mean, Median, P90 via
--           window functions), auto-close lag audit, and monthly volume trend.
-- Engine  : SQLite 3 (uses ROW_NUMBER() since SQLite lacks PERCENTILE_CONT)
-- =============================================================================

-- Q1: Executive SLA Summary (all closed incidents)
SELECT
    COUNT(*) AS total_closed_incidents,
    SUM(made_sla) AS sla_met_count,
    SUM(is_sla_breached) AS sla_breached_count,
    ROUND(AVG(made_sla) * 100.0, 2) AS sla_met_pct,
    ROUND(AVG(is_sla_breached) * 100.0, 2) AS sla_breach_pct,
    SUM(is_reopened) AS reopened_incidents,
    ROUND(AVG(reassignment_count), 2) AS avg_reassignments
FROM incidents;

-- Q2: SLA Breach Rate & MTTR (Mean, Median, P90) by Priority
-- Note: MTTR uses resolved_at - opened_at on valid rows only (excludes 1,556 NULL resolved_at).
WITH sla_by_priority AS (
    SELECT
        priority_rank,
        priority,
        COUNT(*) AS total_incidents,
        SUM(is_sla_breached) AS breached_incidents,
        ROUND(AVG(is_sla_breached) * 100.0, 2) AS sla_breach_pct
    FROM incidents
    GROUP BY priority_rank, priority
),
ranked_mttr AS (
    SELECT
        priority_rank,
        resolution_hours,
        ROW_NUMBER() OVER (PARTITION BY priority_rank ORDER BY resolution_hours) AS rn,
        COUNT(*) OVER (PARTITION BY priority_rank) AS n_valid
    FROM incidents
    WHERE has_valid_resolution_time = 1
),
mttr_by_priority AS (
    SELECT
        priority_rank,
        MAX(n_valid) AS valid_mttr_n,
        ROUND(AVG(resolution_hours), 2) AS mean_mttr_hrs,
        ROUND(AVG(CASE WHEN rn IN ((n_valid + 1) / 2, (n_valid + 2) / 2) THEN resolution_hours END), 2) AS median_mttr_hrs,
        ROUND(MAX(CASE WHEN rn = CAST(ROUND(0.90 * n_valid) AS INT) THEN resolution_hours END), 2) AS p90_mttr_hrs
    FROM ranked_mttr
    GROUP BY priority_rank
)
SELECT
    s.priority,
    s.total_incidents,
    s.breached_incidents,
    s.sla_breach_pct,
    m.valid_mttr_n,
    m.mean_mttr_hrs,
    m.median_mttr_hrs,
    m.p90_mttr_hrs
FROM sla_by_priority s
LEFT JOIN mttr_by_priority m ON s.priority_rank = m.priority_rank
ORDER BY s.priority_rank;

-- Q3: Auto-Close Lag Check (closed_at - resolved_at) using julianday()
-- Confirms the ~120-hour (5-day) auto-close buffer so analysts never confuse closed_at with resolution.
WITH ranked_lag AS (
    SELECT
        ROUND((julianday(closed_at) - julianday(resolved_at)) * 24.0, 2) AS lag_hrs,
        ROW_NUMBER() OVER (ORDER BY (julianday(closed_at) - julianday(resolved_at))) AS rn,
        COUNT(*) OVER () AS total_n
    FROM incidents
    WHERE has_valid_resolution_time = 1
)
SELECT
    MAX(total_n) AS valid_n,
    ROUND(MIN(lag_hrs), 2) AS min_lag_hrs,
    ROUND(MAX(CASE WHEN rn = CAST(ROUND(0.25 * total_n) AS INT) THEN lag_hrs END), 2) AS p25_lag_hrs,
    ROUND(AVG(CASE WHEN rn IN ((total_n + 1) / 2, (total_n + 2) / 2) THEN lag_hrs END), 2) AS median_lag_hrs,
    ROUND(MAX(CASE WHEN rn = CAST(ROUND(0.75 * total_n) AS INT) THEN lag_hrs END), 2) AS p75_lag_hrs,
    ROUND(AVG(lag_hrs), 2) AS mean_lag_hrs
FROM ranked_lag;

-- Q4: Monthly Incident Volume & SLA Breach Rate (highlighting core sampling window)
SELECT
    opened_month,
    CASE WHEN in_core_window = 1 THEN 'Core (Mar-May 2016)' ELSE 'Sparse Tail' END AS window_flag,
    COUNT(*) AS incidents_opened,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_total_volume,
    ROUND(AVG(is_sla_breached) * 100.0, 2) AS sla_breach_pct
FROM incidents
GROUP BY opened_month, in_core_window
ORDER BY opened_month;
