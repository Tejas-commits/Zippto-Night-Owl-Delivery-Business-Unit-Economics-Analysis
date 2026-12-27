"""Phase 4 Bonus B — 4-Week Night Demand Forecast (Weeks 17–20).

Strict holdout backtest (zero data leakage):
  - Train: Days 1–42 (2026-09-28 to 2026-11-08)
  - Test : Days 43–56 (2026-11-09 to 2026-11-22)
Compares:
  1. Seasonal Naive (weekly, lag 7)
  2. Holt-Winters Exponential Smoothing (additive trend optional, weekly period=7)
  3. SARIMAX(1,0,0)x(1,0,0,7) (with constant)
Refits the lowest-MAPE model on all 56 days and forecasts 28 days
(2026-11-23 to 2026-12-20) with 80% and 95% prediction intervals overall
and by city, comparing projected store-night utilization vs 37.1 break-even.
"""

from __future__ import annotations

import json
import math
import warnings
import duckdb
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

from src import config


def _metrics(actual: np.ndarray, pred: np.ndarray, lo80: np.ndarray, hi80: np.ndarray, lo95: np.ndarray, hi95: np.ndarray) -> dict:
    actual = np.asarray(actual, dtype=float)
    pred = np.asarray(pred, dtype=float)
    mae = float(np.mean(np.abs(actual - pred)))
    rmse = float(np.sqrt(np.mean((actual - pred) ** 2)))
    mape = float(100.0 * np.mean(np.abs((actual - pred) / np.maximum(actual, 1.0))))
    cov80 = float(100.0 * np.mean((actual >= lo80) & (actual <= hi80)))
    cov95 = float(100.0 * np.mean((actual >= lo95) & (actual <= hi95)))
    return {
        "mae": mae,
        "rmse": rmse,
        "mape_pct": mape,
        "pi80_coverage_pct": cov80,
        "pi95_coverage_pct": cov95,
    }


