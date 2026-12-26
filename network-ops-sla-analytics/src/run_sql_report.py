"""Execute all analytical SQL scripts in sql/ against data/processed/incidents.db.

Splits each .sql file on semicolons, runs every SELECT/WITH query cleanly, and prints
formatted result tables to the terminal so reviewers can verify every metric in one command.

Usage (from project root):
    python src/run_sql_report.py
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "processed" / "incidents.db"
DEFAULT_SQL_DIR = ROOT / "sql"


def split_sql_statements(sql_text: str) -> list[tuple[str, str]]:
    """Split a .sql file into (title, statement) pairs while stripping pure comment blocks."""
    statements: list[tuple[str, str]] = []
    for chunk in sql_text.split(";"):
        lines = [line.rstrip() for line in chunk.splitlines()]
        code_lines = [line for line in lines if line.strip() and not line.strip().startswith("--")]
        if not code_lines:
            continue

        # Use the first "-- QUERY:" or leading comment line as a readable label
        title = "Query"
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("--"):
                candidate = stripped.lstrip("-").strip()
                if candidate and not set(candidate) <= {"=", "-", "*"}:
                    title = candidate
                    break

        statements.append((title, "\n".join(lines).strip()))
    return statements


def run_all_sql(db_path: Path, sql_dir: Path) -> None:
    if not db_path.exists():
        raise FileNotFoundError(
            f"SQLite database not found at {db_path}. Run `python src/build_database.py` first."
        )

    sql_files = sorted(sql_dir.glob("*.sql"))
    if not sql_files:
        raise FileNotFoundError(f"No .sql files found in {sql_dir}")

    pd.set_option("display.max_columns", 20)
    pd.set_option("display.width", 140)

    total_queries = 0
    with sqlite3.connect(db_path) as conn:
        for sql_file in sql_files:
            print("=" * 90)
            print(f"FILE: {sql_file.relative_to(ROOT)}")
            print("=" * 90)

            statements = split_sql_statements(sql_file.read_text(encoding="utf-8"))
            for idx, (title, stmt) in enumerate(statements, start=1):
                total_queries += 1
                print(f"\n[{idx}] {title}")
                print("-" * 90)
                df = pd.read_sql_query(stmt, conn)
                print(df.to_string(index=False))

    print("\n" + "=" * 90)
    print(f"Executed {total_queries} queries across {len(sql_files)} SQL files with 0 errors.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run all SQL report scripts against incidents.db.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Path to SQLite database")
    parser.add_argument("--sql-dir", type=Path, default=DEFAULT_SQL_DIR, help="Folder containing .sql files")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_all_sql(args.db, args.sql_dir)
