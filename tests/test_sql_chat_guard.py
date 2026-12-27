"""Phase 5 verification tests: read-only SQL guardrails & KPI parity vs Q1–Q12."""

from __future__ import annotations

import duckdb
import pandas as pd
import pytest

from app.components.filters import DashboardFilters
from app.components.kpi_cards import compute_kpis
from app.components.sql_chat import validate_and_limit_sql
from src import config


@pytest.mark.parametrize(
    "bad_sql",
    [
        "DROP TABLE orders_unit_economics",
        "DELETE FROM orders_unit_economics WHERE city = 'Mumbai'",
        "INSERT INTO orders_unit_economics VALUES (1,2)",
        "UPDATE orders_unit_economics SET gmv = 0",
        "ALTER TABLE orders_unit_economics ADD COLUMN x INT",
        "CREATE TABLE pwn AS SELECT 1",
        "SELECT 1; DROP TABLE orders_unit_economics",
        "COPY orders_unit_economics TO 'leak.csv'",
        "SELECT * FROM read_csv_auto('orders.csv')",
        "SELECT * FROM read_parquet('data/processed/orders_delivered_clean.parquet')",
        "PRAGMA table_info('orders_unit_economics')",
        "ATTACH 'other.db' AS x",
        "INSTALL httpfs",
        "LOAD httpfs",
        "SELECT 1 -- harmless\n; SELECT 2",
        "",
    ],
)
def test_sql_guard_blocks_unsafe_queries(bad_sql: str) -> None:
    with pytest.raises(ValueError):
        validate_and_limit_sql(bad_sql)


def test_sql_guard_allows_safe_queries_and_enforces_limit() -> None:
    q1 = validate_and_limit_sql("SELECT city, COUNT(*) FROM orders_unit_economics GROUP BY city")
    assert q1.upper().endswith("LIMIT 500")

    q2 = validate_and_limit_sql("WITH x AS (SELECT 1 AS a) SELECT a FROM x LIMIT 10")
    assert q2.upper().endswith("LIMIT 10")
    assert q2.upper().count("LIMIT") == 1

    # Strips markdown fences cleanly
    q3 = validate_and_limit_sql("```sql\nSELECT COUNT(*) FROM dim_stores;\n```")
    assert q3.startswith("SELECT COUNT(*) FROM dim_stores")
    assert "```" not in q3
    assert "LIMIT 500" in q3


def test_dashboard_default_kpis_match_phase2_sql() -> None:
    con = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    try:
        # Default post-launch filters (W9–W16, all cities, all hour bands, all exp groups)
        f_all = DashboardFilters(
            cities=list(config.CANONICAL_CITIES),
            hour_bands=list(config.HOUR_BAND_ORDER),
            week_min=9,
            week_max=16,
            experiment_group="All",
        )
        k_all = compute_kpis(con, f_all.build_where_clause("u"))
        assert k_all["orders"] == 173_726

        # Night-only post-launch KPIs must match Q3, Q4, Q5, Q6, Q8 exact digits
        f_night = DashboardFilters(
            cities=list(config.CANONICAL_CITIES),
            hour_bands=["Night (00-03)"],
            week_min=9,
            week_max=16,
            experiment_group="All",
        )
        k_night = compute_kpis(con, f_night.build_where_clause("u"))
        assert k_night["orders"] == 29_343
        assert abs(k_night["aov"] - 475.08) < 0.02
        assert abs(k_night["cm_per_order"] - (-21.52)) < 0.02
        assert abs(k_night["on_time_pct"] - 80.31) < 0.02
        assert abs(k_night["repeat_rate_pct"] - 85.72) < 0.02
    finally:
        con.close()
