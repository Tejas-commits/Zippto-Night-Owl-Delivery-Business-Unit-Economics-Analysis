"""Phase 3 (M4) Experiment Readout — free_delivery vs control (Weeks 9–16).

Executes sql/04_experiment_base.sql in DuckDB and computes:
  - SRM chi-square test & pre-launch balance checks (SMD < 0.05)
  - 100% delivery-fee compliance audit
  - Primary ITT effects (all 42,000 assigned users) with 95% CIs & p-values
  - Weekly novelty curve (Weeks 9–16) + linear decay test on % lift
  - City heterogeneity & break-even orders/store-night (₹25 vs ₹0 fee)
  - Threats to validity: SUTVA / shared rider-pool delivery-time & SLA proxy
Exports structured CSVs & JSON summary to data/processed/.
"""

from __future__ import annotations

import json
import math
import duckdb
import numpy as np
import pandas as pd
from scipy import stats

from src import config


def _welch_ttest_summary(
    metric: str,
    treat: np.ndarray,
    ctrl: np.ndarray,
    unit: str,
    note: str = "",
) -> dict:
    """Compute Welch two-sample t-test with exact Welch-Satterthwaite 95% CI."""
    t_mean, c_mean = float(np.mean(treat)), float(np.mean(ctrl))
    t_var, c_var = float(np.var(treat, ddof=1)), float(np.var(ctrl, ddof=1))
    n_t, n_c = len(treat), len(ctrl)
    diff = t_mean - c_mean
    se = math.sqrt(t_var / n_t + c_var / n_c)
    df_num = (t_var / n_t + c_var / n_c) ** 2
    df_den = ((t_var / n_t) ** 2) / (n_t - 1) + ((c_var / n_c) ** 2) / (n_c - 1)
    df = df_num / df_den if df_den > 0 else float(n_t + n_c - 2)
    t_crit = float(stats.t.ppf(0.975, df))
    ci_low, ci_high = diff - t_crit * se, diff + t_crit * se
    res = stats.ttest_ind(treat, ctrl, equal_var=False)
    lift_pct = (100.0 * (t_mean / c_mean - 1.0)) if c_mean != 0 else np.nan
    return {
        "metric": metric,
        "unit": unit,
        "test": "Welch t-test",
        "control_mean": c_mean,
        "treatment_mean": t_mean,
        "abs_diff": diff,
        "lift_pct": lift_pct,
        "se": se,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "p_value": float(res.pvalue),
        "n_control": n_c,
        "n_treatment": n_t,
        "note": note,
    }


def _two_prop_ztest_summary(
    metric: str,
    treat_bin: np.ndarray,
    ctrl_bin: np.ndarray,
    unit: str,
    note: str = "",
) -> dict:
    """Compute two-proportion z-test with unpooled Wald 95% CI."""
    n_t, n_c = len(treat_bin), len(ctrl_bin)
    k_t, k_c = int(np.sum(treat_bin)), int(np.sum(ctrl_bin))
    p_t, p_c = k_t / n_t, k_c / n_c
    p_pool = (k_t + k_c) / (n_t + n_c)
    se_pool = math.sqrt(p_pool * (1.0 - p_pool) * (1.0 / n_t + 1.0 / n_c))
    z_stat = (p_t - p_c) / se_pool if se_pool > 0 else 0.0
    p_val = float(2.0 * (1.0 - stats.norm.cdf(abs(z_stat))))

    se_unpooled = math.sqrt((p_t * (1.0 - p_t)) / n_t + (p_c * (1.0 - p_c)) / n_c)
    z_crit = float(stats.norm.ppf(0.975))
    diff = p_t - p_c
    lift_pct = (100.0 * (p_t / p_c - 1.0)) if p_c > 0 else np.nan
    return {
        "metric": metric,
        "unit": unit,
        "test": "Two-proportion z-test",
        "control_mean": p_c,
        "treatment_mean": p_t,
        "abs_diff": diff,
        "lift_pct": lift_pct,
        "se": se_unpooled,
        "ci_low": diff - z_crit * se_unpooled,
        "ci_high": diff + z_crit * se_unpooled,
        "p_value": p_val,
        "n_control": n_c,
        "n_treatment": n_t,
        "note": note,
    }


