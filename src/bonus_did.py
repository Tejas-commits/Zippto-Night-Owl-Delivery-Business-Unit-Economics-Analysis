"""Phase 4 Bonus A — Daytime Habit / Halo Effect (Causal DiD vs Observational).

Runs sql/05_did_and_forecast_base.sql and estimates:
  1. Non-causal observational comparison (night adopters vs non-adopters)
  2. Causal Difference-in-Differences (customer-clustered SEs) for daytime
     orders, GMV, and variable margin (+ city fixed-effects robustness spec)
  3. Event-study parallel trends check across Weeks 1–16 with joint F-test
     on pre-launch Weeks 1–8.
"""

from __future__ import annotations

import json
import duckdb
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from src import config


def run_did_analysis() -> dict:
    """Execute SQL panel build and run observational + causal DiD analysis."""
    assert config.DUCKDB_PATH.exists(), "Run pipeline & unit_economics first."
    sql_script = (config.SQL_DIR / "05_did_and_forecast_base.sql").read_text(encoding="utf-8")

    con = duckdb.connect(str(config.DUCKDB_PATH))
    try:
        con.execute(sql_script)
        panel = con.execute("SELECT * FROM did_daytime_panel").df()
        wk_df = con.execute("SELECT * FROM did_weekly_event_panel").df()
    finally:
        con.close()

    # 1. Non-causal observational comparison (illustrates selection bias!)
    obs_summary = (
        panel.groupby(["is_night_adopter", "period"])
        .agg(
            users=("customer_id", "nunique"),
            mean_day_orders=("day_orders", "mean"),
            mean_day_gmv=("day_gmv", "mean"),
            mean_day_var_margin=("day_var_margin", "mean"),
        )
        .reset_index()
    )
    obs_piv = obs_summary.pivot(index="is_night_adopter", columns="period", values="mean_day_orders")
    obs_naive_post_diff = float(obs_piv.loc[1, "post"] - obs_piv.loc[0, "post"])
    obs_adopter_pre_diff = float(obs_piv.loc[1, "pre"] - obs_piv.loc[0, "pre"])
    obs_adopter_change = float(obs_piv.loc[1, "post"] - obs_piv.loc[1, "pre"])
    obs_nonadopter_change = float(obs_piv.loc[0, "post"] - obs_piv.loc[0, "pre"])

    # 2. Causal DiD (customer-clustered SEs)
    panel["treat_post"] = panel["is_treat"] * panel["is_post"]
    did_rows = []
    for col, label in [
        ("day_orders", "Daytime orders / user (8-wk period)"),
        ("day_gmv", "Daytime GMV / user (8-wk period, INR)"),
        ("day_var_margin", "Daytime variable margin / user (8-wk period, INR)"),
    ]:
        # Primary OLS spec
        m_main = smf.ols(f"{col} ~ is_treat + is_post + treat_post", data=panel).fit(
            cov_type="cluster", cov_kwds={"groups": panel["customer_id"]}
        )
        ci_main = m_main.conf_int().loc["treat_post"]

        # Robustness spec with city fixed effects
        m_city = smf.ols(f"{col} ~ is_treat + is_post + treat_post + C(city)", data=panel).fit(
            cov_type="cluster", cov_kwds={"groups": panel["customer_id"]}
        )
        ci_city = m_city.conf_int().loc["treat_post"]

        pre_ctrl_mean = float(panel[(panel["is_treat"] == 0) & (panel["is_post"] == 0)][col].mean())
        did_rows.append(
            {
                "outcome": label,
                "spec": "Main (no city FE)",
                "pre_control_mean": pre_ctrl_mean,
                "did_estimate": float(m_main.params["treat_post"]),
                "se_clustered": float(m_main.bse["treat_post"]),
                "t_stat": float(m_main.tvalues["treat_post"]),
                "p_value": float(m_main.pvalues["treat_post"]),
                "ci_low": float(ci_main[0]),
                "ci_high": float(ci_main[1]),
                "lift_vs_pre_ctrl_pct": 100.0 * float(m_main.params["treat_post"]) / pre_ctrl_mean,
            }
        )
        did_rows.append(
            {
                "outcome": label,
                "spec": "Robustness (+ city FE)",
                "pre_control_mean": pre_ctrl_mean,
                "did_estimate": float(m_city.params["treat_post"]),
                "se_clustered": float(m_city.bse["treat_post"]),
                "t_stat": float(m_city.tvalues["treat_post"]),
                "p_value": float(m_city.pvalues["treat_post"]),
                "ci_low": float(ci_city[0]),
                "ci_high": float(ci_city[1]),
                "lift_vs_pre_ctrl_pct": 100.0 * float(m_city.params["treat_post"]) / pre_ctrl_mean,
            }
        )
    did_df = pd.DataFrame(did_rows)

    # 3. Event-study parallel trends check (reference week = W8, last pre-launch week)
    event_rows = []
    for wk in range(1, 17):
        sub = wk_df[wk_df["week_num"] == wk]
        t_vals = sub[sub["is_treat"] == 1]["day_orders"].to_numpy(dtype=float)
        c_vals = sub[sub["is_treat"] == 0]["day_orders"].to_numpy(dtype=float)
        diff = float(np.mean(t_vals) - np.mean(c_vals))
        se = float(np.sqrt(np.var(t_vals, ddof=1) / len(t_vals) + np.var(c_vals, ddof=1) / len(c_vals)))
        event_rows.append(
            {
                "week_num": wk,
                "is_post_launch": bool(wk >= 9),
                "control_mean": float(np.mean(c_vals)),
                "treatment_mean": float(np.mean(t_vals)),
                "diff_treat_minus_ctrl": diff,
                "se": se,
                "ci_low": diff - 1.96 * se,
                "ci_high": diff + 1.96 * se,
            }
        )
    event_df = pd.DataFrame(event_rows)

    # Joint F-test on pre-launch Weeks 1–7 interaction terms (vs reference week W8)
    pre_wk = wk_df[wk_df["week_num"] <= 8].copy()
    pre_model = smf.ols(
        "day_orders ~ is_treat * C(week_num, Treatment(reference=8))",
        data=pre_wk,
    ).fit(cov_type="cluster", cov_kwds={"groups": pre_wk["customer_id"]})
    interaction_terms = [
        p for p in pre_model.params.index if p.startswith("is_treat:C(week_num")
    ]
    restriction = " = 0, ".join(interaction_terms) + " = 0"
    f_test = pre_model.wald_test(restriction, scalar=True)
    parallel_trends = {
        "reference_week": 8,
        "tested_weeks": list(range(1, 8)),
        "stat": float(f_test.statistic),
        "p_value": float(f_test.pvalue),
        "parallel_trends_holds_p_gt_005": bool(float(f_test.pvalue) > 0.05),
    }

    # Save structured outputs
    obs_summary.to_csv(config.PROCESSED_DIR / "did_observational_summary.csv", index=False)
    did_df.to_csv(config.PROCESSED_DIR / "did_results.csv", index=False)
    event_df.to_csv(config.PROCESSED_DIR / "did_event_study.csv", index=False)

    meta = {
        "panel_rows": int(len(panel)),
        "observational": {
            "naive_post_diff_adopter_vs_non": obs_naive_post_diff,
            "pre_existing_diff_adopter_vs_non": obs_adopter_pre_diff,
            "adopter_post_minus_pre": obs_adopter_change,
            "nonadopter_post_minus_pre": obs_nonadopter_change,
        },
        "parallel_trends_test": parallel_trends,
    }
    (config.PROCESSED_DIR / "did_summary.json").write_text(
        json.dumps(meta, indent=2), encoding="utf-8"
    )
    return {"meta": meta, "obs": obs_summary, "did": did_df, "event": event_df}


def main() -> None:
    res = run_did_analysis()
    print("=== OBSERVATIONAL COMPARISON (NON-CAUSAL) ===")
    print(res["obs"].to_string(index=False))
    print("Obs summary:", res["meta"]["observational"])
    print("\n=== CAUSAL DIFFERENCE-IN-DIFFERENCES (CUSTOMER-CLUSTERED SEs) ===")
    print(res["did"].to_string(index=False))
    print("\n=== PARALLEL TRENDS PRE-LAUNCH TEST (W1–W7 vs W8) ===")
    print(res["meta"]["parallel_trends_test"])


if __name__ == "__main__":
    main()
