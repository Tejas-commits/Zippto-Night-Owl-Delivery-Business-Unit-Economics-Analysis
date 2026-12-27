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
    "Gurugram": PALETTE["purple"],
    "Hyderabad": PALETTE["coral"],
}

FONT_FAMILY = '"Source Sans Pro", "Segoe UI", sans-serif'
TEXT_COLOR = "#1E293B"
SUBTITLE_COLOR = "#475569"

MODEL_DISPLAY_NAMES = {
    "holt_winters_damped": "Holt-Winters (damped)",
    "sarimax_100x100_7": "SARIMAX (1,0,0)×(1,0,0,7)",
    "seasonal_naive_7d": "Seasonal Naive (7-day)",
}

HOUR_BAND_DISPLAY = {
    "Night (00-03)": "Night (00:00–04:00)",
    "Morning (06-11)": "Morning (06:00–12:00)",
    "Afternoon (12-16)": "Afternoon (12:00–17:00)",
    "Evening (17-21)": "Evening (17:00–22:00)",
    "Late (22-23)": "Late (22:00–24:00)",
}


def fmt_inr(value: float, decimals: int = 2, signed: bool = False) -> str:
    """Format INR values with minus sign strictly before ₹ (e.g., −₹21.52)."""
    rounded = round(float(value), decimals)
    if rounded == 0:
        return f"₹{0:.{decimals}f}"
    abs_str = f"{abs(rounded):,.{decimals}f}"
    if rounded < 0:
        return f"−₹{abs_str}"
    prefix = "+" if signed else ""
    return f"{prefix}₹{abs_str}"


def _base_layout(
    title: str,
    height: int = 400,
    yaxis_title: str = "",
    xaxis_title: str = "",
    subtitle: str | None = None,
) -> dict:
    title_text = (
        f"{title}<br><span style='font-size:13px;font-weight:normal;color:{SUBTITLE_COLOR}'>{subtitle}</span>"
        if subtitle
        else title
    )
    top_margin = 82 if subtitle else 65
    return dict(
        title=dict(
            text=title_text,
            font=dict(family=FONT_FAMILY, size=16, color=TEXT_COLOR),
            y=0.96,
            yanchor="top",
        ),
        height=height,
        template="plotly_white",
        font=dict(family=FONT_FAMILY, size=13, color=TEXT_COLOR),
        plot_bgcolor="white",
        paper_bgcolor="white",
        margin=dict(l=55, r=30, t=top_margin, b=55),
        xaxis=dict(
            title=dict(text=xaxis_title, font=dict(size=13, color=TEXT_COLOR)),
            tickfont=dict(size=13, color=TEXT_COLOR),
            gridcolor=PALETTE["grid"],
            showline=True,
            linecolor="#CBD2D9",
        ),
        yaxis=dict(
            title=dict(text=yaxis_title, font=dict(size=13, color=TEXT_COLOR)),
            tickfont=dict(size=13, color=TEXT_COLOR),
            gridcolor=PALETTE["grid"],
            zeroline=True,
            zerolinecolor="#9AA5B1",
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            font=dict(size=13, color=TEXT_COLOR),
        ),
    )


