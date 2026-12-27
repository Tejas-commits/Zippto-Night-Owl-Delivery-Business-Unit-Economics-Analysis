"""Single-source-of-truth configuration and constants for Zippto Night Owl."""

from __future__ import annotations

import json
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths (original raw files stay untouched in repo root, read-only)
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent

RAW_ORDERS_CSV = REPO_ROOT / "orders.csv"
RAW_CUSTOMERS_CSV = REPO_ROOT / "customers.csv"
RAW_STORES_CSV = REPO_ROOT / "stores.csv"
RAW_RIDERS_CSV = REPO_ROOT / "riders.csv"
RAW_EXPERIMENT_CSV = REPO_ROOT / "experiment_assignment.csv"
RAW_RIDER_COST_CSV = REPO_ROOT / "cost_rider_by_hour.csv"
RAW_COST_SHEET_JSON = REPO_ROOT / "cost_sheet.json"

PROCESSED_DIR = REPO_ROOT / "data" / "processed"
DUCKDB_PATH = PROCESSED_DIR / "zippto.duckdb"
ORDERS_DELIVERED_PARQUET = PROCESSED_DIR / "orders_delivered_clean.parquet"
ORDERS_REFUNDS_PARQUET = PROCESSED_DIR / "orders_refunds_clean.parquet"
ORDERS_CANCELLED_PARQUET = PROCESSED_DIR / "orders_cancelled_clean.parquet"
STORE_NIGHT_SPINE_PARQUET = PROCESSED_DIR / "store_night_spine.parquet"
CLEANING_AUDIT_CSV = PROCESSED_DIR / "cleaning_audit.csv"

SQL_DIR = REPO_ROOT / "sql"
REPORT_DIR = REPO_ROOT / "report"
FIGURES_DIR = REPORT_DIR / "figures"

# ---------------------------------------------------------------------------
# Business definitions (from questions.md & cost_sheet.json)
# ---------------------------------------------------------------------------
DATASET_START_DATE = "2026-08-03"
LAUNCH_TS_IST = "2026-09-28 00:00:00"
LAUNCH_DATE_IST = "2026-09-28"
POST_LAUNCH_END_DATE_IST = "2026-11-22"

# Night = orders placed between 00:00 and 04:00 IST (hours 0, 1, 2, 3)
NIGHT_HOURS: tuple[int, ...] = (0, 1, 2, 3)

# Hour bands for reporting & dashboard filters
HOUR_BAND_ORDER: tuple[str, ...] = (
    "Night (00-03)",
    "Morning (06-11)",
    "Afternoon (12-16)",
    "Evening (17-21)",
    "Late (22-23)",
)

# Load cost parameters dynamically from cost_sheet.json (with typed exports)
with RAW_COST_SHEET_JSON.open("r", encoding="utf-8") as _f:
    _COST_SHEET = json.load(_f)

GROSS_MARGIN_RATE: float = float(_COST_SHEET["gross_margin_on_goods"])
PACKAGING_COST_PER_ORDER: float = float(_COST_SHEET["packaging_cost_per_order"])
NIGHT_STORE_COST_PER_NIGHT: float = float(
    _COST_SHEET["night_store_cost_per_store_per_night_inr"]
)

# Canonical city mapping (handles trailing whitespace, casing, aliases, codes)
CITY_MAP: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

CANONICAL_CITIES: tuple[str, ...] = (
    "Bengaluru",
    "Mumbai",
    "Gurugram",
    "Hyderabad",
)
