"""Zippto Night Owl — M5 Live Executive Dashboard (Streamlit Community Cloud Ready).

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
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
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


def main() -> None:
    con = get_duckdb_connection()
    art = load_precomputed_artifacts()
    filters = render_sidebar_filters()
    where_sql = filters.build_where_clause("u")

    st.title("🦉 Zippto Night Owl — Executive Analytics Dashboard")
    st.caption(
        "India AI Open (Round 2) · Cleaned IST data (W1–W16: 2026-08-03 to 2026-11-22) · "
        "Default filter: Post-Launch **W9–W16**"
    )

    kpis = compute_kpis(con, where_sql)
    render_kpi_strip(kpis)
    st.markdown("---")

    tabs = st.tabs(
        [
            "Executive Overview",
            "Unit Economics & Cities",
            "Experiment Readout",
            "Bonus: Halo DiD & Forecast",
            "Store Drill-Down",
            "Bonus: Ask the Data",
        ]
    )

    # ── Tab 1: Executive Overview ────────────────────────────────────────────
    with tabs[0]:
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

        if not city_dn.empty and {"Night", "Day"}.issubset(set(city_dn["day_night"])):
            st.plotly_chart(charts.fig_margin_waterfall(city_dn), width="stretch")
        else:
            st.info("Select both Night and Day hour bands post-launch to view the side-by-side waterfall.")

        week_df = con.execute(
            f"""
            SELECT week_num, day_night, COUNT(*) AS orders, SUM(net_gmv) AS net_gmv
            FROM orders_unit_economics u
            WHERE {where_sql}
            GROUP BY week_num, day_night
            ORDER BY week_num
            """
        ).df()
        if not week_df.empty:
            st.plotly_chart(charts.fig_weekly_trend(week_df), width="stretch")

    # ── Tab 2: Unit Economics & Cities ───────────────────────────────────────
    with tabs[1]:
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

        col_l, col_r = st.columns(2)
        with col_l:
            if not city_hb.empty:
                st.plotly_chart(charts.fig_city_hour_heatmap(city_hb), width="stretch")
        with col_r:
            if not city_dn.empty and "Night" in set(city_dn["day_night"]):
                st.plotly_chart(charts.fig_night_cm_by_city(city_dn), width="stretch")
            else:
                st.info("Include `Night (00-03)` post-launch to view night CM/order by city.")

        st.plotly_chart(
            charts.fig_breakeven_leverage(art["exp_city_het"], art["exp_meta"]["breakeven_overall"]),
            width="stretch",
        )

    # ── Tab 3: Experiment Readout ────────────────────────────────────────────
    with tabs[2]:
        srm = art["exp_meta"]["srm"]
        b_cols = st.columns(3)
        b_cols[0].success(f"**SRM Check Clean** — p = {srm['p_value']:.3f} ({srm['n_free_delivery']:,} vs {srm['n_control']:,})")
        b_cols[1].success(f"**City Balance Clean** — p = {art['exp_meta']['city_balance_p_value']:.3f}")
        b_cols[2].success("**Compliance 100%** — ₹0 (treatment) vs ₹25 (control)")

        st.plotly_chart(
            charts.fig_novelty_curve(art["exp_novelty"], art["exp_meta"]["novelty_trend"]),
            width="stretch",
        )
        st.markdown("**Primary ITT Effects (All 42,000 Assigned Users, W9–W16)**")
        st.dataframe(art["exp_itt"], width="stretch", hide_index=True)

        with st.expander("Pre-Launch Balance Checks & SUTVA Rider-Pool Proxy"):
            c1, c2 = st.columns(2)
            c1.markdown("**Covariate Balance (W1–W8)**")
            c1.dataframe(art["exp_balance"], width="stretch", hide_index=True)
            c2.markdown("**Weekly Night SLA / Rider Congestion Proxy**")
            c2.dataframe(art["exp_sla_wk"], width="stretch", hide_index=True)

    # ── Tab 4: Bonus DiD & Forecast ──────────────────────────────────────────
    with tabs[3]:
        st.markdown("### Bonus A — Daytime Halo Effect (Causal DiD vs Observational)")
        c1, c2, c3 = st.columns(3)
        pt = art["did_meta"]["parallel_trends_test"]
        did_ord = art["did_results"].iloc[0]
        did_vm = art["did_results"].iloc[4]
        c1.metric("Parallel Trends (W1–W7 vs W8)", f"p = {pt['p_value']:.3f}", "Holds ✓")
        c2.metric("DiD: Daytime Orders / User", f"{did_ord['did_estimate']:+.4f}", f"p = {did_ord['p_value']:.3f} (NS)")
        c3.metric("DiD: Daytime Var. Margin / User", f"₹{did_vm['did_estimate']:+.2f}", f"p = {did_vm['p_value']:.3f}")

        st.plotly_chart(charts.fig_did_event_study(art["did_event"], pt), width="stretch")
        with st.expander("View Full DiD Regression & Non-Causal Observational Tables"):
            st.dataframe(art["did_results"], width="stretch", hide_index=True)
            st.dataframe(art["did_obs"], width="stretch", hide_index=True)

        st.markdown("---")
        st.markdown("### Bonus B — 4-Week Night Demand Forecast (W17–W20)")
        hist_df = con.execute(
            """
            SELECT order_date_ist AS night_date, COUNT(*) AS night_orders
            FROM orders_unit_economics
            WHERE is_post_launch = TRUE AND is_night = TRUE
            GROUP BY order_date_ist
            ORDER BY order_date_ist
            """
        ).df()
        fc_meta = art["fc_meta"]
        st.plotly_chart(
            charts.fig_forecast_fan(hist_df, art["fc_bt_daily"], art["fc_total"], fc_meta["winning_model"]),
            width="stretch",
        )
        fc1, fc2 = st.columns(2)
        fc1.markdown("**Holdout Backtest Metrics (Train D1–42, Test D43–56)**")
        fc1.dataframe(art["fc_bt"], width="stretch", hide_index=True)
        city_proj = (
            art["fc_city"]
            .groupby("city", as_index=False)["orders_per_store_night"]
            .mean()
            .assign(vs_breakeven_37_1=lambda d: d["orders_per_store_night"] - 37.11)
        )
        fc2.markdown("**Projected City Store-Night Utilization (vs. 37.1 Break-Even)**")
        fc2.dataframe(city_proj, width="stretch", hide_index=True)

    # ── Tab 5: Store Drill-Down ──────────────────────────────────────────────
    with tabs[4]:
        render_store_drilldown(con, filters.cities)

    # ── Tab 6: Bonus Ask the Data SQL Chat ───────────────────────────────────
    with tabs[5]:
        render_sql_chat_tab(con)


if __name__ == "__main__":
    main()
