# Network Operations: SLA & Outage Analytics

> Weekend Data Analytics portfolio project analyzing IT/network incident event logs to measure SLA compliance, outage duration, escalation patterns, and operational bottlenecks using **Python** and **SQL**.

## Business Problem
*TODO: Define the 2–3 key business questions an Ops/SRE manager wants answered (e.g., SLA breach rate by priority, mean time to resolve, reassignment bottlenecks).*

## Dataset
- **Source:** *TODO: Add dataset source/citation (e.g., UCI Machine Learning Repository / Kaggle link).*
- **Raw file:** `data/raw/incident_event_log.csv` *(not committed to Git; see Setup below)*
- **Unit of Analysis (Grain):** *TODO: Document after initial profiling.*

## Key Findings & Recommendations
*TODO: Fill in after completing analysis. Include 2–3 exported charts from `reports/figures/` and concrete operational recommendations.*

## Project Structure
```text
├── data/
│   ├── raw/              # Untouched source CSV (gitignored)
│   └── processed/        # Cleaned tables & local database (gitignored)
├── notebooks/            # Exploratory analysis & visual storytelling
├── reports/
│   └── figures/          # Exported PNG charts for this README
├── sql/                  # Schema, views, and SLA/outage KPI queries
├── src/                  # Reusable Python scripts (ETL & DB loader)
├── .gitignore
├── requirements.txt
└── README.md
```

## Tools & Tech Stack
- **Python** (`pandas`, `numpy`, `matplotlib`, `seaborn`)
- **SQL** (*TODO: SQLite or DuckDB*)
- **Git & GitHub**

## How to Reproduce
```bash
# 1. Clone the repository
git clone <your-repo-url>
cd "<repo-folder>"

# 2. Create and activate a virtual environment
python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Place incident_event_log.csv in data/raw/ and run the pipeline
# TODO: Add exact command(s) once src/ and sql/ scripts are built.
```

## Methodology & Metric Definitions
*TODO: Document data cleaning rules, missing-value handling, and exact SQL/Python formulas (e.g., MTTR, SLA Breach Rate, Reopen Rate).*
