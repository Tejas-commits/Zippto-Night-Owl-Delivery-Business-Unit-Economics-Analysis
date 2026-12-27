"""Phase 3 (M4) experiment readout verification tests."""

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


def test_user_panel_integrity_and_q12_match(duck_con: duckdb.DuckDBPyConnection) -> None:
    n_users, n_distinct, total_night_orders = duck_con.execute(
        """
        SELECT COUNT(*), COUNT(DISTINCT customer_id), SUM(post_night_orders)
        FROM exp_user_panel
        """
    ).fetchone()
    assert n_users == 42_000
    assert n_distinct == 42_000
    assert int(total_night_orders) == 29_343

    # Weekly panel must be balanced 42,000 × 8 weeks
    n_wk_rows = duck_con.execute("SELECT COUNT(*) FROM exp_weekly_panel").fetchone()[0]
    assert n_wk_rows == 42_000 * 8

    # Exact Q12 parity
    itt = pd.read_csv(config.PROCESSED_DIR / "exp_itt_results.csv")
    q12_row = itt[itt["metric"].str.contains("Q12")].iloc[0]
    assert abs(q12_row["treatment_mean"] - 0.7467) < 0.0005
    assert abs(q12_row["control_mean"] - 0.6501) < 0.0005
    assert abs(q12_row["lift_pct"] - 14.8550) < 0.01


def test_compliance_100_percent(duck_con: duckdb.DuckDBPyConnection) -> None:
    comp = duck_con.execute("SELECT * FROM exp_compliance_audit").df()
    fd = comp[comp["experiment_group"] == "free_delivery"]
    ct = comp[comp["experiment_group"] == "control"]
    assert list(fd["delivery_fee"]) == [0.0]
    assert list(ct["delivery_fee"]) == [25.0]
    assert int(comp["night_orders"].sum()) == 29_343


def test_confidence_intervals_and_pvalues_valid() -> None:
    itt = pd.read_csv(config.PROCESSED_DIR / "exp_itt_results.csv")
    assert len(itt) >= 8
    for _, r in itt.iterrows():
        assert r["ci_low"] < r["abs_diff"] < r["ci_high"], f"Bad CI for {r['metric']}"
        assert 0.0 <= r["p_value"] <= 1.0, f"Bad p-value for {r['metric']}"

    bal = pd.read_csv(config.PROCESSED_DIR / "exp_balance.csv")
    assert (bal["p_value"].between(0.0, 1.0)).all()
    assert (bal["smd"].abs() < 0.05).all(), "Pre-launch covariate imbalance detected!"

    nov = pd.read_csv(config.PROCESSED_DIR / "exp_novelty_weekly.csv")
    assert len(nov) == 8
    assert list(nov["week_num"]) == list(range(9, 17))
    assert ((nov["orders_ci_low"] < nov["orders_diff"]) & (nov["orders_diff"] < nov["orders_ci_high"])).all()

    meta = json.loads((config.PROCESSED_DIR / "exp_summary.json").read_text(encoding="utf-8"))
    assert 0.0 <= meta["srm"]["p_value"] <= 1.0
    assert meta["breakeven_overall"]["breakeven_free_0_orders_per_store_night"] > meta["breakeven_overall"]["breakeven_control_25_orders_per_store_night"]