def fig_margin_waterfall(city_dn: pd.DataFrame) -> go.Figure:
    """Side-by-side unit economics waterfall per order: Night vs Day (post-launch)."""
    night = city_dn[city_dn["day_night"] == "Night"]
    day = city_dn[city_dn["day_night"] == "Day"]

    def _per_order(df: pd.DataFrame, col: str) -> float:
        return float(df[col].sum() / df["orders"].sum())

    labels = [
        "Goods Margin",
        "Delivery Fee",
        "Rider",
        "Packaging",
        "Fixed Store",
        "Contribution margin",
        "Refunds",
        "Post-Refund CM",
    ]
    measures = ["relative", "relative", "relative", "relative", "relative", "total", "relative", "total"]

    fig = make_subplots(
        rows=1, cols=2, subplot_titles=("Night Orders (00:00–04:00 IST)", "Day Orders (06–23 IST)"),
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
        text = [
            fmt_inr(v, decimals=1, signed=True) if m == "relative" else f"<b>{fmt_inr(v, decimals=2, signed=True)}</b>"
            for v, m in zip(vals, measures)
        ]
        hover_vals = [fmt_inr(v, decimals=2, signed=True) for v in vals]
        fig.add_trace(
            go.Waterfall(
                name=label,
                orientation="v",
                measure=measures,
                x=labels,
                y=vals,
                text=text,
                customdata=hover_vals,
                textposition="outside",
                connector=dict(line=dict(color="#CBD2D9", width=1)),
                increasing=dict(marker=dict(color=PALETTE["teal"])),
                decreasing=dict(marker=dict(color=PALETTE["coral"])),
                totals=dict(marker=dict(color=PALETTE["navy"])),
                hovertemplate="%{x}: <b>%{customdata}/order</b><extra></extra>",
            ),
            row=1, col=col_idx,
        )

    fig.update_layout(**_base_layout("Unit Economics Waterfall per Order (Post-Launch W9–W16)", height=470, yaxis_title="INR / Order"))
    fig.update_layout(showlegend=False, margin=dict(l=60, r=30, t=80, b=95))
    fig.update_xaxes(tickangle=-30, tickfont=dict(size=13, color=TEXT_COLOR))
    fig.update_yaxes(tickfont=dict(size=13, color=TEXT_COLOR))
    fig.update_annotations(font=dict(family=FONT_FAMILY, size=14, color=TEXT_COLOR))
    return fig


def fig_city_hour_heatmap(city_hb: pd.DataFrame) -> go.Figure:
    """City × Hour Band Contribution Margin per Order heatmap."""
    order = list(config.HOUR_BAND_ORDER)
    piv = city_hb.pivot(index="city", columns="hour_band", values="cm_per_order")
    cols = [c for c in order if c in piv.columns]
    piv = piv[cols].reindex([c for c in config.CANONICAL_CITIES if c in piv.index])
    display_cols = [HOUR_BAND_DISPLAY.get(c, c) for c in piv.columns]

    fig = go.Figure(
        data=go.Heatmap(
            z=piv.values,
            x=display_cols,
            y=list(piv.index),
            colorscale=[[0.0, PALETTE["coral"]], [0.38, "#F8D7D0"], [0.45, "#F7F9FC"], [1.0, PALETTE["teal"]]],
            zmid=0,
            customdata=[[fmt_inr(v, decimals=2, signed=True) for v in row] for row in piv.values],
            colorbar=dict(title=dict(text="CM / Order (₹)", font=dict(size=13, color=TEXT_COLOR)), tickfont=dict(size=13, color=TEXT_COLOR)),
            hovertemplate="City: %{y}<br>Band: %{x}<br><b>CM/Order: %{customdata}</b><extra></extra>",
        )
    )
    # Per-cell annotations for crisp contrast: white text on dark teal (CM >= 40), dark text otherwise
    for row_idx, city in enumerate(piv.index):
        for col_idx, x_lbl in enumerate(display_cols):
            val = piv.values[row_idx, col_idx]
            if pd.isna(val):
                continue
            cell_color = "#FFFFFF" if float(val) >= 40.0 else TEXT_COLOR
            fig.add_annotation(
                x=x_lbl,
                y=city,
                text=fmt_inr(float(val), decimals=1, signed=True),
                showarrow=False,
                font=dict(family=FONT_FAMILY, size=13, color=cell_color),
            )
    fig.update_layout(**_base_layout("Contribution Margin / Order (₹) by City × Hour Band", height=370))
    return fig


def fig_night_cm_by_city(city_dn: pd.DataFrame) -> go.Figure:
    """Horizontal bar chart of Night CM/order by city (primary vs refund-adjusted)."""
    night = city_dn[city_dn["day_night"] == "Night"].sort_values("cm_per_order", ascending=True)
    primary_labels = [fmt_inr(v, decimals=2, signed=True) for v in night["cm_per_order"]]
    refund_labels = [fmt_inr(v, decimals=2, signed=True) for v in night["cm_per_order_refund_adj"]]
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Contribution margin",
            y=night["city"],
            x=night["cm_per_order"],
            orientation="h",
            marker_color=PALETTE["coral"],
            text=primary_labels,
            customdata=primary_labels,
            textposition="outside",
            textfont=dict(size=13, color=TEXT_COLOR),
            hovertemplate="%{y}: <b>%{customdata}/order</b><extra>Contribution margin</extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            name="After refunds",
            y=night["city"],
            x=night["cm_per_order_refund_adj"],
            orientation="h",
            marker_color=PALETTE["navy"],
            text=refund_labels,
            customdata=refund_labels,
            textposition="outside",
            textfont=dict(size=13, color=TEXT_COLOR),
            hovertemplate="%{y}: <b>%{customdata}/order</b><extra>After refunds</extra>",
        )
    )
    fig.add_vline(x=0, line_color=TEXT_COLOR, line_width=1.5)
    fig.update_layout(
        **_base_layout(
            "Night Contribution Margin / Order by City (Post-Launch)",
            height=400,
            xaxis_title="INR / Night Order",
        )
    )
    fig.update_layout(
        barmode="group",
        xaxis_range=[-68, 2],
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.22,
            xanchor="center",
            x=0.5,
            font=dict(size=13, color=TEXT_COLOR),
        ),
        margin=dict(l=90, r=30, t=65, b=95),
    )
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
            customdata=[fmt_inr(v, decimals=2, signed=True) for v in cm_ctrl],
            hovertemplate="%{x:.1f} orders/store-night → <b>%{customdata}/order</b><extra>₹25 fee</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=opsn, y=cm_free, mode="lines", name="Free Delivery (₹0 fee)",
            line=dict(color=PALETTE["coral"], width=3, dash="dash"),
            customdata=[fmt_inr(v, decimals=2, signed=True) for v in cm_free],
            hovertemplate="%{x:.1f} orders/store-night → <b>%{customdata}/order</b><extra>₹0 fee</extra>",
        )
    )
    fig.add_hline(y=0, line_color=TEXT_COLOR, line_width=1.2)
    fig.add_vline(
        x=be_ctrl, line_dash="dot", line_color=PALETTE["teal"],
        annotation_text=f"₹25 break-even: {be_ctrl:.1f}",
        annotation_position="top left",
        annotation_font=dict(size=13, color=TEXT_COLOR),
    )
    fig.add_vline(
        x=be_free, line_dash="dot", line_color=PALETTE["coral"],
        annotation_text=f"₹0 break-even: {be_free:.1f}",
        annotation_position="top right",
        annotation_font=dict(size=13, color=TEXT_COLOR),
    )

    label_positions = {
        "Gurugram": "top center",
        "Hyderabad": "bottom center",
        "Mumbai": "bottom center",
        "Bengaluru": "top center",
    }
    for _, r in city_het.iterrows():
        city = str(r["city"])
        x_val = float(r["actual_avg_orders_per_store_night"])
        y_val = vm_ctrl - fixed / x_val
        y_fmt = fmt_inr(y_val, decimals=2, signed=True)
        fig.add_trace(
            go.Scatter(
                x=[x_val], y=[y_val], mode="markers+text",
                marker=dict(size=11, color=CITY_COLORS.get(city, PALETTE["navy"]), line=dict(color="white", width=1.5)),
                text=[city],
                textposition=label_positions.get(city, "bottom center"),
                textfont=dict(size=13, color=TEXT_COLOR),
                showlegend=False,
                hovertemplate=f"<b>{city}</b><br>Avg: {x_val:.1f} orders/store-night<br>CM at ₹25 fee: {y_fmt}/order<extra></extra>",
            )
        )

    fig.update_layout(
        **_base_layout(
            "Scenario: Break-Even if 100% Paid ₹25 Fee (37.1) vs. ₹0 Fee (61.7)",
            subtitle="Plotted city points represent the ₹25-fee scenario (unlike actuals, which blend ~50% free delivery)",
            height=450,
            xaxis_title="Orders per Night-Enabled Store per Night",
            yaxis_title="CM / Night Order (₹)",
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
            text=["0.0%" if round(float(v), 1) == 0 else f"{v:+.1f}%" for v in lift],
            textposition="top center",
            textfont=dict(size=13, color=TEXT_COLOR),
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
    fig.add_hline(y=0, line_color=TEXT_COLOR, line_width=1.2)
    fig.update_layout(
        **_base_layout(
            "Free delivery lift disappeared by Week 16 (+36.6% → 0.0%)",
            height=430, xaxis_title="Experiment Week (Post-Launch)", yaxis_title="Lift vs. Control (%)",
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
        margin=dict(l=60, r=30, t=65, b=88),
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
    fig.add_hline(y=0, line_color=TEXT_COLOR, line_width=1.2)
    fig.add_vline(
        x=8.5, line_dash="dash", line_color=PALETTE["coral"],
        annotation_text=f"Launch (W9)<br>Pre-trend p={pt_meta['p_value']:.3f}",
        annotation_position="top left",
        annotation_font=dict(size=13, color=TEXT_COLOR),
    )
    fig.update_layout(
        **_base_layout(
            f"Daytime Orders Event Study: Parallel Trends Hold (W1–W8 p = {pt_meta['p_value']:.3f})",
            height=420, xaxis_title="Week", yaxis_title="Treat − Control (Day Orders / User)",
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
        margin=dict(l=65, r=30, t=65, b=88),
    )
    fig.update_xaxes(dtick=1, tickprefix="W")
    return fig


def fig_forecast_fan(
    hist_df: pd.DataFrame,
    bt_daily_df: pd.DataFrame,
    fc_total_df: pd.DataFrame,
    model_name: str,
    mape_pct: float | None = None,
) -> go.Figure:
    """28-day night demand forecast fan chart (history + holdout backtest + 80% PI)."""
    clean_model = MODEL_DISPLAY_NAMES.get(model_name, model_name.replace("_", " ").title())
    if mape_pct is None:
        bt_metrics_path = config.PROCESSED_DIR / "forecast_backtest_metrics.csv"
        if bt_metrics_path.exists():
            bt_m = pd.read_csv(bt_metrics_path)
            match = bt_m.loc[bt_m["model"] == model_name, "mape_pct"]
            if not match.empty:
                mape_pct = float(match.iloc[0])

    subtitle = f"Model: {clean_model} · Error (MAPE): {mape_pct:.1f}%" if mape_pct is not None else f"Model: {clean_model}"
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

    # 80% PI band only (95% band removed for visual clarity)
    fc_x = list(fc_total_df["night_date"])
    fig.add_trace(
        go.Scatter(
            x=fc_x + fc_x[::-1],
            y=list(fc_total_df["upper_80"]) + list(fc_total_df["lower_80"][::-1]),
            fill="toself", fillcolor="rgba(15, 139, 141, 0.24)",
            line=dict(color="rgba(255,255,255,0)"), name="80% PI", hoverinfo="skip",
        )
    )
    # Point forecast
    fig.add_trace(
        go.Scatter(
            x=fc_total_df["night_date"], y=fc_total_df["point_forecast"],
            mode="lines", name=clean_model,
            line=dict(color=PALETTE["teal"], width=2.8),
            hovertemplate="%{x|%b %d}<br>Forecast: <b>%{y:.0f} orders</b><extra></extra>",
        )
    )
    # Break-even total daily line (16 stores × 37.11)
    be_daily = 16 * 37.11
    fig.add_hline(
        y=be_daily, line_dash="dash", line_color=PALETTE["coral"],
        annotation_text="Scenario: ₹25-fee break-even (37.1 × 16 stores)",
        annotation_position="top right",
        annotation_font=dict(size=13, color=TEXT_COLOR),
    )
    fig.update_layout(
        **_base_layout(
            "Night demand stays near 506 orders/day — ~88 short of the 594/day ₹25-fee break-even",
            subtitle=subtitle,
            height=450,
            xaxis_title="Date (IST)",
            yaxis_title="Daily Night Orders",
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
        margin=dict(l=60, r=30, t=82, b=90),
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
    min_wk = int(week_df["week_num"].min()) if not week_df.empty else 1
    max_wk = int(week_df["week_num"].max()) if not week_df.empty else 16
    if min_wk <= 8 and max_wk >= 9:
        fig.add_vline(
            x=8.5, line_dash="dash", line_color=PALETTE["coral"],
            annotation_text="Night Launch (W9)",
            annotation_font=dict(size=13, color=TEXT_COLOR),
        )
    fig.update_layout(
        **_base_layout(
            "Night orders fell from W9 to W16; daytime held steady",
            subtitle="Weekly delivered orders (Day vs. Night, W1–W16 IST)" if (min_wk == 1 and max_wk == 16) else f"Weekly delivered orders (W{min_wk}–W{max_wk} IST)",
            height=410,
            xaxis_title="Week",
            yaxis_title="Orders",
        )
    )
    fig.update_layout(
        barmode="stack",
        yaxis_range=[0, 25500],
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.20,
            xanchor="center",
            x=0.5,
            font=dict(size=13, color=TEXT_COLOR),
        ),
        margin=dict(l=65, r=30, t=80, b=85),
    )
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
        "02_city_hour_heatmap.png": (fig_city_hour_heatmap(city_hb), 950, 390),
        "03_night_cm_by_city.png": (fig_night_cm_by_city(city_dn), 950, 420),
        "04_breakeven_leverage.png": (fig_breakeven_leverage(city_het, exp_meta["breakeven_overall"]), 1000, 470),
        "05_novelty_decay.png": (fig_novelty_curve(novelty_df, exp_meta["novelty_trend"]), 1000, 450),
        "06_did_event_study.png": (fig_did_event_study(event_df, did_meta["parallel_trends_test"]), 1000, 440),
        "07_forecast_28d.png": (fig_forecast_fan(hist_df, bt_daily_df, fc_total_df, fc_meta["winning_model"]), 1050, 470),
        "08_weekly_orders.png": (fig_weekly_trend(week_df), 1000, 400),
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
