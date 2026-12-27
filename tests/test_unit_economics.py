"""Phase 2 (M2) unit economics verification tests."""

from __future__ import annotations

import duckdb
import pandas as pd
import pytest

from src import config


@pytest.fixture(scope="module")
def duck_con() -> duckdb.DuckDBPyConnection:
    assert config.DUCKDB_PATH.exists(), "Run pipeline and unit_economics first."
    con = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    yield con
    con.close()


def test_store_night_spine_dimensions_and_fixed_cost(duck_con: duckdb.DuckDBPyConnection) -> None:
    n_rows, n_stores, n_dates, total_fixed = duck_con.execute(
        """
        SELECT
            COUNT(*),
            COUNT(DISTINCT store_id),
            COUNT(DISTINCT night_date),
            SUM(fixed_night_store_cost)
        FROM store_night_spine
        """
    ).fetchone()
    assert n_stores == 16
    assert n_dates == 56
    assert n_rows == 896
    assert abs(float(total_fixed) - 2_060_800.00) < 1e-6

    # Exported Parquet must match DuckDB table exactly
    assert config.STORE_NIGHT_SPINE_PARQUET.exists()
    sp = pd.read_parquet(config.STORE_NIGHT_SPINE_PARQUET)
    assert len(sp) == 896
    assert abs(float(sp["fixed_night_store_cost"].sum()) - 2_060_800.00) < 1e-6


def test_fixed_cost_allocation_reconciliation(duck_con: duckdb.DuckDBPyConnection) -> None:
    order_alloc = duck_con.execute(
        """
        SELECT SUM(night_store_cost_allocated)
        FROM orders_unit_economics
        WHERE is_post_launch = TRUE AND is_night = TRUE
        """
    ).fetchone()[0]
    spine_fixed = float(
        duck_con.execute(
            "SELECT SUM(fixed_night_store_cost) FROM store_night_spine"
        ).fetchone()[0]
    )
    assert abs(float(order_alloc) - spine_fixed) < 1e-4

    # Day orders and pre-launch orders must have zero night store cost
    non_night_alloc = duck_con.execute(
        """
        SELECT SUM(night_store_cost_allocated)
        FROM orders_unit_economics
        WHERE NOT (is_post_launch = TRUE AND is_night = TRUE)
        """
    ).fetchone()[0]
    assert non_night_alloc == 0.0


def test_waterfall_arithmetic_identity_by_city_day_night(
    duck_con: duckdb.DuckDBPyConnection,
) -> None:
    df = duck_con.execute("SELECT * FROM vw_ue_city_day_night").df()
    assert len(df) == 8  # 4 cities × 2 (Day/Night)

    calc_net_rev = df["net_goods_margin"] + df["delivery_fee"]
    assert ((calc_net_rev - df["net_revenue"]).abs() < 0.05).all()

    calc_cm = (
        df["net_revenue"]
        - df["rider_cost"]
        - df["packaging_cost"]
        - df["night_store_cost"]
    )
    assert ((calc_cm - df["contribution_margin"]).abs() < 0.05).all()

    # Refund-adjusted CM must always be <= primary CM (since refunds reduce margin)
    assert (df["contribution_margin_refund_adj"] <= df["contribution_margin"] + 1e-6).all()


def test_summary_views_exist_and_nonempty(duck_con: duckdb.DuckDBPyConnection) -> None:
    assert duck_con.execute("SELECT COUNT(*) FROM vw_ue_city_hour_band").fetchone()[0] == 20
    assert duck_con.execute("SELECT COUNT(*) FROM vw_ue_week_day_night").fetchone()[0] == 24
    assert duck_con.execute("SELECT COUNT(*) FROM vw_ue_store_night").fetchone()[0] == 16
