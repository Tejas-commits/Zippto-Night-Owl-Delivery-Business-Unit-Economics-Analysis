"""Zippto Night Owl — Live Executive Analytics Dashboard (Streamlit Community Cloud Ready).

Builds an in-memory DuckDB instance cached via @st.cache_resource solely from the
compact Parquet/CSV artifacts in data/processed/ and small dimension CSVs (stores,
cost_rider_by_hour, cost_sheet.json). Never requires raw orders.csv or a committed
.duckdb binary on the cloud server.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.components.filters import render_sidebar_filters
from app.components.kpi_cards import compute_kpis, render_kpi_strip
from app.components.sql_chat import render_sql_chat_tab
from app.components.store_drilldown import render_store_drilldown
from src import charts, config

st.set_page_config(
    page_title="Zippto Night Owl Analytics",
    layout="wide",
    initial_sidebar_state="expanded",
)

FULL_POP_CAPTION = (
    "Full-population view (all 42,000 assigned users / W1–W16) — "
    "sidebar filters apply to Overview, Unit Economics, and Store Drill-Down."
)

CUSTOM_CSS = """
<style>
  html, body, [class*="css"] {
    font-family: "Source Sans Pro", "Segoe UI", sans-serif;
    color: #1E293B;
  }
  .block-container {
    padding-top: 2.75rem;
    padding-bottom: 1.5rem;
  }
  .page-title {
    font-size: 1.65rem;
    font-weight: 700;
    color: #1E293B;
    line-height: 1.2;
    margin: 0 0 0.15rem 0;
  }
  .page-subtitle {
    font-size: 0.85rem;
    color: #475569;
    margin: 0 0 0.55rem 0;
  }
  .verdict-banner {
    background: #F8FAFC;
    border-left: 4px solid #E05A47;
    border-top: 1px solid #E2E8F0;
    border-right: 1px solid #E2E8F0;
    border-bottom: 1px solid #E2E8F0;
    border-radius: 6px;
    padding: 0.55rem 0.9rem;
    margin: 0 0 0.65rem 0;
    font-size: 0.91rem;
    line-height: 1.4;
    color: #1E293B;
  }
  .section-finding {
    font-size: 1.02rem;
    font-weight: 600;
    color: #1E293B;
    margin: 0.25rem 0 0.35rem 0;
    line-height: 1.35;
  }
  .subsection-label {
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: #475569;
    margin: 0.35rem 0 0.15rem 0;
  }
  .city-gap-card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 0.65rem 0.85rem;
    margin-bottom: 0.5rem;
  }
  .city-gap-title {
    font-size: 0.84rem;
    font-weight: 600;
    color: #475569;
    margin-bottom: 0.15rem;
  }
  .city-gap-val {
    font-size: 1.35rem;
    font-weight: 700;
    line-height: 1.2;
  }
  .city-gap-sub {
    font-size: 0.8rem;
    color: #475569;
    margin-top: 0.15rem;
  }
  [data-testid="stMetricValue"] {
    font-size: 1.45rem;
    color: #1E293B;
  }
  [data-testid="stMetricLabel"] {
    font-size: 0.85rem;
    color: #475569;
  }
  div[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stMetricValue"] {
    font-size: 1.75rem;
    font-weight: 700;
  }