def _fit_seasonal_naive(train: np.ndarray, horizon: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    last_week = train[-7:]
    reps = math.ceil(horizon / 7)
    pred = np.tile(last_week, reps)[:horizon].astype(float)
    # In-sample 7-day lag residuals for calibrated PI width
    resids = train[7:] - train[:-7]
    sd = float(np.std(resids, ddof=1)) if len(resids) > 1 else float(np.std(train))
    z80, z95 = float(stats.norm.ppf(0.90)), float(stats.norm.ppf(0.975))
    lo80 = np.maximum(0.0, pred - z80 * sd)
    hi80 = pred + z80 * sd
    lo95 = np.maximum(0.0, pred - z95 * sd)
    hi95 = pred + z95 * sd
    return pred, lo80, hi80, lo95, hi95


def _fit_holt_winters(train: np.ndarray, horizon: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fit = ExponentialSmoothing(
            train,
            trend="add",
            damped_trend=True,
            seasonal="add",
            seasonal_periods=7,
            initialization_method="estimated",
        ).fit(optimized=True)
    pred = np.maximum(0.0, np.asarray(fit.forecast(horizon), dtype=float))
    resid_sd = float(np.std(fit.resid, ddof=1))
    # Slight horizon growth factor for prediction interval width
    steps = np.arange(1, horizon + 1, dtype=float)
    scale = np.sqrt(1.0 + 0.04 * (steps - 1.0))
    z80, z95 = float(stats.norm.ppf(0.90)), float(stats.norm.ppf(0.975))
    lo80 = np.maximum(0.0, pred - z80 * resid_sd * scale)
    hi80 = pred + z80 * resid_sd * scale
    lo95 = np.maximum(0.0, pred - z95 * resid_sd * scale)
    hi95 = pred + z95 * resid_sd * scale
    return pred, lo80, hi80, lo95, hi95


def _fit_sarimax(train: np.ndarray, horizon: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        mod = SARIMAX(
            train,
            order=(1, 0, 0),
            seasonal_order=(1, 0, 0, 7),
            trend="c",
            enforce_stationarity=False,
            enforce_invertibility=False,
        )
        fit = mod.fit(disp=False)
    fc = fit.get_forecast(steps=horizon)
    pred = np.maximum(0.0, np.asarray(fc.predicted_mean, dtype=float))
    ci80 = np.asarray(fc.conf_int(alpha=0.20), dtype=float)
    ci95 = np.asarray(fc.conf_int(alpha=0.05), dtype=float)
    lo80 = np.maximum(0.0, np.minimum(ci80[:, 0], pred))
    hi80 = np.maximum(ci80[:, 1], pred)
    lo95 = np.maximum(0.0, np.minimum(ci95[:, 0], lo80))
    hi95 = np.maximum(ci95[:, 1], hi80)
    return pred, lo80, hi80, lo95, hi95


MODEL_FNS = {
    "seasonal_naive_7d": _fit_seasonal_naive,
    "holt_winters_damped": _fit_holt_winters,
    "sarimax_100x100_7": _fit_sarimax,
}


def run_demand_forecast() -> dict:
    """Run strict holdout backtest, select best model, and generate 28-day forecast."""
    assert config.DUCKDB_PATH.exists(), "Run pipeline & unit_economics first."
    con = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    try:
        daily = con.execute("SELECT * FROM forecast_daily_night ORDER BY night_date").df()
        daily_city = con.execute("SELECT * FROM forecast_daily_night_city ORDER BY city, night_date").df()
    finally:
        con.close()

    daily["night_date"] = pd.to_datetime(daily["night_date"])
    daily_city["night_date"] = pd.to_datetime(daily_city["night_date"])

    # Strict holdout split: train Days 1–42, test Days 43–56
    train_df = daily.iloc[:42].copy()
    test_df = daily.iloc[42:].copy()
    assert train_df["night_date"].max() < test_df["night_date"].min()

    y_train = train_df["night_orders"].to_numpy(dtype=float)
    y_test = test_df["night_orders"].to_numpy(dtype=float)
    horizon_bt = len(test_df)

    bt_rows = []
    bt_preds = {}
    for name, fn in MODEL_FNS.items():
        pred, lo80, hi80, lo95, hi95 = fn(y_train, horizon_bt)
        m = _metrics(y_test, pred, lo80, hi80, lo95, hi95)
        bt_rows.append({"model": name, **m})
        bt_preds[name] = (pred, lo80, hi80, lo95, hi95)

    backtest_df = pd.DataFrame(bt_rows).sort_values("mape_pct").reset_index(drop=True)
    winner_name = str(backtest_df.iloc[0]["model"])
    winner_fn = MODEL_FNS[winner_name]

    # Save backtest daily comparison for winning model
    w_pred, w_lo80, w_hi80, w_lo95, w_hi95 = bt_preds[winner_name]
    bt_daily_df = pd.DataFrame(
        {
            "night_date": test_df["night_date"].dt.date,
            "actual_orders": y_test,
            "predicted_orders": w_pred,
            "lower_80": w_lo80,
            "upper_80": w_hi80,
            "lower_95": w_lo95,
            "upper_95": w_hi95,
        }
    )

    # Refit winning model on all 56 days for 28-day (Weeks 17–20) forecast
    y_all = daily["night_orders"].to_numpy(dtype=float)
    f_pred, f_lo80, f_hi80, f_lo95, f_hi95 = winner_fn(y_all, 28)
    fc_dates = pd.date_range("2026-11-23", periods=28, freq="D")

    forecast_total_df = pd.DataFrame(
        {
            "night_date": fc_dates.date,
            "week_num": [17 + i // 7 for i in range(28)],
            "point_forecast": f_pred,
            "lower_80": f_lo80,
            "upper_80": f_hi80,
            "lower_95": f_lo95,
            "upper_95": f_hi95,
            "avg_orders_per_store_night": f_pred / 16.0,
        }
    )

    # City-level 28-day forecasts reconciled proportionally to recent 4-week city shares
    # (guarantees exact sum(city) == total forecast on every single day)
    recent_city = (
        daily_city[daily_city["week_num"] >= 13]
        .groupby("city")["night_orders"]
        .sum()
    )
    city_shares = (recent_city / recent_city.sum()).to_dict()
    city_fc_rows = []
    for _, r in forecast_total_df.iterrows():
        for city in config.CANONICAL_CITIES:
            sh = float(city_shares[city])
            pt = float(r["point_forecast"]) * sh
            city_fc_rows.append(
                {
                    "city": city,
                    "night_date": r["night_date"],
                    "week_num": int(r["week_num"]),
                    "city_share": sh,
                    "point_forecast": pt,
                    "lower_80": float(r["lower_80"]) * sh,
                    "upper_80": float(r["upper_80"]) * sh,
                    "lower_95": float(r["lower_95"]) * sh,
                    "upper_95": float(r["upper_95"]) * sh,
                    "orders_per_store_night": pt / 4.0,
                }
            )
    forecast_city_df = pd.DataFrame(city_fc_rows)

    # Weekly summary vs break-even 37.1 orders/store-night
    fc_weekly = (
        forecast_total_df.groupby("week_num")
        .agg(
            forecast_orders=("point_forecast", "sum"),
            lower_95=("lower_95", "sum"),
            upper_95=("upper_95", "sum"),
            avg_orders_per_store_night=("avg_orders_per_store_night", "mean"),
        )
        .reset_index()
    )

    # Save structured outputs
    backtest_df.to_csv(config.PROCESSED_DIR / "forecast_backtest_metrics.csv", index=False)
    bt_daily_df.to_csv(config.PROCESSED_DIR / "forecast_backtest_daily.csv", index=False)
    forecast_total_df.to_csv(config.PROCESSED_DIR / "forecast_28d_total.csv", index=False)
    forecast_city_df.to_csv(config.PROCESSED_DIR / "forecast_28d_city.csv", index=False)

    meta = {
        "train_start": str(train_df["night_date"].min().date()),
        "train_end": str(train_df["night_date"].max().date()),
        "test_start": str(test_df["night_date"].min().date()),
        "test_end": str(test_df["night_date"].max().date()),
        "winning_model": winner_name,
        "forecast_start": str(fc_dates[0].date()),
        "forecast_end": str(fc_dates[-1].date()),
        "total_28d_forecast_orders": float(forecast_total_df["point_forecast"].sum()),
        "avg_daily_forecast_orders": float(forecast_total_df["point_forecast"].mean()),
        "avg_orders_per_store_night_forecast": float(forecast_total_df["avg_orders_per_store_night"].mean()),
        "breakeven_control_25_orders_per_store_night": 37.11,
        "city_shares_used": {k: round(float(v), 5) for k, v in city_shares.items()},
    }
    (config.PROCESSED_DIR / "forecast_summary.json").write_text(
        json.dumps(meta, indent=2), encoding="utf-8"
    )
    return {
        "meta": meta,
        "backtest": backtest_df,
        "bt_daily": bt_daily_df,
        "forecast_total": forecast_total_df,
        "forecast_city": forecast_city_df,
        "forecast_weekly": fc_weekly,
    }


def main() -> None:
    res = run_demand_forecast()
    print("=== BACKTEST METRICS (TRAIN D1–42, TEST D43–56) ===")
    print(res["backtest"].to_string(index=False))
    print(f"\nWinning model: {res['meta']['winning_model']}")
    print("\n=== 28-DAY FORECAST WEEKLY SUMMARY (W17–W20) ===")
    print(res["forecast_weekly"].to_string(index=False))
    print("\nCity projected orders/store-night:")
    print(
        res["forecast_city"]
        .groupby("city")["orders_per_store_night"]
        .mean()
        .round(2)
        .to_string()
    )


if __name__ == "__main__":
    main()