def _smd(treat: np.ndarray, ctrl: np.ndarray) -> float:
    """Standardized mean difference for covariate balance checks."""
    pooled_sd = math.sqrt((float(np.var(treat, ddof=1)) + float(np.var(ctrl, ddof=1))) / 2.0)
    return (float(np.mean(treat)) - float(np.mean(ctrl))) / pooled_sd if pooled_sd > 0 else 0.0


def run_experiment_readout() -> dict:
    """Execute SQL base panels and compute full M4 experiment readout."""
    assert config.DUCKDB_PATH.exists(), "Run pipeline & unit_economics first."
    sql_script = (config.SQL_DIR / "04_experiment_base.sql").read_text(encoding="utf-8")

    con = duckdb.connect(str(config.DUCKDB_PATH))
    try:
        con.execute(sql_script)
        user_df = con.execute("SELECT * FROM exp_user_panel").df()
        weekly_df = con.execute("SELECT * FROM exp_weekly_panel").df()
        compliance_df = con.execute("SELECT * FROM exp_compliance_audit").df()
        night_orders_df = con.execute(
            """
            SELECT
                experiment_group,
                city,
                week_num,
                gmv,
                discount,
                delivery_fee,
                net_revenue,
                rider_cost,
                packaging_cost,
                contribution_margin_pre_fixed,
                contribution_margin,
                contribution_margin_refund_adj,
                delivered_minutes,
                is_on_time
            FROM orders_unit_economics
            WHERE is_post_launch = TRUE AND is_night = TRUE
            """
        ).df()
    finally:
        con.close()

    t_u = user_df[user_df["experiment_group"] == "free_delivery"]
    c_u = user_df[user_df["experiment_group"] == "control"]

    # 1. SRM check (50/50 expected split)
    n_t, n_c = len(t_u), len(c_u)
    n_total = n_t + n_c
    chi2_srm, p_srm = stats.chisquare([n_t, n_c], f_exp=[n_total / 2.0, n_total / 2.0])
    srm_summary = {
        "n_free_delivery": int(n_t),
        "n_control": int(n_c),
        "pct_free_delivery": round(100.0 * n_t / n_total, 4),
        "pct_control": round(100.0 * n_c / n_total, 4),
        "chi2_stat": float(chi2_srm),
        "p_value": float(p_srm),
        "srm_flag_p_lt_001": bool(p_srm < 0.01),
    }

    # 2. Pre-launch balance checks (Weeks 1–8)
    city_ct = pd.crosstab(user_df["city"], user_df["experiment_group"])
    chi2_city, p_city, _, _ = stats.chi2_contingency(city_ct)

    balance_rows = []
    for col, label in [
        ("pre_orders", "Pre-launch orders / user (W1–W8)"),
        ("pre_gmv", "Pre-launch GMV / user (W1–W8, INR)"),
        ("pre_var_margin", "Pre-launch variable margin / user (W1–W8, INR)"),
        ("tenure_days_at_launch", "Customer tenure at launch (days)"),
        ("pre_discounted_orders", "Pre-launch discounted orders / user"),
    ]:
        t_vals = t_u[col].to_numpy(dtype=float)
        c_vals = c_u[col].to_numpy(dtype=float)
        res = stats.ttest_ind(t_vals, c_vals, equal_var=False)
        smd_val = _smd(t_vals, c_vals)
        balance_rows.append(
            {
                "covariate": label,
                "control_mean": float(np.mean(c_vals)),
                "treatment_mean": float(np.mean(t_vals)),
                "smd": smd_val,
                "balanced_smd_lt_005": bool(abs(smd_val) < 0.05),
                "p_value": float(res.pvalue),
            }
        )
    balance_df = pd.DataFrame(balance_rows)

    # 3. Primary ITT Effects (all 42,000 assigned users) + conditional night order metrics
    t_no = night_orders_df[night_orders_df["experiment_group"] == "free_delivery"]
    c_no = night_orders_df[night_orders_df["experiment_group"] == "control"]

    itt_rows = [
        _two_prop_ztest_summary(
            "Night conversion (>=1 night order)",
            t_u["post_night_converted"].to_numpy(dtype=float),
            c_u["post_night_converted"].to_numpy(dtype=float),
            "proportion",
            "ITT across all 42,000 assigned users",
        ),
        _welch_ttest_summary(
            "Night orders / assigned user (Q12)",
            t_u["post_night_orders"].to_numpy(dtype=float),
            c_u["post_night_orders"].to_numpy(dtype=float),
            "orders / user",
            "ITT across all 42,000 assigned users",
        ),
        _welch_ttest_summary(
            "Night GMV / assigned user",
            t_u["post_night_gmv"].to_numpy(dtype=float),
            c_u["post_night_gmv"].to_numpy(dtype=float),
            "INR / user",
            "ITT across all 42,000 assigned users",
        ),
        _welch_ttest_summary(
            "Night AOV (conditional on ordering)",
            t_no["gmv"].to_numpy(dtype=float),
            c_no["gmv"].to_numpy(dtype=float),
            "INR / order",
            "Conditional on placed night orders (selection warning)",
        ),
        _welch_ttest_summary(
            "Night variable margin / assigned user (pre-fixed)",
            t_u["post_night_var_margin"].to_numpy(dtype=float),
            c_u["post_night_var_margin"].to_numpy(dtype=float),
            "INR / user",
            "ITT net_rev - rider - packaging",
        ),
        _welch_ttest_summary(
            "Night variable margin / order (pre-fixed)",
            t_no["contribution_margin_pre_fixed"].to_numpy(dtype=float),
            c_no["contribution_margin_pre_fixed"].to_numpy(dtype=float),
            "INR / order",
            "Reflects ₹25 delivery fee foregone in free_delivery",
        ),
        _welch_ttest_summary(
            "Night contribution margin / assigned user",
            t_u["post_night_cm"].to_numpy(dtype=float),
            c_u["post_night_cm"].to_numpy(dtype=float),
            "INR / user",
            "ITT including allocated fixed night store cost",
        ),
        _welch_ttest_summary(
            "Night contribution margin / order",
            t_no["contribution_margin"].to_numpy(dtype=float),
            c_no["contribution_margin"].to_numpy(dtype=float),
            "INR / order",
            "Includes allocated fixed night store cost",
        ),
        _welch_ttest_summary(
            "Total (Day+Night) net revenue / assigned user",
            t_u["post_total_net_revenue"].to_numpy(dtype=float),
            c_u["post_total_net_revenue"].to_numpy(dtype=float),
            "INR / user",
            "Post-launch W9–W16 overall",
        ),
        _welch_ttest_summary(
            "Total (Day+Night) variable margin / assigned user",
            t_u["post_total_var_margin"].to_numpy(dtype=float),
            c_u["post_total_var_margin"].to_numpy(dtype=float),
            "INR / user",
            "Post-launch W9–W16 overall",
        ),
    ]
    itt_df = pd.DataFrame(itt_rows)

    # 4. Weekly novelty curve (Weeks 9–16)
    weekly_rows = []
    for wk in range(9, 17):
        tw = weekly_df[(weekly_df["week_num"] == wk) & (weekly_df["experiment_group"] == "free_delivery")]
        cw = weekly_df[(weekly_df["week_num"] == wk) & (weekly_df["experiment_group"] == "control")]
        ord_res = _welch_ttest_summary(
            f"W{wk} night orders/user",
            tw["night_orders"].to_numpy(dtype=float),
            cw["night_orders"].to_numpy(dtype=float),
            "orders/user",
        )
        conv_res = _two_prop_ztest_summary(
            f"W{wk} conversion",
            tw["night_converted"].to_numpy(dtype=float),
            cw["night_converted"].to_numpy(dtype=float),
            "proportion",
        )
        weekly_rows.append(
            {
                "week_num": wk,
                "control_orders_per_user": ord_res["control_mean"],
                "treatment_orders_per_user": ord_res["treatment_mean"],
                "orders_diff": ord_res["abs_diff"],
                "orders_lift_pct": ord_res["lift_pct"],
                "orders_ci_low": ord_res["ci_low"],
                "orders_ci_high": ord_res["ci_high"],
                "orders_p_value": ord_res["p_value"],
                "control_conv_pct": 100.0 * conv_res["control_mean"],
                "treatment_conv_pct": 100.0 * conv_res["treatment_mean"],
                "conv_lift_pp": 100.0 * conv_res["abs_diff"],
            }
        )
    novelty_df = pd.DataFrame(weekly_rows)
    lr = stats.linregress(novelty_df["week_num"], novelty_df["orders_lift_pct"])
    novelty_trend = {
        "slope_pct_per_week": float(lr.slope),
        "intercept": float(lr.intercept),
        "r_value": float(lr.rvalue),
        "p_value": float(lr.pvalue),
        "std_err": float(lr.stderr),
    }

    # 5. City heterogeneity & break-even orders/store-night (₹25 fee vs ₹0 fee)
    city_rows = []
    for city in config.CANONICAL_CITIES:
        t_uc = t_u[t_u["city"] == city]
        c_uc = c_u[c_u["city"] == city]
        t_nc = t_no[t_no["city"] == city]
        c_nc = c_no[c_no["city"] == city]

        c_opu = float(c_uc["post_night_orders"].mean())
        t_opu = float(t_uc["post_night_orders"].mean())
        lift_pct = 100.0 * (t_opu / c_opu - 1.0)
        c_vm = float(c_nc["contribution_margin_pre_fixed"].mean())
        t_vm = float(t_nc["contribution_margin_pre_fixed"].mean())
        be_ctrl = config.NIGHT_STORE_COST_PER_NIGHT / c_vm if c_vm > 0 else np.nan
        be_treat = config.NIGHT_STORE_COST_PER_NIGHT / t_vm if t_vm > 0 else np.nan
        actual_opsn = (len(t_nc) + len(c_nc)) / (4 * 56)

        city_rows.append(
            {
                "city": city,
                "control_orders_per_user": c_opu,
                "treatment_orders_per_user": t_opu,
                "lift_pct": lift_pct,
                "control_var_margin_per_order": c_vm,
                "treatment_var_margin_per_order": t_vm,
                "breakeven_orders_per_store_night_control_25": be_ctrl,
                "breakeven_orders_per_store_night_free_0": be_treat,
                "actual_avg_orders_per_store_night": actual_opsn,
                "control_cm_per_user": float(c_uc["post_night_cm"].mean()),
                "treatment_cm_per_user": float(t_uc["post_night_cm"].mean()),
            }
        )
    city_het_df = pd.DataFrame(city_rows)

    # Overall break-even orders/store-night
    overall_c_vm = float(c_no["contribution_margin_pre_fixed"].mean())
    overall_t_vm = float(t_no["contribution_margin_pre_fixed"].mean())
    breakeven_overall = {
        "control_25_var_margin_per_order": overall_c_vm,
        "free_0_var_margin_per_order": overall_t_vm,
        "breakeven_control_25_orders_per_store_night": config.NIGHT_STORE_COST_PER_NIGHT / overall_c_vm,
        "breakeven_free_0_orders_per_store_night": config.NIGHT_STORE_COST_PER_NIGHT / overall_t_vm,
        "actual_avg_orders_per_store_night": len(night_orders_df) / (16 * 56),
    }

    # 6. Threats to validity — SUTVA / shared rider-pool delivery-time & SLA proxy
    sla_by_week = (
        night_orders_df.groupby("week_num")
        .agg(
            night_orders=("gmv", "count"),
            avg_delivered_minutes=("delivered_minutes", "mean"),
            on_time_pct=("is_on_time", lambda s: 100.0 * s.mean()),
        )
        .reset_index()
    )
    sla_by_group = _welch_ttest_summary(
        "Night delivered_minutes (SUTVA rider-pool check)",
        t_no["delivered_minutes"].to_numpy(dtype=float),
        c_no["delivered_minutes"].to_numpy(dtype=float),
        "minutes",
        "Checks whether treatment orders experience differential rider congestion",
    )

    # Save structured outputs
    balance_df.to_csv(config.PROCESSED_DIR / "exp_balance.csv", index=False)
    compliance_df.to_csv(config.PROCESSED_DIR / "exp_compliance.csv", index=False)
    itt_df.to_csv(config.PROCESSED_DIR / "exp_itt_results.csv", index=False)
    novelty_df.to_csv(config.PROCESSED_DIR / "exp_novelty_weekly.csv", index=False)
    city_het_df.to_csv(config.PROCESSED_DIR / "exp_city_heterogeneity.csv", index=False)
    sla_by_week.to_csv(config.PROCESSED_DIR / "exp_sutva_sla_weekly.csv", index=False)

    meta = {
        "srm": srm_summary,
        "city_balance_chi2": float(chi2_city),
        "city_balance_p_value": float(p_city),
        "novelty_trend": novelty_trend,
        "breakeven_overall": breakeven_overall,
        "sutva_delivered_minutes_test": sla_by_group,
    }
    (config.PROCESSED_DIR / "exp_summary.json").write_text(
        json.dumps(meta, indent=2), encoding="utf-8"
    )

    return {
        "meta": meta,
        "balance": balance_df,
        "compliance": compliance_df,
        "itt": itt_df,
        "novelty": novelty_df,
        "city_het": city_het_df,
        "sla_by_week": sla_by_week,
    }


