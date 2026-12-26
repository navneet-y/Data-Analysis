-- =============================================================================
-- 03_operational_drivers_and_window_fns.sql
-- Purpose : Analyze root operational friction (reassignments, reopens), team
--           workload Pareto share, and time spent per state via SQL LEAD().
-- Engine  : SQLite 3
-- =============================================================================

-- Q1: SLA Breach Rate by Reassignment Count Bucket
SELECT
    reassignment_bucket,
    COUNT(*) AS total_incidents,
    SUM(is_sla_breached) AS breached_incidents,
    ROUND(AVG(is_sla_breached) * 100.0, 2) AS sla_breach_pct,
    ROUND(AVG(CASE WHEN has_valid_resolution_time = 1 THEN resolution_hours END), 2) AS mean_mttr_hrs
FROM incidents
GROUP BY reassignment_bucket
ORDER BY
    CASE reassignment_bucket
        WHEN '0' THEN 1
        WHEN '1' THEN 2
        WHEN '2' THEN 3
        WHEN '3–4' THEN 4
        ELSE 5
    END;

-- Q2: Reopened vs. First-Time-Resolved SLA Breach Rate
SELECT
    CASE WHEN is_reopened = 1 THEN 'Reopened >= 1x' ELSE 'Never Reopened' END AS reopen_status,
    COUNT(*) AS total_incidents,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_incidents,
    ROUND(AVG(is_sla_breached) * 100.0, 2) AS sla_breach_pct,
    ROUND(AVG(reassignment_count), 2) AS avg_reassignments
FROM incidents
GROUP BY is_reopened
ORDER BY is_reopened;

-- Q3: Top 12 Assignment Groups — Volume, SLA Breach Rate & Cumulative Pareto Share
WITH group_metrics AS (
    SELECT
        assignment_group_label,
        COUNT(*) AS total_incidents,
        SUM(is_sla_breached) AS breached_incidents,
        ROUND(AVG(is_sla_breached) * 100.0, 2) AS sla_breach_pct,
        ROUND(AVG(reassignment_count), 2) AS avg_reassignments
    FROM incidents
    GROUP BY assignment_group_label
),
ranked_groups AS (
    SELECT
        *,
        RANK() OVER (ORDER BY total_incidents DESC) AS volume_rank,
        ROUND(
            100.0 * SUM(total_incidents) OVER (
                ORDER BY total_incidents DESC, assignment_group_label
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ) / SUM(total_incidents) OVER (),
            2
        ) AS cumulative_volume_pct
    FROM group_metrics
)
SELECT
    volume_rank,
    assignment_group_label,
    total_incidents,
    cumulative_volume_pct,
    sla_breach_pct,
    avg_reassignments
FROM ranked_groups
ORDER BY volume_rank
LIMIT 12;

-- Q4: Event-Level Window Function (LEAD) — Avg & Total Hours Spent in Each State
-- Measures elapsed duration from each state update to the next recorded event per incident.
WITH state_transitions AS (
    SELECT
        number,
        incident_state,
        sys_updated_at,
        LEAD(sys_updated_at) OVER (
            PARTITION BY number
            ORDER BY sys_mod_count, sys_updated_at
        ) AS next_event_at
    FROM events
),
state_durations AS (
    SELECT
        incident_state,
        (julianday(next_event_at) - julianday(sys_updated_at)) * 24.0 AS hours_in_state
    FROM state_transitions
    WHERE next_event_at IS NOT NULL
      AND (julianday(next_event_at) - julianday(sys_updated_at)) >= 0
)
SELECT
    incident_state,
    COUNT(*) AS transition_count,
    ROUND(AVG(hours_in_state), 2) AS avg_hours_per_visit,
    ROUND(SUM(hours_in_state) / 1000.0, 1) AS total_thousands_hours
FROM state_durations
GROUP BY incident_state
ORDER BY avg_hours_per_visit DESC;
