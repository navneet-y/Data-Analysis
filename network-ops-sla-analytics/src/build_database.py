"""Reproducible ETL pipeline: raw ServiceNow incident CSV -> cleaned CSVs + SQLite DB.

Usage (from project root):
    python src/build_database.py

Optional arguments:
    python src/build_database.py --raw data/raw/incident_event_log.csv --db data/processed/incidents.db
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW = ROOT / "data" / "raw" / "incident_event_log.csv"
DEFAULT_PROCESSED_DIR = ROOT / "data" / "processed"
DEFAULT_DB = DEFAULT_PROCESSED_DIR / "incidents.db"

DATE_MAP: dict[str, str] = {
    "opened_at": "opened_dt",
    "sys_created_at": "sys_created_dt",
    "sys_updated_at": "sys_updated_dt",
    "resolved_at": "resolved_dt",
    "closed_at": "closed_dt",
}

# Columns with >98% disguised missingness ('?'): excluded from summary table only
SPARSE_COLS: list[str] = ["caused_by", "vendor", "cmdb_ci", "rfc", "problem_id"]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


def clean_events(df_raw: pd.DataFrame) -> pd.DataFrame:
    """Clean the event-level log without losing valid incidents."""
    events = df_raw.copy()
    initial_rows = len(events)
    initial_incidents = events["number"].nunique()

    # 1. Drop only corrupted '-100' state event rows (both affected incidents have valid Closed rows)
    events = events[events["incident_state"] != "-100"].copy()
    dropped = initial_rows - len(events)
    logger.info("Dropped %d corrupted incident_state='-100' event rows", dropped)

    # 2. Replace disguised '?' sentinel strings with true NaN
    str_cols = [c for c in events.columns if pd.api.types.is_string_dtype(events[c])]
    for col in str_cols:
        events[col] = events[col].replace("?", np.nan)

    # 3. Parse DD/MM/YYYY HH:MM timestamps safely with dayfirst=True
    for raw_col, dt_col in DATE_MAP.items():
        parsed = pd.to_datetime(events[raw_col], dayfirst=True, format="mixed", errors="coerce")
        unparseable = (events[raw_col].notna() & parsed.isna()).sum()
        if unparseable > 0:
            raise ValueError(f"Found {unparseable} unparseable timestamps in {raw_col}")
        events[dt_col] = parsed

    # 4. Sort deterministically (sys_updated_dt breaks ties on duplicate sys_mod_count)
    events = events.sort_values(
        ["number", "sys_mod_count", "sys_updated_dt"], kind="mergesort"
    ).reset_index(drop=True)

    # Sanity check: dropping corrupted state rows must not remove entire incidents
    assert events["number"].nunique() == initial_incidents, (
        "Incident count changed unexpectedly after removing '-100' state rows!"
    )
    return events


def build_incidents_table(events: pd.DataFrame) -> pd.DataFrame:
    """Collapse cleaned event log into 1 row per unique incident with KPI features."""
    expected_incidents = events["number"].nunique()

    # Aggregate lifecycle signals across all events of each incident
    lifecycle_agg = (
        events.groupby("number")
        .agg(
            event_count=("sys_mod_count", "size"),
            max_reassignment_count=("reassignment_count", "max"),
            max_reopen_count=("reopen_count", "max"),
            sla_ever_false=("made_sla", lambda s: int((~s).any())),
            priority_changed=("priority", lambda s: int(s.nunique(dropna=True) > 1)),
        )
        .reset_index()
    )

    # CRITICAL: use drop_duplicates(keep="last"), NOT groupby().last()!
    # groupby().last() returns the last non-null value per column independently,
    # which silently backfills missing final-row fields (like assignment_group).
    final_snapshot = events.drop_duplicates(subset=["number"], keep="last").reset_index(drop=True)
    incidents = final_snapshot.merge(lifecycle_agg, on="number", how="inner")

    assert len(incidents) == expected_incidents, (
        f"Expected {expected_incidents} unique incidents, got {len(incidents)}"
    )
    assert (incidents["incident_state"] == "Closed").all(), (
        "Expected all final incident snapshots to be in 'Closed' state"
    )

    # Drop ultra-sparse (>98% missing) columns from summary table (still kept in events table)
    incidents = incidents.drop(columns=SPARSE_COLS)

    # Engineer analytical & dashboard-ready fields
    incidents["priority_rank"] = incidents["priority"].str.slice(0, 1).astype(int)
    incidents["is_sla_breached"] = (~incidents["made_sla"]).astype(int)
    incidents["is_reopened"] = (incidents["reopen_count"] > 0).astype(int)
    incidents["is_reassigned"] = (incidents["reassignment_count"] > 0).astype(int)

    incidents["resolution_hours"] = (
        (incidents["resolved_dt"] - incidents["opened_dt"]).dt.total_seconds() / 3600.0
    )
    incidents["auto_close_lag_hours"] = (
        (incidents["closed_dt"] - incidents["resolved_dt"]).dt.total_seconds() / 3600.0
    )
    incidents["total_lifecycle_hours"] = (
        (incidents["closed_dt"] - incidents["opened_dt"]).dt.total_seconds() / 3600.0
    )
    incidents["has_valid_resolution_time"] = (
        incidents["resolution_hours"].notna() & (incidents["resolution_hours"] >= 0)
    ).astype(int)

    # Calendar dimensions & core-window flag
    incidents["opened_date"] = incidents["opened_dt"].dt.strftime("%Y-%m-%d")
    incidents["opened_month"] = incidents["opened_dt"].dt.strftime("%Y-%m")
    incidents["opened_dow"] = incidents["opened_dt"].dt.day_name()
    incidents["opened_hour"] = incidents["opened_dt"].dt.hour
    incidents["in_core_window"] = incidents["opened_month"].isin(
        ["2016-03", "2016-04", "2016-05"]
    ).astype(int)

    # Display-safe categorical labels (original columns keep true NULLs)
    incidents["assignment_group_label"] = incidents["assignment_group"].fillna(
        "Unknown / Unassigned"
    )
    incidents["category_label"] = incidents["category"].fillna("Unknown")

    incidents["reassignment_bucket"] = pd.cut(
        incidents["reassignment_count"],
        bins=[-1, 0, 1, 2, 4, 100],
        labels=["0", "1", "2", "3–4", "5+"],
    ).astype(str)

    return incidents


def standardize_dates_for_export(df: pd.DataFrame) -> pd.DataFrame:
    """Convert helper datetime columns to ISO-8601 TEXT strings for SQLite & CSV portability."""
    out = df.copy()
    for raw_col, dt_col in DATE_MAP.items():
        out[raw_col] = out[dt_col].dt.strftime("%Y-%m-%d %H:%M:%S")
    return out.drop(columns=list(DATE_MAP.values()))


def write_outputs(
    events_export: pd.DataFrame,
    incidents_export: pd.DataFrame,
    processed_dir: Path,
    db_path: Path,
) -> None:
    """Persist cleaned CSVs and build an indexed SQLite database (idempotent)."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    events_csv = processed_dir / "events_cleaned.csv"
    incidents_csv = processed_dir / "incidents_cleaned.csv"

    events_export.to_csv(events_csv, index=False)
    incidents_export.to_csv(incidents_csv, index=False)

    with sqlite3.connect(db_path) as conn:
        incidents_export.to_sql("incidents", conn, if_exists="replace", index=False)
        events_export.to_sql("events", conn, if_exists="replace", index=False)

        conn.execute("CREATE INDEX IF NOT EXISTS idx_incidents_number ON incidents(number)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_incidents_priority ON incidents(priority_rank)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_incidents_month ON incidents(opened_month)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_number ON events(number)")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_state_order "
            "ON events(number, sys_mod_count, sys_updated_at)"
        )
        conn.commit()

        check = conn.execute(
            """
            SELECT
                COUNT(*),
                ROUND(AVG(made_sla) * 100.0, 2),
                ROUND(AVG(is_sla_breached) * 100.0, 2),
                SUM(has_valid_resolution_time)
            FROM incidents
            """
        ).fetchone()

    logger.info("Saved %s (%.2f MB)", events_csv.relative_to(ROOT), events_csv.stat().st_size / 1e6)
    logger.info("Saved %s (%.2f MB)", incidents_csv.relative_to(ROOT), incidents_csv.stat().st_size / 1e6)
    logger.info("Saved %s (%.2f MB)", db_path.relative_to(ROOT), db_path.stat().st_size / 1e6)
    logger.info(
        "SQLite check -> incidents=%d | SLA met=%.2f%% | SLA breach=%.2f%% | valid MTTR rows=%d",
        check[0], check[1], check[2], check[3],
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build cleaned CSVs and SQLite DB from raw incident logs.")
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW, help="Path to raw incident_event_log.csv")
    parser.add_argument(
        "--out-dir", type=Path, default=DEFAULT_PROCESSED_DIR, help="Directory for cleaned CSV exports"
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Path to output SQLite .db file")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.raw.exists():
        raise FileNotFoundError(f"Raw CSV not found: {args.raw}")

    logger.info("Loading raw CSV from %s", args.raw)
    df_raw = pd.read_csv(args.raw)
    logger.info("Loaded %d rows x %d columns", len(df_raw), df_raw.shape[1])

    events = clean_events(df_raw)
    incidents = build_incidents_table(events)

    events_export = standardize_dates_for_export(events)
    incidents_export = standardize_dates_for_export(incidents)

    write_outputs(events_export, incidents_export, args.out_dir, args.db)
    logger.info("ETL pipeline completed successfully.")


if __name__ == "__main__":
    main()
