"""Mandatory 6-KPI Header Strip matching Phase 2 SQL outputs."""

from __future__ import annotations

import duckdb
import streamlit as st


def compute_kpis(con: duckdb.DuckDBPyConnection, where_sql: str) -> dict[str, float]:
    """Compute the 6 mandatory KPIs + refund-adjusted CM on filtered orders."""
    row = con.execute(
        f"""
        WITH filtered AS (
            SELECT *
            FROM orders_unit_economics u
            WHERE {where_sql}
        ),
        cust_counts AS (
            SELECT
                customer_id,
                COUNT(*) AS n_orders
            FROM filtered
            GROUP BY customer_id
        )
        SELECT
            COUNT(*) AS orders,
            COALESCE(SUM(gmv), 0.0) AS gross_gmv,
            COALESCE(SUM(net_gmv), 0.0) AS net_gmv,
            COALESCE(AVG(gmv), 0.0) AS aov,
            COALESCE(SUM(contribution_margin) / NULLIF(COUNT(*), 0), 0.0) AS cm_per_order,
            COALESCE(SUM(contribution_margin_refund_adj) / NULLIF(COUNT(*), 0), 0.0) AS cm_per_order_refund_adj,
            COALESCE(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 0.0) AS on_time_pct,
            COALESCE((SELECT 100.0 * AVG(CASE WHEN n_orders >= 2 THEN 1.0 ELSE 0.0 END) FROM cust_counts), 0.0) AS repeat_rate_pct
        FROM filtered
        """
    ).fetchone()
    return {
        "orders": int(row[0]),
        "gross_gmv": float(row[1]),
        "net_gmv": float(row[2]),
        "aov": float(row[3]),
        "cm_per_order": float(row[4]),
        "cm_per_order_refund_adj": float(row[5]),
        "on_time_pct": float(row[6]),
        "repeat_rate_pct": float(row[7]),
    }


def render_kpi_strip(kpis: dict[str, float]) -> None:
    """Render all 6 mandatory KPI cards: Orders, GMV, AOV, Margin/order, Repeat rate, On-time %."""
    cols = st.columns(6)
    cols[0].metric("Orders", f"{kpis['orders']:,}")
    cols[1].metric(
        "Net GMV",
        f"₹{kpis['net_gmv'] / 1e6:,.2f}M",
        help=f"Exact Net GMV: ₹{kpis['net_gmv']:,.2f} | Gross GMV: ₹{kpis['gross_gmv']:,.2f}",
    )
    cols[2].metric("AOV", f"₹{kpis['aov']:,.2f}")
    cols[3].metric(
        "Margin / Order",
        f"₹{kpis['cm_per_order']:+.2f}",
        help=f"Refund-adjusted sensitivity: ₹{kpis['cm_per_order_refund_adj']:+.2f}/order",
    )
    cols[4].metric("Repeat Rate", f"{kpis['repeat_rate_pct']:.2f}%")
    cols[5].metric("On-Time %", f"{kpis['on_time_pct']:.2f}%")
    st.caption(
        f"Exact Net GMV: **₹{kpis['net_gmv']:,.2f}** (Gross GMV: ₹{kpis['gross_gmv']:,.2f}) · "
        f"Refund-adjusted CM/order: **₹{kpis['cm_per_order_refund_adj']:+.2f}**"
    )
