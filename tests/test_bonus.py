"""Phase 4 Bonus verification tests: DiD panel integrity & forecast non-leakage."""

from __future__ import annotations

import json
import duckdb
import pandas as pd
import pytest

from src import config


@pytest.fixture(scope="module")
def duck_con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    yield con
    con.close()


def test_did_panel_integrity(duck_con: duckdb.DuckDBPyConnection) -> None:
    n_rows, n_cust, n_null = duck_con.execute(
        """
        SELECT
            COUNT(*),
            COUNT(DISTINCT customer_id),
            SUM(CASE WHEN day_orders IS NULL OR day_gmv IS NULL OR day_var_margin IS NULL THEN 1 ELSE 0 END)
        FROM did_daytime_panel
        """
    ).fetchone()
    assert n_rows == 84_000
    assert n_cust == 42_000
    assert int(n_null) == 0

    meta = json.loads((config.PROCESSED_DIR / "did_summary.json").read_text(encoding="utf-8"))
    assert 0.0 <= meta["parallel_trends_test"]["p_value"] <= 1.0

    did_df = pd.read_csv(config.PROCESSED_DIR / "did_results.csv")
    assert len(did_df) == 6
    assert ((did_df["ci_low"] < did_df["did_estimate"]) & (did_df["did_estimate"] < did_df["ci_high"])).all()
    assert did_df["p_value"].between(0.0, 1.0).all()

    event_df = pd.read_csv(config.PROCESSED_DIR / "did_event_study.csv")
    assert len(event_df) == 16
    assert list(event_df["week_num"]) == list(range(1, 17))


def test_forecast_non_leakage_and_intervals() -> None:
    meta = json.loads((config.PROCESSED_DIR / "forecast_summary.json").read_text(encoding="utf-8"))
    assert meta["train_end"] < meta["test_start"], "Data leakage detected in backtest split!"
    assert meta["test_end"] < meta["forecast_start"]

    fc = pd.read_csv(config.PROCESSED_DIR / "forecast_28d_total.csv")
    assert len(fc) == 28
    assert (fc["lower_95"] >= 0.0).all()
    assert (fc["lower_95"] <= fc["lower_80"] + 1e-9).all()
    assert (fc["lower_80"] <= fc["point_forecast"] + 1e-9).all()
    assert (fc["point_forecast"] <= fc["upper_80"] + 1e-9).all()
    assert (fc["upper_80"] <= fc["upper_95"] + 1e-9).all()

    # City forecasts must sum exactly to total forecast on every single day
    fc_city = pd.read_csv(config.PROCESSED_DIR / "forecast_28d_city.csv")
    assert len(fc_city) == 28 * 4
    city_sum = fc_city.groupby("night_date")["point_forecast"].sum().reset_index(drop=True)
    assert (city_sum - fc["point_forecast"]).abs().max() < 1e-6