</style>
"""


def _fmt_signed_num(val: float, decimals: int = 2) -> str:
    """Format a signed number using proper Unicode minus (−)."""
    rounded = round(float(val), decimals)
    if rounded == 0:
        return f"{0:.{decimals}f}"
    if rounded < 0:
        return f"−{abs(rounded):,.{decimals}f}"
    return f"+{rounded:,.{decimals}f}"


def _fmt_pct(val: float, decimals: int = 2, signed: bool = True) -> str:
    """Format a percentage with proper Unicode minus (−)."""
    rounded = round(float(val), decimals)
    if rounded == 0:
        return f"{0:.{decimals}f}%"
    if rounded < 0:
        return f"−{abs(rounded):.{decimals}f}%"
    return f"+{rounded:.{decimals}f}%" if signed else f"{rounded:.{decimals}f}%"


def _fmt_p(val: float) -> str:
    return "<0.0001" if float(val) < 0.0001 else f"{float(val):.4f}"


def _format_itt_table(df: pd.DataFrame) -> pd.DataFrame:
    """Format ITT results table with plain-English headers and clean units."""
    rows = []
    for _, r in df.iterrows():
        unit = str(r["unit"])
        if unit == "proportion":
            ctrl = f"{100.0 * r['control_mean']:.2f}%"
            trt = f"{100.0 * r['treatment_mean']:.2f}%"
            diff = _fmt_pct(100.0 * r["abs_diff"], decimals=2, signed=True).replace("%", " pp")
            ci_lo = _fmt_pct(100.0 * r["ci_low"], decimals=2, signed=True).replace("%", " pp")
            ci_hi = _fmt_pct(100.0 * r["ci_high"], decimals=2, signed=True).replace("%", " pp")
        elif "INR" in unit:
            ctrl = charts.fmt_inr(r["control_mean"], decimals=2, signed=(r["control_mean"] < 0))
            trt = charts.fmt_inr(r["treatment_mean"], decimals=2, signed=(r["treatment_mean"] < 0))
            diff = charts.fmt_inr(r["abs_diff"], decimals=2, signed=True)
            ci_lo = charts.fmt_inr(r["ci_low"], decimals=2, signed=True)
            ci_hi = charts.fmt_inr(r["ci_high"], decimals=2, signed=True)
        else:
            ctrl = f"{r['control_mean']:.3f}"
            trt = f"{r['treatment_mean']:.3f}"
            diff = _fmt_signed_num(r["abs_diff"], decimals=3)
            ci_lo = _fmt_signed_num(r["ci_low"], decimals=3)
            ci_hi = _fmt_signed_num(r["ci_high"], decimals=3)

        lift_display = (
            "— (neg. base)"
            if float(r["control_mean"]) <= 0
            else _fmt_pct(r["lift_pct"], decimals=2, signed=True)
        )
        rows.append(
            {
                "Metric": str(r["metric"]),
                "Control": ctrl,
                "Free Delivery": trt,
                "Abs. Diff": diff,
                "Lift (%)": lift_display,
                "95% CI Low": ci_lo,
                "95% CI High": ci_hi,
                "p-value": _fmt_p(r["p_value"]),
            }
        )
    return pd.DataFrame(rows)


def _format_did_table(df: pd.DataFrame) -> pd.DataFrame:
    """Format DiD results table cleanly with proper INR & Unicode minus signs."""
    rows = []
    for _, r in df.iterrows():
        outcome = str(r["outcome"])
        is_inr = "INR" in outcome
        if is_inr:
            pre_m = charts.fmt_inr(r["pre_control_mean"], decimals=2)
            est = charts.fmt_inr(r["did_estimate"], decimals=2, signed=True)
            ci_lo = charts.fmt_inr(r["ci_low"], decimals=2, signed=True)
            ci_hi = charts.fmt_inr(r["ci_high"], decimals=2, signed=True)
        else:
            pre_m = f"{r['pre_control_mean']:.3f}"
            est = _fmt_signed_num(r["did_estimate"], decimals=4)
            ci_lo = _fmt_signed_num(r["ci_low"], decimals=4)
            ci_hi = _fmt_signed_num(r["ci_high"], decimals=4)

        rows.append(
            {
                "Outcome": outcome,
                "Pre-Launch Control Mean": pre_m,
                "DiD Estimate": est,
                "Lift vs. Pre (%)": _fmt_pct(r["lift_vs_pre_ctrl_pct"], decimals=2, signed=True),
                "95% CI Low": ci_lo,
                "95% CI High": ci_hi,
                "p-value": _fmt_p(r["p_value"]),
            }
        )
    return pd.DataFrame(rows)


def _format_obs_table(df: pd.DataFrame) -> pd.DataFrame:
    """Format observational comparison table with plain-English cohort labels."""
    out = df.copy()
    out["Group"] = out["is_night_adopter"].map({0: "Never ordered at night", 1: "Ordered at night"})
    out["Period"] = out["period"].map({"pre": "Pre (W1–W8)", "post": "Post (W9–W16)"})
    out = out.sort_values(["is_night_adopter", "period"], ascending=[False, False])
    return pd.DataFrame(
        {
            "Group": out["Group"],
            "Period": out["Period"],
            "Users": out["users"].map(lambda v: f"{int(v):,}"),
            "Mean Day Orders / User": out["mean_day_orders"].map(lambda v: f"{float(v):.3f}"),
            "Mean Day GMV / User": out["mean_day_gmv"].map(lambda v: charts.fmt_inr(v, decimals=2)),
            "Mean Day Var. Margin / User": out["mean_day_var_margin"].map(lambda v: charts.fmt_inr(v, decimals=2)),
        }
    )


def _format_backtest_table(df: pd.DataFrame) -> pd.DataFrame:
    """Format forecast holdout backtest metrics with clean model names and 1-decimal MAPE."""
    return pd.DataFrame(
        {
            "Model": df["model"].map(lambda m: charts.MODEL_DISPLAY_NAMES.get(m, str(m))),
            "MAE (orders/day)": df["mae"].map(lambda v: f"{float(v):.1f}"),
            "RMSE (orders/day)": df["rmse"].map(lambda v: f"{float(v):.1f}"),
            "Error (MAPE)": df["mape_pct"].map(lambda v: f"{float(v):.1f}%"),
            "80% PI Coverage": df["pi80_coverage_pct"].map(lambda v: f"{float(v):.1f}%"),
            "95% PI Coverage": df["pi95_coverage_pct"].map(lambda v: f"{float(v):.1f}%"),
        }
    )


def _format_balance_table(df: pd.DataFrame) -> pd.DataFrame:
    """Format pre-launch covariate balance table with plain-English headers."""
    rows = []
    for _, r in df.iterrows():
        metric = str(r["covariate"])
        if "INR" in metric:
            ctrl = charts.fmt_inr(r["control_mean"], decimals=2)
            trt = charts.fmt_inr(r["treatment_mean"], decimals=2)
        elif "days" in metric:
            ctrl = f"{float(r['control_mean']):.1f}"
            trt = f"{float(r['treatment_mean']):.1f}"
        else:
            ctrl = f"{float(r['control_mean']):.3f}"
            trt = f"{float(r['treatment_mean']):.3f}"
        rows.append(
            {
                "Metric": metric,
                "Control": ctrl,
                "Free Delivery": trt,
                "Std. Diff (SMD)": _fmt_signed_num(r["smd"], decimals=4),
                "Balanced (|SMD| < 0.05)": "Yes" if bool(r["balanced_smd_lt_005"]) else "No",
                "p-value": _fmt_p(r["p_value"]),
            }
        )
    return pd.DataFrame(rows)


def _format_sla_weekly_table(df: pd.DataFrame) -> pd.DataFrame:
    """Format weekly night delivery speed & SLA table with plain-English headers."""
    return pd.DataFrame(
        {
            "Week": df["week_num"].map(lambda w: f"W{int(w)}"),
            "Night Orders": df["night_orders"].map(lambda v: f"{int(v):,}"),
            "Avg. Delivery (min)": df["avg_delivered_minutes"].map(lambda v: f"{float(v):.2f}"),
            "On-Time (%)": df["on_time_pct"].map(lambda v: f"{float(v):.2f}%"),
        }
    )


def _format_city_dn_table(df: pd.DataFrame) -> pd.DataFrame:
    """Format city × day/night summary table with clean INR signs."""
    out = df.sort_values(["day_night", "cm_per_order"], ascending=[False, True]).copy()
    return pd.DataFrame(
        {
            "City": out["city"],
            "Window": out["day_night"],
            "Orders": out["orders"].map(lambda v: f"{int(v):,}"),
            "Net Goods Margin / Ord": (out["net_goods_margin"] / out["orders"]).map(lambda v: charts.fmt_inr(v, 2)),
            "Delivery Fee / Ord": (out["delivery_fee"] / out["orders"]).map(lambda v: charts.fmt_inr(v, 2)),
            "Rider Cost / Ord": (out["rider_cost"] / out["orders"]).map(lambda v: charts.fmt_inr(v, 2)),
            "Fixed Store / Ord": (out["night_store_cost"] / out["orders"]).map(lambda v: charts.fmt_inr(v, 2)),
            "CM / Order": out["cm_per_order"].map(lambda v: charts.fmt_inr(v, 2, signed=True)),
            "Refund-Adj CM / Order": out["cm_per_order_refund_adj"].map(lambda v: charts.fmt_inr(v, 2, signed=True)),
        }
    )


@st.cache_resource
def get_duckdb_connection() -> duckdb.DuckDBPyConnection:
    """Create in-memory DuckDB loaded from compact Parquet files + small dims."""
    con = duckdb.connect(":memory:")

    delivered_p = config.ORDERS_DELIVERED_PARQUET.as_posix()
    refunds_p = config.ORDERS_REFUNDS_PARQUET.as_posix()
    spine_p = config.STORE_NIGHT_SPINE_PARQUET.as_posix()
    stores_c = config.RAW_STORES_CSV.as_posix()
    rider_c = config.RAW_RIDER_COST_CSV.as_posix()

    con.execute(f"CREATE TABLE orders_delivered_clean AS SELECT * FROM read_parquet('{delivered_p}')")
    con.execute(f"CREATE TABLE orders_refunds_clean AS SELECT * FROM read_parquet('{refunds_p}')")
    con.execute(f"CREATE TABLE store_night_spine AS SELECT * FROM read_parquet('{spine_p}')")
    con.execute(f"CREATE TABLE dim_stores AS SELECT store_id, city, CAST(night_enabled AS BOOLEAN) AS night_enabled FROM read_csv_auto('{stores_c}', header=TRUE)")
    con.execute(f"CREATE TABLE dim_rider_cost AS SELECT CAST(hour AS INTEGER) AS hour, CAST(rider_cost_per_order AS DOUBLE) AS rider_cost_per_order FROM read_csv_auto('{rider_c}', header=TRUE)")

    gm_rate = config.GROSS_MARGIN_RATE
    pkg_cost = config.PACKAGING_COST_PER_ORDER

    con.execute(
        f"""
        CREATE TABLE orders_unit_economics AS
        SELECT
            o.order_id,
            o.customer_id,
            o.store_id,
            o.rider_id,
            o.city,
            o.store_night_enabled,
            o.experiment_group,
            o.ts_ist,
            o.order_date_ist,
            o.order_hour_ist,
            o.week_num,
            o.is_post_launch,
            o.is_night,
            CASE WHEN o.is_night THEN 'Night' ELSE 'Day' END AS day_night,
            o.hour_band,
            o.promo_code,
            o.promised_minutes,
            o.delivered_minutes,
            o.is_on_time,
            o.is_on_time_strict,
            o.gmv,
            COALESCE(r.refund_gmv, 0.0) AS refund_amount,
            o.gmv + COALESCE(r.refund_gmv, 0.0) AS net_gmv,
            o.discount,
            {gm_rate} * (o.gmv - o.discount) AS net_goods_margin,
            o.delivery_fee,
            {gm_rate} * (o.gmv - o.discount) + o.delivery_fee AS net_revenue,
            rc.rider_cost_per_order AS rider_cost,
            {pkg_cost} AS packaging_cost,
            ({gm_rate} * (o.gmv - o.discount) + o.delivery_fee)
                - rc.rider_cost_per_order - {pkg_cost} AS contribution_margin_pre_fixed,
            CASE
                WHEN o.is_post_launch AND o.is_night THEN COALESCE(sp.fixed_cost_per_order, 0.0)
                ELSE 0.0
            END AS night_store_cost_allocated,
            ({gm_rate} * (o.gmv - o.discount) + o.delivery_fee)
                - rc.rider_cost_per_order - {pkg_cost}
                - CASE
                    WHEN o.is_post_launch AND o.is_night THEN COALESCE(sp.fixed_cost_per_order, 0.0)
                    ELSE 0.0
                  END AS contribution_margin,
            ({gm_rate} * (o.gmv - o.discount) + o.delivery_fee)
                - rc.rider_cost_per_order - {pkg_cost}
                - CASE
                    WHEN o.is_post_launch AND o.is_night THEN COALESCE(sp.fixed_cost_per_order, 0.0)
                    ELSE 0.0
                  END
                - {gm_rate} * ABS(COALESCE(r.refund_gmv, 0.0)) AS contribution_margin_refund_adj
        FROM orders_delivered_clean o
        JOIN dim_rider_cost rc ON o.order_hour_ist = rc.hour
        LEFT JOIN orders_refunds_clean r ON o.order_id = r.base_order_id
        LEFT JOIN store_night_spine sp
            ON o.store_id = sp.store_id
           AND o.order_date_ist = sp.night_date
           AND o.is_post_launch
           AND o.is_night
        """
    )
    return con


@st.cache_data
def load_precomputed_artifacts() -> dict:
    """Load compact precomputed analysis CSVs/JSONs from data/processed/."""
    return {
        "exp_meta": json.loads((config.PROCESSED_DIR / "exp_summary.json").read_text(encoding="utf-8")),
        "exp_balance": pd.read_csv(config.PROCESSED_DIR / "exp_balance.csv"),
        "exp_itt": pd.read_csv(config.PROCESSED_DIR / "exp_itt_results.csv"),
        "exp_novelty": pd.read_csv(config.PROCESSED_DIR / "exp_novelty_weekly.csv"),
        "exp_city_het": pd.read_csv(config.PROCESSED_DIR / "exp_city_heterogeneity.csv"),
        "exp_sla_wk": pd.read_csv(config.PROCESSED_DIR / "exp_sutva_sla_weekly.csv"),
        "did_meta": json.loads((config.PROCESSED_DIR / "did_summary.json").read_text(encoding="utf-8")),
        "did_results": pd.read_csv(config.PROCESSED_DIR / "did_results.csv"),
        "did_obs": pd.read_csv(config.PROCESSED_DIR / "did_observational_summary.csv"),
        "did_event": pd.read_csv(config.PROCESSED_DIR / "did_event_study.csv"),
        "fc_meta": json.loads((config.PROCESSED_DIR / "forecast_summary.json").read_text(encoding="utf-8")),
        "fc_bt": pd.read_csv(config.PROCESSED_DIR / "forecast_backtest_metrics.csv"),
        "fc_bt_daily": pd.read_csv(config.PROCESSED_DIR / "forecast_backtest_daily.csv"),
        "fc_total": pd.read_csv(config.PROCESSED_DIR / "forecast_28d_total.csv"),
        "fc_city": pd.read_csv(config.PROCESSED_DIR / "forecast_28d_city.csv"),
    }


def _render_finding(text: str) -> None:
    st.markdown(f"<div class='section-finding'>{text}</div>", unsafe_allow_html=True)


def main() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    con = get_duckdb_connection()
    art = load_precomputed_artifacts()
    filters = render_sidebar_filters()
    where_sql = filters.build_where_clause("u")

    # Level 1: Tight Page Title (no emoji)
    st.markdown("<div class='page-title'>Zippto Night Owl — Executive Analytics</div>", unsafe_allow_html=True)
    st.markdown(
        "<div class='page-subtitle'>Cleaned IST data (W1–W16: 2026-08-03 to 2026-11-22) · "
        "Default filter: Post-Launch <b>W9–W16</b></div>",
        unsafe_allow_html=True,
    )

    # Executive Verdict Banner directly above KPIs/tabs
    st.markdown(
        "<div class='verdict-banner'>"
        "<b>Verdict: End free night delivery. Keep Bengaluru at ₹25, watch Mumbai, "
        "and consolidate or pause Hyderabad and Gurugram.</b><br/>"
        "Nights lose <b>₹21.52</b> per order. In a ₹25-fee scenario with 7% fewer orders, "
        "Bengaluru stays above break-even (<b>41.8</b> vs 37.1 orders per store-night), "
        "while Mumbai barely does (<b>37.3</b>)."
        "</div>",
        unsafe_allow_html=True,
    )

    # KPI Hierarchy: Primary Night vs Day CM/Order + 5 secondary metrics (tooltips hold exact details)
    kpis = compute_kpis(con, where_sql)
    render_kpi_strip(kpis)

    # Shared filtered City × Day/Night query for Overview & Unit Economics
    city_dn = con.execute(
        f"""
        SELECT
            city, day_night, COUNT(*) AS orders,
            SUM(net_goods_margin) AS net_goods_margin,
            SUM(delivery_fee) AS delivery_fee,
            SUM(rider_cost) AS rider_cost,
            SUM(packaging_cost) AS packaging_cost,
            SUM(night_store_cost_allocated) AS night_store_cost,
            SUM(contribution_margin) AS contribution_margin,
            SUM(contribution_margin) / NULLIF(COUNT(*), 0) AS cm_per_order,
            SUM(contribution_margin_refund_adj) AS contribution_margin_refund_adj,
            SUM(contribution_margin_refund_adj) / NULLIF(COUNT(*), 0) AS cm_per_order_refund_adj
        FROM orders_unit_economics u
        WHERE {where_sql}
        GROUP BY city, day_night
        """
    ).df()

    tabs = st.tabs(
        [
            "Overview",
            "Unit Economics",
            "Experiment Readout",
            "Daytime Halo",
            "4-Week Forecast",
            "Store Drill-Down",
            "Ask the Data",
        ]
    )

    # ── Tab 1: Overview ──────────────────────────────────────────────────────
    with tabs[0]:
        if not city_dn.empty and {"Night", "Day"}.issubset(set(city_dn["day_night"])):
            n_df = city_dn[city_dn["day_night"] == "Night"]
            d_df = city_dn[city_dn["day_night"] == "Day"]
            n_cm = float(n_df["contribution_margin"].sum() / n_df["orders"].sum())
            d_cm = float(d_df["contribution_margin"].sum() / d_df["orders"].sum())
            n_rider = float(n_df["rider_cost"].sum() / n_df["orders"].sum())
            n_fixed = float(n_df["night_store_cost"].sum() / n_df["orders"].sum())
            n_cm_phrase = (
                f"lose ₹{abs(n_cm):.2f}" if n_cm < 0 else f"earn ₹{n_cm:.2f}"
            )
            d_cm_phrase = (
                f"lose ₹{abs(d_cm):.2f}" if d_cm < 0 else f"earn ₹{d_cm:.2f}"
            )
            _render_finding(
                f"Night orders {n_cm_phrase}/order vs. daytime orders that {d_cm_phrase}/order, "
                f"weighed down by {charts.fmt_inr(n_rider, 2)} rider cost and "
                f"{charts.fmt_inr(n_fixed, 2)} allocated fixed store cost."
            )
            st.plotly_chart(charts.fig_margin_waterfall(city_dn), width="stretch")
        else:
            st.info("Select both Night and Day hour bands post-launch to view the side-by-side waterfall.")

        # Always show full W1–W16 trend on Overview (respecting city, hour band & experiment filters)
        # so the W9 launch marker sits cleanly in the middle rather than clipped to the left axis.
        wk_clauses = []
        safe_cities = [c for c in filters.cities if c in config.CANONICAL_CITIES]
        if safe_cities and len(safe_cities) < len(config.CANONICAL_CITIES):
            quoted_c = ", ".join(f"'{c}'" for c in safe_cities)
            wk_clauses.append(f"u.city IN ({quoted_c})")
        elif not safe_cities:
            wk_clauses.append("1 = 0")
        safe_bands = [b for b in filters.hour_bands if b in config.HOUR_BAND_ORDER]
        if safe_bands and len(safe_bands) < len(config.HOUR_BAND_ORDER):
            quoted_b = ", ".join(f"'{b}'" for b in safe_bands)
            wk_clauses.append(f"u.hour_band IN ({quoted_b})")
        elif not safe_bands:
            wk_clauses.append("1 = 0")
        if filters.experiment_group in ("free_delivery", "control"):
            wk_clauses.append(f"u.experiment_group = '{filters.experiment_group}'")
        wk_where_sql = " AND ".join(wk_clauses) if wk_clauses else "1 = 1"

        week_df = con.execute(
            f"""
            SELECT week_num, day_night, COUNT(*) AS orders, SUM(net_gmv) AS net_gmv
            FROM orders_unit_economics u
            WHERE {wk_where_sql}
            GROUP BY week_num, day_night
            ORDER BY week_num
            """
        ).df()
        if not week_df.empty:
            st.plotly_chart(charts.fig_weekly_trend(week_df), width="stretch")
            if filters.week_min != 1 or filters.week_max != 16:
                st.caption("Showing full W1–W16 weekly trend (City, Hour Band, and Experiment filters still apply) so the W9 launch line has full pre-launch context.")

    # ── Tab 2: Unit Economics ────────────────────────────────────────────────
    with tabs[1]:
        if not city_dn.empty and "Night" in set(city_dn["day_night"]):
            n_only = city_dn[city_dn["day_night"] == "Night"].sort_values("cm_per_order", ascending=True)
            worst = n_only.iloc[0]
            best = n_only.iloc[-1]
            _render_finding(
                f"Every filtered city loses money at night overall — ranging from "
                f"{best['city']} ({charts.fmt_inr(best['cm_per_order'], 2, signed=True)}/order) down to "
                f"{worst['city']} ({charts.fmt_inr(worst['cm_per_order'], 2, signed=True)}/order)."
            )
        else:
            _render_finding("Hourly and city unit economics across your filtered selection.")

        city_hb = con.execute(
            f"""
            SELECT
                city, hour_band, COUNT(*) AS orders,
                SUM(contribution_margin) / NULLIF(COUNT(*), 0) AS cm_per_order
            FROM orders_unit_economics u
            WHERE {where_sql}
            GROUP BY city, hour_band
            """
        ).df()

        # Stacked FULL-WIDTH charts (heatmap then Night CM by city)
        if not city_hb.empty:
            st.plotly_chart(charts.fig_city_hour_heatmap(city_hb), width="stretch")

        if not city_dn.empty and "Night" in set(city_dn["day_night"]):
            st.plotly_chart(charts.fig_night_cm_by_city(city_dn), width="stretch")
        else:
            st.info("Include `Night (00:00–04:00)` post-launch to view night CM/order by city.")

        st.plotly_chart(
            charts.fig_breakeven_leverage(art["exp_city_het"], art["exp_meta"]["breakeven_overall"]),
            width="stretch",
        )

        if not city_dn.empty:
            with st.expander("Detail Table: City × Day/Night Unit Economics", expanded=False):
                st.dataframe(_format_city_dn_table(city_dn), width="stretch", hide_index=True)

    # ── Tab 3: Experiment Readout ────────────────────────────────────────────
    with tabs[2]:
        st.caption(FULL_POP_CAPTION)
        itt_df = art["exp_itt"]
        ord_row = itt_df.loc[itt_df["metric"].str.contains("Night orders / assigned user", regex=False)].iloc[0]
        vm_row = itt_df.loc[itt_df["metric"].str.contains("Night variable margin / assigned user", regex=False)].iloc[0]
        _render_finding(
            f"Free delivery lifted night orders {_fmt_pct(ord_row['lift_pct'], 2)} overall "
            f"(decaying from +36.6% in W9 to 0.0% by W16) while cutting night variable margin/user "
            f"{_fmt_pct(vm_row['lift_pct'], 2)}."
        )

        srm = art["exp_meta"]["srm"]
        b_cols = st.columns(3)
        b_cols[0].success(f"**SRM Clean** — p = {srm['p_value']:.3f} ({srm['n_free_delivery']:,} vs {srm['n_control']:,})")
        b_cols[1].success(f"**City Balance Clean** — p = {art['exp_meta']['city_balance_p_value']:.3f}")
        b_cols[2].success("**Compliance 100%** — ₹0 (free delivery) vs ₹25 (control)")

        st.plotly_chart(
            charts.fig_novelty_curve(art["exp_novelty"], art["exp_meta"]["novelty_trend"]),
            width="stretch",
        )

        with st.expander("Detail Table: Primary ITT Effects (All 42,000 Assigned Users, W9–W16)", expanded=False):
            st.dataframe(_format_itt_table(itt_df), width="stretch", hide_index=True)

        with st.expander("Balance checks and delivery speed", expanded=False):
            st.markdown("**Pre-Launch Covariate Balance (W1–W8)**")
            st.dataframe(_format_balance_table(art["exp_balance"]), width="stretch", hide_index=True)
            st.markdown("**Weekly Night Delivery Speed & On-Time % (W9–W16)**")
            st.dataframe(_format_sla_weekly_table(art["exp_sla_wk"]), width="stretch", hide_index=True)

    # ── Tab 4: Daytime Halo ──────────────────────────────────────────────────
    with tabs[3]:
        st.caption(FULL_POP_CAPTION)

        # Part 1: Observational (Brief Question)
        obs = art["did_obs"]
        ad_pre = float(obs.loc[(obs["is_night_adopter"] == 1) & (obs["period"] == "pre"), "mean_day_orders"].iloc[0])
        ad_post = float(obs.loc[(obs["is_night_adopter"] == 1) & (obs["period"] == "post"), "mean_day_orders"].iloc[0])
        na_pre = float(obs.loc[(obs["is_night_adopter"] == 0) & (obs["period"] == "pre"), "mean_day_orders"].iloc[0])
        na_post = float(obs.loc[(obs["is_night_adopter"] == 0) & (obs["period"] == "post"), "mean_day_orders"].iloc[0])

        st.markdown("<div class='subsection-label'>Observational Check (Brief Question)</div>", unsafe_allow_html=True)
        _render_finding("No sign that night users order more during the day (observational).")
        o_cols = st.columns(2)
        with o_cols[0]:
            st.metric("Ordered at night (8,968 users)", f"{ad_pre:.3f} → {ad_post:.3f}")
            st.caption(f"{_fmt_signed_num(ad_post - ad_pre, 3)} day orders/user")
        with o_cols[1]:
            st.metric("Never ordered at night (33,032 users)", f"{na_pre:.3f} → {na_post:.3f}")
            st.caption(f"{_fmt_signed_num(na_post - na_pre, 3)} day orders/user")

        st.markdown("<hr style='margin: 0.7rem 0; border-color: #E2E8F0;'>", unsafe_allow_html=True)

        # Part 2: Causal DiD (Free Delivery vs. Control)
        did_all = art["did_results"]
        did_main = did_all[did_all["spec"].str.startswith("Main")].reset_index(drop=True)
        did_fe = did_all[did_all["spec"].str.startswith("Robustness")].reset_index(drop=True)
        pt = art["did_meta"]["parallel_trends_test"]
        did_ord = did_main.iloc[0]
        did_vm = did_main.iloc[2]

        trt_night_ord = float(
            art["exp_itt"].loc[art["exp_itt"]["metric"].str.contains("Night orders / assigned user", regex=False), "treatment_mean"].iloc[0]
        )
        waived_fee_per_user = trt_night_ord * 25.0

        st.markdown("<div class='subsection-label'>Causal DiD (Free Delivery vs. Control)</div>", unsafe_allow_html=True)
        _render_finding(
            f"Waiving the night delivery fee shows no significant daytime order lift "
            f"({_fmt_signed_num(did_ord['did_estimate'], 3)}/user, p = {did_ord['p_value']:.3f} NS), "
            f"and its {charts.fmt_inr(did_vm['did_estimate'], 2, signed=True)} 8-week daytime margin lift "
            f"falls short of the ~{charts.fmt_inr(waived_fee_per_user, 2)} ({trt_night_ord:.2f} × ₹25) fee waived per treated user."
        )
        st.caption(
            "Scope note: This causal DiD measures the daytime halo of **waiving the night delivery fee** "
            "(free delivery vs. ₹25 control), **not** the effect of launching night operations itself."
        )

        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Pre-Launch Gap Test (W1–W7 vs W8)", f"p = {pt['p_value']:.3f}")
            st.caption("No significant pre-launch gap")
        with c2:
            st.metric("DiD: Daytime Orders / User", _fmt_signed_num(did_ord["did_estimate"], 4))
            st.caption(f"p = {did_ord['p_value']:.3f} (not significant)")
        with c3:
            st.metric("DiD: Daytime Var. Margin / User", charts.fmt_inr(did_vm["did_estimate"], 2, signed=True))
            st.caption(f"p = {did_vm['p_value']:.3f} · vs. ~{charts.fmt_inr(waived_fee_per_user, 2)} fee waived")

        st.plotly_chart(charts.fig_did_event_study(art["did_event"], pt), width="stretch")

        with st.expander("Detail Table: Primary DiD Outcomes (3 Main Rows)", expanded=False):
            st.dataframe(_format_did_table(did_main), width="stretch", hide_index=True)

        with st.expander("Robustness Checks: City Fixed-Effects & Observational Table", expanded=False):
            st.markdown("**City Fixed-Effects DiD Robustness**")
            st.dataframe(_format_did_table(did_fe), width="stretch", hide_index=True)
            st.markdown("**Observational Cohort Comparison (Non-Causal)**")
            st.dataframe(_format_obs_table(obs), width="stretch", hide_index=True)

    # ── Tab 5: 4-Week Forecast ───────────────────────────────────────────────
    with tabs[4]:
        st.caption(FULL_POP_CAPTION)
        fc_meta = art["fc_meta"]
        be_opsn = float(fc_meta["breakeven_control_25_orders_per_store_night"])
        avg_daily = float(fc_meta["avg_daily_forecast_orders"])
        be_daily = be_opsn * 16.0
        _render_finding(
            f"Projected W17–W20 demand averages {avg_daily:.0f} orders/day — "
            f"~{be_daily - avg_daily:.0f}/day short of the {be_daily:.0f}/day ₹25-fee break-even; "
            "only Bengaluru and Mumbai clear 37.1 orders/store-night."
        )

        # City Split FIRST (green positive, red negative, Mumbai labeled marginal cushion)
        st.markdown("<div class='subsection-label'>Projected City Split vs. 37.1 ₹25-Fee Break-Even (Orders / Store-Night)</div>", unsafe_allow_html=True)
        city_proj = (
            art["fc_city"]
            .groupby("city", as_index=False)["orders_per_store_night"]
            .mean()
            .assign(gap_vs_be=lambda d: d["orders_per_store_night"] - be_opsn)
            .sort_values("gap_vs_be", ascending=False)
            .reset_index(drop=True)
        )
        g_cols = st.columns(len(city_proj))
        for idx, r in city_proj.iterrows():
            gap = float(r["gap_vs_be"])
            city_name = str(r["city"])
            opsn_val = float(r["orders_per_store_night"])
            color = "#15803D" if gap >= 0 else "#B91C1C"
            note = "Marginal cushion" if city_name == "Mumbai" else ("Above break-even" if gap >= 0 else "Below break-even")
            with g_cols[idx]:
                st.markdown(
                    f"<div class='city-gap-card'>"
                    f"<div class='city-gap-title'>{city_name}</div>"
                    f"<div class='city-gap-val' style='color:{color};'>{_fmt_signed_num(gap, 1)}</div>"
                    f"<div class='city-gap-sub'>{opsn_val:.1f} / store-night · <i>{note}</i></div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

        hist_df = con.execute(
            """
            SELECT order_date_ist AS night_date, COUNT(*) AS night_orders
            FROM orders_unit_economics
            WHERE is_post_launch = TRUE AND is_night = TRUE
            GROUP BY order_date_ist
            ORDER BY order_date_ist
            """
        ).df()
        st.plotly_chart(
            charts.fig_forecast_fan(hist_df, art["fc_bt_daily"], art["fc_total"], fc_meta["winning_model"]),
            width="stretch",
        )

        with st.expander("Detail Table: Holdout Backtest Metrics (Train D1–42, Test D43–56)", expanded=False):
            st.dataframe(_format_backtest_table(art["fc_bt"]), width="stretch", hide_index=True)

    # ── Tab 6: Store Drill-Down ──────────────────────────────────────────────
    with tabs[5]:
        render_store_drilldown(con, filters.cities)

    # ── Tab 7: Ask the Data ──────────────────────────────────────────────────
    with tabs[6]:
        st.caption(FULL_POP_CAPTION)
        render_sql_chat_tab(con)


if __name__ == "__main__":
    main()