def main() -> None:
    res = run_experiment_readout()
    m = res["meta"]
    print("=== SRM CHECK ===")
    print(m["srm"])
    print(f"\nCity balance chi2={m['city_balance_chi2']:.4f}, p={m['city_balance_p_value']:.4f}")
    print("\n=== PRE-LAUNCH BALANCE ===")
    print(res["balance"].to_string(index=False))
    print("\n=== COMPLIANCE AUDIT ===")
    print(res["compliance"].to_string(index=False))
    print("\n=== PRIMARY ITT EFFECTS (ALL 42,000 USERS) ===")
    print(
        res["itt"][
            ["metric", "control_mean", "treatment_mean", "abs_diff", "lift_pct", "ci_low", "ci_high", "p_value"]
        ].to_string(index=False)
    )
    print("\n=== WEEKLY NOVELTY CURVE ===")
    print(
        res["novelty"][
            ["week_num", "control_orders_per_user", "treatment_orders_per_user", "orders_lift_pct", "orders_p_value"]
        ].to_string(index=False)
    )
    print(f"Novelty linear trend: slope={m['novelty_trend']['slope_pct_per_week']:+.3f}%/wk, p={m['novelty_trend']['p_value']:.4f}")
    print("\n=== CITY HETEROGENEITY & BREAK-EVEN ===")
    print(res["city_het"].to_string(index=False))
    print("\nOverall break-even:", m["breakeven_overall"])
    print("\n=== SUTVA RIDER-POOL CHECK (WEEKLY) ===")
    print(res["sla_by_week"].to_string(index=False))


if __name__ == "__main__":
    main()
