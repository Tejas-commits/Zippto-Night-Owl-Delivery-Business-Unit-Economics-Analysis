"""Reusable Plotly figure builders for Streamlit dashboard and Phase 6 PDF PNG exports."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src import config

# Cohesive executive color palette
PALETTE = {
    "navy": "#1B2A4A",
    "teal": "#0F8B8D",
    "coral": "#E05A47",
    "amber": "#E8A838",
    "slate": "#5C6B7A",
    "light_bg": "#F7F9FC",
    "green": "#2A9D8F",
    "purple": "#5E548E",
    "grid": "#E5E9F0",
}

CITY_COLORS = {
    "Bengaluru": PALETTE["teal"],
    "Mumbai": PALETTE["navy"],
    "Gurugram": PALETTE["amber"],
    "Hyderabad": PALETTE["coral"],
}


def _base_layout(title: str, height: int = 400, yaxis_title: str = "", xaxis_title: str = "") -> dict:
    return dict(
        title=dict(text=title, font=dict(size=16, color=PALETTE["navy"])),
        height=height,
        template="plotly_white",
        font=dict(family="Inter, Segoe UI, Arial, sans-serif", size=12, color="#1F2933"),
        plot_bgcolor="white",
        paper_bgcolor="white",
        margin=dict(l=55, r=30, t=55, b=50),
        xaxis=dict(title=xaxis_title, gridcolor=PALETTE["grid"], showline=True, linecolor="#CBD2D9"),
        yaxis=dict(title=yaxis_title, gridcolor=PALETTE["grid"], zeroline=True, zerolinecolor="#9AA5B1"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0),
    )


def fig_margin_waterfall(city_dn: pd.DataFrame) -> go.Figure:
    """Side-by-side unit economics waterfall per order: Night vs Day (post-launch)."""
    night = city_dn[city_dn["day_night"] == "Night"]
    day = city_dn[city_dn["day_night"] == "Day"]

    def _per_order(df: pd.DataFrame, col: str) -> float:
        return float(df[col].sum() / df["orders"].sum())

    labels = [
        "Goods Margin<br>(22% net of disc.)",
        "Delivery Fee",
        "Rider Cost",
        "Packaging",
        "Fixed Night<br>Store Cost",
        "Primary CM<br>/ Order",
        "Refund-Adj<br>Sensitivity",
        "Refund-Adj CM<br>/ Order",
    ]
    measures = ["relative", "relative", "relative", "relative", "relative", "total", "relative", "total"]

    fig = make_subplots(
        rows=1, cols=2, subplot_titles=("Night Orders (00–03 IST)", "Day Orders (06–23 IST)"),
        shared_yaxes=True, horizontal_spacing=0.06,
    )

    for col_idx, (df, label) in enumerate([(night, "Night"), (day, "Day")], start=1):
        n_gm = _per_order(df, "net_goods_margin")
        d_fee = _per_order(df, "delivery_fee")
        rider = -_per_order(df, "rider_cost")
        pkg = -_per_order(df, "packaging_cost")
        fixed = -_per_order(df, "night_store_cost")
        prim_cm = n_gm + d_fee + rider + pkg + fixed
        ref_adj = _per_order(df, "contribution_margin_refund_adj") - _per_order(df, "contribution_margin")
        adj_cm = prim_cm + ref_adj

        vals = [n_gm, d_fee, rider, pkg, fixed, prim_cm, ref_adj, adj_cm]
        text = [f"₹{v:+.1f}" if m == "relative" else f"<b>₹{v:+.2f}</b>" for v, m in zip(vals, measures)]
        fig.add_trace(
            go.Waterfall(
                name=label,
                orientation="v",
                measure=measures,
                x=labels,
                y=vals,
                text=text,
                textposition="outside",
                connector=dict(line=dict(color="#CBD2D9", width=1)),
                increasing=dict(marker=dict(color=PALETTE["teal"])),
                decreasing=dict(marker=dict(color=PALETTE["coral"])),
                totals=dict(marker=dict(color=PALETTE["navy"])),
                hovertemplate="%{x}: <b>₹%{y:+.2f}/order</b><extra></extra>",
            ),
            row=1, col=col_idx,
        )

    fig.update_layout(**_base_layout("Unit Economics Waterfall per Order (Post-Launch W9–W16)", height=450, yaxis_title="INR / Order"))
    fig.update_layout(showlegend=False)
    fig.update_xaxes(tickangle=-20)
    return fig


def fig_city_hour_heatmap(city_hb: pd.DataFrame) -> go.Figure:
    """City × Hour Band Contribution Margin per Order heatmap."""
    order = list(config.HOUR_BAND_ORDER)
    piv = city_hb.pivot(index="city", columns="hour_band", values="cm_per_order")
    cols = [c for c in order if c in piv.columns]
    piv = piv[cols].reindex([c for c in config.CANONICAL_CITIES if c in piv.index])

    fig = go.Figure(
        data=go.Heatmap(
            z=piv.values,
            x=list(piv.columns),
            y=list(piv.index),
            colorscale=[[0.0, PALETTE["coral"]], [0.38, "#F8D7D0"], [0.45, "#F7F9FC"], [1.0, PALETTE["teal"]]],
            zmid=0,
            text=[[f"₹{v:+.1f}" for v in row] for row in piv.values],
            texttemplate="%{text}",
            textfont=dict(size=12, color="#1F2933"),
            colorbar=dict(title="CM / Order (₹)"),
            hovertemplate="City: %{y}<br>Band: %{x}<br><b>CM/Order: ₹%{z:+.2f}</b><extra></extra>",
        )
    )
    fig.update_layout(**_base_layout("Contribution Margin / Order (₹) by City × Hour Band", height=360))
    return fig


def fig_night_cm_by_city(city_dn: pd.DataFrame) -> go.Figure:
    """Horizontal bar chart of Night CM/order by city (primary vs refund-adjusted)."""
    night = city_dn[city_dn["day_night"] == "Night"].sort_values("cm_per_order", ascending=True)
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Primary (cost_sheet.json)",
            y=night["city"],
            x=night["cm_per_order"],
            orientation="h",
            marker_color=PALETTE["coral"],
            text=[f"₹{v:+.2f}" for v in night["cm_per_order"]],
            textposition="outside",
            hovertemplate="%{y}: <b>₹%{x:+.2f}/order</b><extra>Primary</extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            name="Refund-Adjusted Sensitivity",
            y=night["city"],
            x=night["cm_per_order_refund_adj"],
            orientation="h",
            marker_color=PALETTE["navy"],
            text=[f"₹{v:+.2f}" for v in night["cm_per_order_refund_adj"]],
            textposition="outside",
            hovertemplate="%{y}: <b>₹%{x:+.2f}/order</b><extra>Refund-Adj</extra>",
        )
    )
    fig.add_vline(x=0, line_color="#1F2933", line_width=1.5)
    fig.update_layout(**_base_layout("Night Contribution Margin / Order by City (Post-Launch)", height=360, xaxis_title="INR / Night Order"))
    fig.update_layout(barmode="group")
    return fig


def fig_breakeven_leverage(city_het: pd.DataFrame, breakeven_meta: dict) -> go.Figure:
    """Fixed-cost leverage curve: CM/order vs orders/store-night for ₹25 vs ₹0 delivery fee."""
    opsn = np.linspace(15, 75, 121)
    vm_ctrl = float(breakeven_meta["control_25_var_margin_per_order"])
    vm_free = float(breakeven_meta["free_0_var_margin_per_order"])
    fixed = config.NIGHT_STORE_COST_PER_NIGHT

    cm_ctrl = vm_ctrl - fixed / opsn
    cm_free = vm_free - fixed / opsn
    be_ctrl = fixed / vm_ctrl
    be_free = fixed / vm_free

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=opsn, y=cm_ctrl, mode="lines", name="Control (₹25 fee)",
            line=dict(color=PALETTE["teal"], width=3),
            hovertemplate="%{x:.1f} orders/store-night → <b>₹%{y:+.2f}/order</b><extra>₹25 fee</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=opsn, y=cm_free, mode="lines", name="Free Delivery (₹0 fee)",
            line=dict(color=PALETTE["coral"], width=3, dash="dash"),
            hovertemplate="%{x:.1f} orders/store-night → <b>₹%{y:+.2f}/order</b><extra>₹0 fee</extra>",
        )
    )
    fig.add_hline(y=0, line_color="#1F2933", line_width=1.2)
    fig.add_vline(x=be_ctrl, line_dash="dot", line_color=PALETTE["teal"],
                  annotation_text=f"₹25 break-even: {be_ctrl:.1f}", annotation_position="top left")
    fig.add_vline(x=be_free, line_dash="dot", line_color=PALETTE["coral"],
                  annotation_text=f"₹0 break-even: {be_free:.1f}", annotation_position="top right")

    for _, r in city_het.iterrows():
        x_val = float(r["actual_avg_orders_per_store_night"])
        y_val = vm_ctrl - fixed / x_val
        fig.add_trace(
            go.Scatter(
                x=[x_val], y=[y_val], mode="markers+text",
                marker=dict(size=10, color=CITY_COLORS.get(r["city"], PALETTE["navy"]), line=dict(color="white", width=1.5)),
                text=[r["city"]], textposition="bottom center",
                showlegend=False,
                hovertemplate=f"<b>{r['city']}</b><br>Avg: {x_val:.1f} orders/store-night<br>CM at ₹25 fee: ₹{y_val:+.2f}/order<extra></extra>",
            )
        )

    fig.update_layout(
        **_base_layout(
            "Night Store Break-Even Curve: Orders / Store-Night vs. CM / Order",
            height=420, xaxis_title="Orders per Night-Enabled Store per Night", yaxis_title="CM / Night Order (₹)",
        )
    )
    return fig


def fig_novelty_curve(novelty_df: pd.DataFrame, trend_meta: dict) -> go.Figure:
    """Weekly experiment lift % (W9–W16) with 95% confidence intervals & linear decay trend."""
    wk = novelty_df["week_num"]
    lift = novelty_df["orders_lift_pct"]
    ci_lo_pct = 100.0 * (novelty_df["orders_ci_low"] / novelty_df["control_orders_per_user"])
    ci_hi_pct = 100.0 * (novelty_df["orders_ci_high"] / novelty_df["control_orders_per_user"])

    trend_y = trend_meta["intercept"] + trend_meta["slope_pct_per_week"] * wk

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=list(wk) + list(wk[::-1]),
            y=list(ci_hi_pct) + list(ci_lo_pct[::-1]),
            fill="toself",
            fillcolor="rgba(15, 139, 141, 0.16)",
            line=dict(color="rgba(255,255,255,0)"),
            name="95% CI",
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=wk, y=lift, mode="lines+markers+text",
            name="Weekly Lift (%)",
            line=dict(color=PALETTE["teal"], width=3),
            marker=dict(size=8),
            text=[f"{v:+.1f}%" for v in lift],
            textposition="top center",
            hovertemplate="Week %{x}<br><b>Lift: %{y:+.2f}%</b><extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=wk, y=trend_y, mode="lines",
            name=f"Linear Trend ({trend_meta['slope_pct_per_week']:+.2f}%/wk, p={trend_meta['p_value']:.4f})",
            line=dict(color=PALETTE["coral"], width=2, dash="dash"),
        )
    )
    fig.add_hline(y=0, line_color="#1F2933", line_width=1.2)
    fig.update_layout(
        **_base_layout(
            "Free-Delivery Experiment: Weekly Night Orders Lift & Novelty Decay (W9–W16)",
            height=420, xaxis_title="Experiment Week (Post-Launch)", yaxis_title="Lift vs. Control (%)",
        )
    )
    fig.update_xaxes(dtick=1, tickprefix="W")
    return fig


def fig_did_event_study(event_df: pd.DataFrame, pt_meta: dict) -> go.Figure:
    """Event-study plot of weekly Treat - Control daytime orders/user (W1–W16)."""
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=event_df["week_num"],
            y=event_df["diff_treat_minus_ctrl"],
            error_y=dict(
                type="data",
                array=event_df["ci_high"] - event_df["diff_treat_minus_ctrl"],
                arrayminus=event_df["diff_treat_minus_ctrl"] - event_df["ci_low"],
                visible=True,
                color=PALETTE["navy"],
            ),
            mode="lines+markers",
            name="Treat − Control (95% CI)",
            line=dict(color=PALETTE["navy"], width=2),
            marker=dict(
                size=8,
                color=[PALETTE["teal"] if post else PALETTE["slate"] for post in event_df["is_post_launch"]],
            ),
            hovertemplate="Week %{x}<br><b>Diff: %{y:+.4f} day orders/user</b><extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color="#1F2933", line_width=1.2)
    fig.add_vline(
        x=8.5, line_dash="dash", line_color=PALETTE["coral"],
        annotation_text=f"Launch (W9)<br>Pre-trend p={pt_meta['p_value']:.3f}",
        annotation_position="top left",
    )
    fig.update_layout(
        **_base_layout(
            "Bonus A: Daytime Orders Event Study (Parallel Trends W1–W8 vs Post W9–W16)",
            height=400, xaxis_title="Week", yaxis_title="Treat − Control (Day Orders / User)",
        )
    )
    fig.update_xaxes(dtick=1, tickprefix="W")
    return fig


def fig_forecast_fan(
    hist_df: pd.DataFrame, bt_daily_df: pd.DataFrame, fc_total_df: pd.DataFrame, model_name: str
) -> go.Figure:
    """28-day night demand forecast fan chart (history + holdout backtest + 80%/95% PIs)."""
    fig = go.Figure()

    # History
    fig.add_trace(
        go.Scatter(
            x=hist_df["night_date"], y=hist_df["night_orders"],
            mode="lines", name="Actual History (W9–W16)",
            line=dict(color=PALETTE["navy"], width=2),
            hovertemplate="%{x|%b %d}<br>Actual: <b>%{y:.0f} orders</b><extra></extra>",
        )
    )
    # Backtest predicted overlay
    fig.add_trace(
        go.Scatter(
            x=bt_daily_df["night_date"], y=bt_daily_df["predicted_orders"],
            mode="lines", name="Holdout Backtest (D43–56)",
            line=dict(color=PALETTE["amber"], width=2, dash="dot"),
            hovertemplate="%{x|%b %d}<br>Backtest: <b>%{y:.0f} orders</b><extra></extra>",
        )
    )

    # 95% PI band
    fc_x = list(fc_total_df["night_date"])
    fig.add_trace(
        go.Scatter(
            x=fc_x + fc_x[::-1],
            y=list(fc_total_df["upper_95"]) + list(fc_total_df["lower_95"][::-1]),
            fill="toself", fillcolor="rgba(15, 139, 141, 0.14)",
            line=dict(color="rgba(255,255,255,0)"), name="95% PI", hoverinfo="skip",
        )
    )
    # 80% PI band
    fig.add_trace(
        go.Scatter(
            x=fc_x + fc_x[::-1],
            y=list(fc_total_df["upper_80"]) + list(fc_total_df["lower_80"][::-1]),
            fill="toself", fillcolor="rgba(15, 139, 141, 0.28)",
            line=dict(color="rgba(255,255,255,0)"), name="80% PI", hoverinfo="skip",
        )
    )
    # Point forecast
    fig.add_trace(
        go.Scatter(
            x=fc_total_df["night_date"], y=fc_total_df["point_forecast"],
            mode="lines", name=f"28-Day Forecast ({model_name})",
            line=dict(color=PALETTE["teal"], width=2.8),
            hovertemplate="%{x|%b %d}<br>Forecast: <b>%{y:.0f} orders</b><extra></extra>",
        )
    )
    # Break-even total daily line (16 stores × 37.11)
    be_daily = 16 * 37.11
    fig.add_hline(
        y=be_daily, line_dash="dash", line_color=PALETTE["coral"],
        annotation_text=f"Break-even (₹25 fee): {be_daily:.0f}/night",
        annotation_position="top right",
    )
    fig.update_layout(
        **_base_layout(
            "Bonus B: 4-Week Night Demand Forecast (W17–W20) with 80% & 95% PIs",
            height=430, xaxis_title="Date (IST)", yaxis_title="Daily Night Orders",
        )
    )
    return fig


def fig_weekly_trend(week_df: pd.DataFrame) -> go.Figure:
    """Weekly delivered orders trend stacked by Day vs Night (W1–W16)."""
    fig = go.Figure()
    for seg, color in [("Day", PALETTE["navy"]), ("Night", PALETTE["teal"])]:
        sub = week_df[week_df["day_night"] == seg].sort_values("week_num")
        fig.add_trace(
            go.Bar(
                x=sub["week_num"], y=sub["orders"], name=seg,
                marker_color=color,
                hovertemplate="Week %{x}<br>" + seg + ": <b>%{y:,.0f} orders</b><extra></extra>",
            )
        )
    fig.add_vline(x=8.5, line_dash="dash", line_color=PALETTE["coral"], annotation_text="Night Launch (W9)")
    fig.update_layout(
        **_base_layout("Weekly Delivered Orders: Day vs Night", height=360, xaxis_title="Week", yaxis_title="Orders")
    )
    fig.update_layout(barmode="stack")
    fig.update_xaxes(dtick=1, tickprefix="W")
    return fig


def export_report_figures() -> list[str]:
    """Export key high-DPI PNG figures into report/figures/ for Phase 6 PDFs."""
    import json
    import duckdb

    config.FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    city_dn = pd.read_csv(config.PROCESSED_DIR / "ue_city_day_night.csv")
    city_hb = pd.read_csv(config.PROCESSED_DIR / "ue_city_hour_band.csv")
    city_het = pd.read_csv(config.PROCESSED_DIR / "exp_city_heterogeneity.csv")
    novelty_df = pd.read_csv(config.PROCESSED_DIR / "exp_novelty_weekly.csv")
    exp_meta = json.loads((config.PROCESSED_DIR / "exp_summary.json").read_text(encoding="utf-8"))
    event_df = pd.read_csv(config.PROCESSED_DIR / "did_event_study.csv")
    did_meta = json.loads((config.PROCESSED_DIR / "did_summary.json").read_text(encoding="utf-8"))
    bt_daily_df = pd.read_csv(config.PROCESSED_DIR / "forecast_backtest_daily.csv")
    fc_total_df = pd.read_csv(config.PROCESSED_DIR / "forecast_28d_total.csv")
    fc_meta = json.loads((config.PROCESSED_DIR / "forecast_summary.json").read_text(encoding="utf-8"))

    con = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    try:
        hist_df = con.execute("SELECT night_date, night_orders FROM forecast_daily_night ORDER BY night_date").df()
        week_df = con.execute("SELECT * FROM vw_ue_week_day_night").df()
    finally:
        con.close()

    exports = {
        "01_margin_waterfall.png": (fig_margin_waterfall(city_dn), 1050, 480),
        "02_city_hour_heatmap.png": (fig_city_hour_heatmap(city_hb), 950, 380),
        "03_night_cm_by_city.png": (fig_night_cm_by_city(city_dn), 950, 380),
        "04_breakeven_leverage.png": (fig_breakeven_leverage(city_het, exp_meta["breakeven_overall"]), 1000, 450),
        "05_novelty_decay.png": (fig_novelty_curve(novelty_df, exp_meta["novelty_trend"]), 1000, 440),
        "06_did_event_study.png": (fig_did_event_study(event_df, did_meta["parallel_trends_test"]), 1000, 420),
        "07_forecast_28d.png": (fig_forecast_fan(hist_df, bt_daily_df, fc_total_df, fc_meta["winning_model"]), 1050, 450),
        "08_weekly_orders.png": (fig_weekly_trend(week_df), 1000, 380),
    }

    written = []
    for fname, (fig, w, h) in exports.items():
        out_path = config.FIGURES_DIR / fname
        fig.write_image(str(out_path), width=w, height=h, scale=2)
        written.append(fname)
    return written


if __name__ == "__main__":
    files = export_report_figures()
    print(f"Exported {len(files)} high-DPI PNG figures to report/figures/:")
    for f in files:
        print(f"  - {f}")
