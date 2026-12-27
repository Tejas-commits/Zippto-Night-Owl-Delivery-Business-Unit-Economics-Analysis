"""Store-level drill-down tab covering all 28 stores (16 night-enabled, 12 day-only)."""

from __future__ import annotations

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

from src.charts import CITY_COLORS, PALETTE


def render_store_drilldown(con: duckdb.DuckDBPyConnection, cities: list[str]) -> None:
    """Render sortable table of all 28 stores + utilization vs night CM scatter."""
    st.subheader("Store-Level Performance Drill-Down (All 28 Stores)")

    stores_df = con.execute(
        """
        WITH all_stores AS (
            SELECT store_id, city, night_enabled FROM dim_stores
        ),
        post_day AS (
            SELECT
                store_id,
                COUNT(*) AS day_orders,
                SUM(net_gmv) AS day_net_gmv,
                SUM(contribution_margin) / NULLIF(COUNT(*), 0) AS day_cm_per_order,
                100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END) AS day_on_time_pct
            FROM orders_unit_economics
            WHERE is_post_launch = TRUE AND is_night = FALSE
            GROUP BY store_id
        ),
        post_night AS (
            SELECT
                store_id,
                SUM(night_orders) AS night_orders,
                AVG(night_orders) AS avg_orders_per_night,
                MIN(night_orders) AS min_orders_per_night,
                MAX(night_orders) AS max_orders_per_night,
                SUM(net_gmv) AS night_net_gmv,
                SUM(contribution_margin) AS night_total_cm,
                SUM(contribution_margin) / NULLIF(SUM(night_orders), 0) AS night_cm_per_order,
                SUM(contribution_margin_refund_adj) / NULLIF(SUM(night_orders), 0) AS night_cm_refund_adj,
                100.0 * SUM(on_time_orders) / NULLIF(SUM(night_orders), 0) AS night_on_time_pct
            FROM store_night_spine
            GROUP BY store_id
        )
        SELECT
            s.store_id,
            s.city,
            s.night_enabled,
            COALESCE(d.day_orders, 0) AS day_orders,
            ROUND(COALESCE(d.day_cm_per_order, 0.0), 2) AS day_cm_per_order,
            ROUND(COALESCE(d.day_on_time_pct, 0.0), 2) AS day_on_time_pct,
            COALESCE(n.night_orders, 0) AS night_orders,
            ROUND(n.avg_orders_per_night, 2) AS avg_orders_per_night,
            n.min_orders_per_night,
            n.max_orders_per_night,
            ROUND(n.night_total_cm, 2) AS night_total_cm,
            ROUND(n.night_cm_per_order, 2) AS night_cm_per_order,
            ROUND(n.night_cm_refund_adj, 2) AS night_cm_refund_adj,
            ROUND(n.night_on_time_pct, 2) AS night_on_time_pct
        FROM all_stores s
        LEFT JOIN post_day d ON s.store_id = d.store_id
        LEFT JOIN post_night n ON s.store_id = n.store_id
        ORDER BY s.night_enabled DESC, n.night_cm_per_order ASC NULLS LAST, s.store_id
        """
    ).df()

    if cities:
        stores_df = stores_df[stores_df["city"].isin(cities)].copy()

    # Scatter plot for night-enabled stores
    night_only = stores_df[stores_df["night_enabled"]].copy()
    if not night_only.empty:
        fig = px.scatter(
            night_only,
            x="avg_orders_per_night",
            y="night_cm_per_order",
            color="city",
            size="night_orders",
            hover_name="store_id",
            color_discrete_map=CITY_COLORS,
            labels={
                "avg_orders_per_night": "Avg Orders / Night (56 nights)",
                "night_cm_per_order": "Night CM / Order (₹)",
                "city": "City",
            },
            title="Night-Enabled Stores: Utilization vs. Contribution Margin / Order",
        )
        fig.add_hline(y=0, line_color="#1F2933", line_width=1.2)
        fig.add_vline(
            x=37.11, line_dash="dash", line_color=PALETTE["coral"],
            annotation_text="₹25 break-even (37.1)", annotation_position="top right",
        )
        fig.update_layout(height=390, template="plotly_white")
        st.plotly_chart(fig, width="stretch")

    st.caption(
        "Tip: Click any column header to sort. Only **1 of 16** night-enabled stores (`SBEN01`) "
        "is marginally positive on primary Night CM/order (`+₹0.25`, `-₹2.61` refund-adjusted)."
    )
    st.dataframe(
        stores_df,
        width="stretch",
        hide_index=True,
        column_config={
            "store_id": "Store",
            "city": "City",
            "night_enabled": st.column_config.CheckboxColumn("Night Enabled"),
            "day_orders": st.column_config.NumberColumn("Day Orders", format="%d"),
            "day_cm_per_order": st.column_config.NumberColumn("Day CM/Ord (₹)", format="₹%.2f"),
            "day_on_time_pct": st.column_config.NumberColumn("Day On-Time %", format="%.2f%%"),
            "night_orders": st.column_config.NumberColumn("Night Orders", format="%d"),
            "avg_orders_per_night": st.column_config.NumberColumn("Avg/Night", format="%.2f"),
            "min_orders_per_night": st.column_config.NumberColumn("Min/Night", format="%d"),
            "max_orders_per_night": st.column_config.NumberColumn("Max/Night", format="%d"),
            "night_total_cm": st.column_config.NumberColumn("Night Total CM (₹)", format="₹%.0f"),
            "night_cm_per_order": st.column_config.NumberColumn("Night CM/Ord (₹)", format="₹%.2f"),
            "night_cm_refund_adj": st.column_config.NumberColumn("Refund-Adj CM/Ord (₹)", format="₹%.2f"),
            "night_on_time_pct": st.column_config.NumberColumn("Night On-Time %", format="%.2f%%"),
        },
    )
