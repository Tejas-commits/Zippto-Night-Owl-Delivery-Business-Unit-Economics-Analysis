"""Store-level drill-down tab covering all 28 stores (16 night-enabled, 12 day-only)."""

from __future__ import annotations

import duckdb
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import config
from src.charts import CITY_COLORS, PALETTE, TEXT_COLOR, _base_layout, fmt_inr


def render_store_drilldown(con: duckdb.DuckDBPyConnection, cities: list[str]) -> None:
    """Render 16 night-enabled store charts + sortable table of all 28 stores in expander."""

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

    # Compute actual blended break-even orders/store-night from post-launch night orders
    be_row = con.execute(
        """
        SELECT
            SUM(net_goods_margin + delivery_fee - rider_cost - packaging_cost) / NULLIF(COUNT(*), 0) AS blended_vm
        FROM orders_unit_economics
        WHERE is_post_launch = TRUE AND is_night = TRUE
        """
    ).fetchone()
    blended_be = (
        config.NIGHT_STORE_COST_PER_NIGHT / float(be_row[0])
        if be_row and be_row[0] and float(be_row[0]) > 0
        else 47.2
    )

    # Scatter plot for night-enabled stores (equal marker sizes, distinct city colors)
    night_only = stores_df[stores_df["night_enabled"]].copy()
    n_night = len(night_only)
    n_pos = int((night_only["night_cm_per_order"] > 0).sum()) if not night_only.empty else 0
    scope_label = f"{n_night} night-enabled stores" if n_night != 1 else "1 night-enabled store"

    if not night_only.empty:
        if n_pos == 1 and "SBEN01" in set(night_only.loc[night_only["night_cm_per_order"] > 0, "store_id"]):
            st.markdown(
                f"<div class='section-finding'>Only 1 of {n_night} night-enabled stores (<code>SBEN01</code>) "
                "is marginally positive on primary Night CM/order (+₹0.25; −₹2.61 refund-adjusted).</div>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f"<div class='section-finding'>{n_pos} of {n_night} night-enabled stores in the current filter "
                "are positive on primary Night CM/order.</div>",
                unsafe_allow_html=True,
            )

        fig = go.Figure()
        for city in config.CANONICAL_CITIES:
            sub = night_only[night_only["city"] == city]
            if sub.empty:
                continue
            cm_labels = [fmt_inr(v, decimals=2, signed=True) for v in sub["night_cm_per_order"]]
            fig.add_trace(
                go.Scatter(
                    x=sub["avg_orders_per_night"],
                    y=sub["night_cm_per_order"],
                    mode="markers",
                    name=city,
                    marker=dict(
                        size=12,
                        color=CITY_COLORS.get(city, PALETTE["navy"]),
                        line=dict(color="white", width=1.5),
                    ),
                    text=sub["store_id"],
                    customdata=list(zip(sub["night_orders"], cm_labels)),
                    hovertemplate=(
                        "<b>%{text}</b> (" + city + ")<br>"
                        "Avg Orders / Night: %{x:.2f}<br>"
                        "Night Orders: %{customdata[0]:,}<br>"
                        "Night CM / Order: <b>%{customdata[1]}</b><extra></extra>"
                    ),
                )
            )
        fig.add_hline(y=0, line_color=TEXT_COLOR, line_width=1.2)
        fig.add_vline(
            x=blended_be,
            line_dash="dash",
            line_color=PALETTE["coral"],
            annotation_text=f"Network-average break-even ({blended_be:.1f}); individual stores vary",
            annotation_position="top left",
            annotation_font=dict(size=13, color=TEXT_COLOR),
        )
        fig.update_layout(
            **_base_layout(
                f"Actuals Scatter ({scope_label}): Utilization vs. Night CM / Order",
                subtitle="Actuals blend ~50% free delivery & ~50% ₹25 fee (equal marker sizes)",
                height=420,
                xaxis_title="Avg Orders / Night (56 nights)",
                yaxis_title="Night CM / Order (₹)",
            )
        )
        fig.update_layout(
            legend=dict(
                orientation="h",
                yanchor="top",
                y=-0.20,
                xanchor="center",
                x=0.5,
                font=dict(size=13, color=TEXT_COLOR),
            ),
            margin=dict(l=65, r=30, t=82, b=90),
        )
        st.plotly_chart(fig, width="stretch")

        # Sorted horizontal bar chart of Night CM/Order across the 16 night-enabled stores
        bar_df = night_only.sort_values("night_cm_per_order", ascending=True).copy()
        bar_labels = [fmt_inr(v, decimals=2, signed=True) for v in bar_df["night_cm_per_order"]]
        min_cm = float(bar_df["night_cm_per_order"].min())
        max_cm = float(bar_df["night_cm_per_order"].max())
        x_pad_left = max(14.0, abs(min_cm) * 0.22)
        x_pad_right = max(8.0, abs(max_cm) * 0.25 + 6.0)

        fig_bar = go.Figure(
            go.Bar(
                y=bar_df["store_id"],
                x=bar_df["night_cm_per_order"],
                orientation="h",
                marker_color=[CITY_COLORS.get(c, PALETTE["navy"]) for c in bar_df["city"]],
                text=bar_labels,
                textposition="outside",
                textfont=dict(size=13, color=TEXT_COLOR),
                customdata=list(zip(bar_df["city"], bar_df["avg_orders_per_night"], bar_labels)),
                hovertemplate=(
                    "<b>%{y}</b> (%{customdata[0]})<br>"
                    "Avg Orders / Night: %{customdata[1]:.2f}<br>"
                    "Night CM / Order: <b>%{customdata[2]}</b><extra></extra>"
                ),
            )
        )
        fig_bar.add_vline(x=0, line_color=TEXT_COLOR, line_width=1.4)
        fig_bar.update_layout(
            **_base_layout(
                f"Night CM / Order by Store ({scope_label}, Sorted)",
                height=max(320, 60 + 28 * n_night),
                xaxis_title="Night CM / Order (₹)",
                yaxis_title="Store ID",
            )
        )
        fig_bar.update_layout(
            showlegend=False,
            xaxis_range=[min_cm - x_pad_left, max(2.0, max_cm + x_pad_right)],
            yaxis=dict(
                title=dict(text="Store ID", font=dict(size=13, color=TEXT_COLOR)),
                tickfont=dict(size=13, color=TEXT_COLOR),
                categoryorder="array",
                categoryarray=list(bar_df["store_id"]),
            ),
            margin=dict(l=85, r=40, t=65, b=60),
        )
        st.plotly_chart(fig_bar, width="stretch")

    n_all = len(stores_df)
    n_day = n_all - n_night
    table_label = (
        f"Detail Table: All 28 Stores (16 night-enabled, 12 day-only)"
        if n_all == 28
        else f"Detail Table: Filtered Stores ({n_all} stores — {n_night} night-enabled, {n_day} day-only)"
    )
    with st.expander(table_label, expanded=False):
        st.caption("Tip: Click any column header to sort. Night-enabled columns show 56 post-launch nights (W9–W16).")
        st.dataframe(
            stores_df,
            width="stretch",
            hide_index=True,
            column_config={
                "store_id": "Store",
                "city": "City",
                "night_enabled": st.column_config.CheckboxColumn("Night Enabled"),
                "day_orders": st.column_config.NumberColumn("Day Orders", format="%d"),
                "day_cm_per_order": st.column_config.NumberColumn("Day CM/Ord (₹)", format="%.2f"),
                "day_on_time_pct": st.column_config.NumberColumn("Day On-Time %", format="%.2f%%"),
                "night_orders": st.column_config.NumberColumn("Night Orders", format="%d"),
                "avg_orders_per_night": st.column_config.NumberColumn("Avg/Night", format="%.2f"),
                "min_orders_per_night": st.column_config.NumberColumn("Min/Night", format="%d"),
                "max_orders_per_night": st.column_config.NumberColumn("Max/Night", format="%d"),
                "night_total_cm": st.column_config.NumberColumn("Night Total CM (₹)", format="%.0f"),
                "night_cm_per_order": st.column_config.NumberColumn("Night CM/Ord (₹)", format="%.2f"),
                "night_cm_refund_adj": st.column_config.NumberColumn("Refund-Adj CM/Ord (₹)", format="%.2f"),
                "night_on_time_pct": st.column_config.NumberColumn("Night On-Time %", format="%.2f%%"),
            },
        )
