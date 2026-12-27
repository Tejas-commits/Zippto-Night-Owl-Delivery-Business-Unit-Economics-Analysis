"""Executive KPI Header Strip matching Phase 2 SQL outputs."""

from __future__ import annotations

import duckdb
import streamlit as st

from src.charts import fmt_inr


def compute_kpis(con: duckdb.DuckDBPyConnection, where_sql: str) -> dict[str, float | int | None]:
    """Compute mandatory KPIs plus Night/Day margin splits on filtered orders."""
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
        ),
        night_cust_counts AS (
            SELECT
                customer_id,
                COUNT(*) AS n_orders
            FROM filtered
            WHERE is_night = TRUE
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
            COALESCE((SELECT 100.0 * AVG(CASE WHEN n_orders >= 2 THEN 1.0 ELSE 0.0 END) FROM cust_counts), 0.0) AS repeat_rate_pct,
            SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
            SUM(CASE WHEN is_night THEN contribution_margin ELSE 0.0 END) / NULLIF(SUM(CASE WHEN is_night THEN 1 ELSE 0 END), 0) AS night_cm_per_order,
            SUM(CASE WHEN is_night THEN contribution_margin_refund_adj ELSE 0.0 END) / NULLIF(SUM(CASE WHEN is_night THEN 1 ELSE 0 END), 0) AS night_cm_refund_adj,
            (SELECT 100.0 * AVG(CASE WHEN n_orders >= 2 THEN 1.0 ELSE 0.0 END) FROM night_cust_counts) AS night_repeat_rate_pct,
            SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS day_orders,
            SUM(CASE WHEN NOT is_night THEN contribution_margin ELSE 0.0 END) / NULLIF(SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END), 0) AS day_cm_per_order,
            SUM(CASE WHEN NOT is_night THEN contribution_margin_refund_adj ELSE 0.0 END) / NULLIF(SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END), 0) AS day_cm_refund_adj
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
        "night_orders": int(row[8] or 0),
        "night_cm_per_order": float(row[9]) if row[9] is not None else None,
        "night_cm_refund_adj": float(row[10]) if row[10] is not None else None,
        "night_repeat_rate_pct": float(row[11]) if row[11] is not None else None,
        "day_orders": int(row[12] or 0),
        "day_cm_per_order": float(row[13]) if row[13] is not None else None,
        "day_cm_refund_adj": float(row[14]) if row[14] is not None else None,
    }


def render_kpi_strip(kpis: dict[str, float | int | None]) -> None:
    """Render primary Night vs Day CM cards above compact secondary KPIs."""
    # Row 1: Primary unit-economics margin comparison
    p_cols = st.columns(2)
    night_cm = kpis["night_cm_per_order"]
    night_adj = kpis["night_cm_refund_adj"]
    day_cm = kpis["day_cm_per_order"]
    day_adj = kpis["day_cm_refund_adj"]

    with p_cols[0]:
        with st.container(border=True):
            if night_cm is not None:
                st.metric(
                    "Night CM / Order",
                    fmt_inr(float(night_cm), decimals=2, signed=True),
                    help=(
                        f"{int(kpis['night_orders'] or 0):,} night orders (00:00–04:00 IST) in current filter. "
                        f"Refund-adjusted sensitivity: {fmt_inr(float(night_adj), decimals=2, signed=True)}/order."
                    ),
                )
            else:
                st.metric(
                    "Night CM / Order",
                    "—",
                    help="No night orders in current filter selection (select Night (00:00–04:00)).",
                )

    with p_cols[1]:
        with st.container(border=True):
            if day_cm is not None:
                st.metric(
                    "Day CM / Order",
                    fmt_inr(float(day_cm), decimals=2, signed=True),
                    help=(
                        f"{int(kpis['day_orders'] or 0):,} daytime orders (06–23 IST) in current filter. "
                        f"Refund-adjusted sensitivity: {fmt_inr(float(day_adj), decimals=2, signed=True)}/order."
                    ),
                )
            else:
                st.metric(
                    "Day CM / Order",
                    "—",
                    help="No daytime orders in current filter selection.",
                )

    # Row 2: Secondary operational & scale metrics (exact details in tooltips)
    s_cols = st.columns(5)
    net_gmv = float(kpis["net_gmv"] or 0.0)
    gross_gmv = float(kpis["gross_gmv"] or 0.0)
    overall_cm = float(kpis["cm_per_order"] or 0.0)
    overall_adj = float(kpis["cm_per_order_refund_adj"] or 0.0)
    night_rep = kpis["night_repeat_rate_pct"]

    s_cols[0].metric(
        "Orders",
        f"{int(kpis['orders'] or 0):,}",
        help=(
            f"Overall CM/order: {fmt_inr(overall_cm, decimals=2, signed=True)} "
            f"(refund-adjusted: {fmt_inr(overall_adj, decimals=2, signed=True)})."
        ),
    )
    s_cols[1].metric(
        "Net GMV",
        f"₹{net_gmv / 1e7:,.2f} Cr",
        help=(
            f"Exact Net GMV: ₹{net_gmv:,.2f} | Gross GMV: ₹{gross_gmv:,.2f} | "
            f"Refund-adjusted overall CM/order: {fmt_inr(overall_adj, decimals=2, signed=True)}."
        ),
    )
    s_cols[2].metric(
        "AOV",
        fmt_inr(float(kpis["aov"] or 0.0), decimals=2),
        help="Average gross order value across filtered delivered orders.",
    )
    if night_rep is not None:
        s_cols[3].metric(
            "Night Repeat Rate",
            f"{float(night_rep):.2f}%",
            help=(
                f"Share of night customers with ≥2 night orders in current filter "
                f"(overall filtered repeat rate: {float(kpis['repeat_rate_pct'] or 0.0):.2f}%)."
            ),
        )
    else:
        s_cols[3].metric(
            "Night Repeat Rate",
            "—",
            help="Include Night (00:00–04:00) in Hour Band filter to view Night Repeat Rate.",
        )
    s_cols[4].metric(
        "On-Time %",
        f"{float(kpis['on_time_pct'] or 0.0):.2f}%",
        help="Share of filtered delivered orders with delivered_minutes <= promised_minutes.",
    )
