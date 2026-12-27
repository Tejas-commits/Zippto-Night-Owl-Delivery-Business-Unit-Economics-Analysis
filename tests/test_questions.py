"""Phase 2 (M3) Q1-Q12 cross-check: DuckDB SQL vs independent Pandas vs targets."""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd
import pytest

from src import config
from src.questions import parse_tagged_queries


@pytest.fixture(scope="module")
def duck_con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    yield con
    con.close()


@pytest.fixture(scope="module")
def queries() -> dict[str, str]:
    sql_text = (config.SQL_DIR / "03_questions_q1_q12.sql").read_text(encoding="utf-8")
    qs = parse_tagged_queries(sql_text)
    assert len(qs) == 12
    return qs


@pytest.fixture(scope="module")
def pd_base() -> dict[str, pd.DataFrame]:
    deliv = pd.read_parquet(config.ORDERS_DELIVERED_PARQUET)
    ref = pd.read_parquet(config.ORDERS_REFUNDS_PARQUET)
    exp = pd.read_csv(config.RAW_EXPERIMENT_CSV)
    rc = pd.read_csv(config.RAW_RIDER_COST_CSV)
    stores = pd.read_csv(config.RAW_STORES_CSV)

    post = deliv[deliv["is_post_launch"]].copy()
    post_ref = ref[ref["orig_is_post_launch"]].copy()

    ref_by_order = post_ref.groupby("base_order_id")["refund_gmv"].sum().rename("refund_gmv")
    post = post.merge(ref_by_order, left_on="order_id", right_index=True, how="left")
    post["refund_gmv"] = post["refund_gmv"].fillna(0.0)
    post["net_gmv"] = post["gmv"] + post["refund_gmv"]

    post = post.merge(rc, left_on="order_hour_ist", right_on="hour", how="left")
    post["net_rev"] = (
        config.GROSS_MARGIN_RATE * (post["gmv"] - post["discount"]) + post["delivery_fee"]
    )
    post["var_cost"] = post["rider_cost_per_order"] + config.PACKAGING_COST_PER_ORDER

    return {"deliv": deliv, "post": post, "ref": ref, "exp": exp, "stores": stores}


def test_q1_delivered_orders(duck_con, queries, pd_base) -> None:
    sql_val = int(duck_con.execute(queries["Q1"]).fetchone()[0])
    pd_val = len(pd_base["deliv"])
    assert sql_val == pd_val == 316_981


def test_q2_net_gmv_by_city_ranked(duck_con, queries, pd_base) -> None:
    sql_df = duck_con.execute(queries["Q2"]).df()
    pd_df = (
        pd_base["post"]
        .groupby("city")["net_gmv"]
        .sum()
        .sort_values(ascending=False)
    )
    expected = {
        "Bengaluru": 32_123_771.74,
        "Mumbai": 29_164_027.49,
        "Gurugram": 17_017_372.66,
        "Hyderabad": 16_815_852.52,
    }
    assert list(sql_df["city"]) == list(expected.keys())
    for _, r in sql_df.iterrows():
        city = r["city"]
        assert abs(r["net_gmv"] - expected[city]) < 0.05
        assert abs(r["net_gmv"] - pd_df[city]) < 0.05


def test_q3_night_share(duck_con, queries, pd_base) -> None:
    r = duck_con.execute(queries["Q3"]).df().iloc[0]
    post = pd_base["post"]
    pd_night = int(post["is_night"].sum())
    pd_total = len(post)
    pd_pct = 100.0 * pd_night / pd_total
    assert int(r["night_orders"]) == pd_night == 29_343
    assert int(r["total_orders"]) == pd_total == 173_726
    assert abs(r["night_share_pct"] - 16.8904) < 0.001
    assert abs(r["night_share_pct"] - pd_pct) < 0.001


def test_q4_aov_night_vs_day(duck_con, queries, pd_base) -> None:
    sql_df = duck_con.execute(queries["Q4"]).df().set_index("day_night")
    post = pd_base["post"]
    assert abs(sql_df.loc["Night", "aov_inr"] - 475.08) < 0.02
    assert abs(sql_df.loc["Day", "aov_inr"] - 575.30) < 0.02
    assert abs(sql_df.loc["Night", "aov_inr"] - post[post["is_night"]]["gmv"].mean()) < 0.01
    assert abs(sql_df.loc["Day", "aov_inr"] - post[~post["is_night"]]["gmv"].mean()) < 0.01


def test_q5_on_time_pct(duck_con, queries, pd_base) -> None:
    sql_df = duck_con.execute(queries["Q5"]).df().set_index("day_night")
    post = pd_base["post"]
    pd_night = 100.0 * (post[post["is_night"]]["delivered_minutes"] <= post[post["is_night"]]["promised_minutes"]).mean()
    pd_day = 100.0 * (post[~post["is_night"]]["delivered_minutes"] <= post[~post["is_night"]]["promised_minutes"]).mean()
    assert abs(sql_df.loc["Night", "on_time_pct"] - 80.31) < 0.02
    assert abs(sql_df.loc["Day", "on_time_pct"] - 66.58) < 0.02
    assert abs(sql_df.loc["Night", "on_time_pct"] - pd_night) < 0.02
    assert abs(sql_df.loc["Day", "on_time_pct"] - pd_day) < 0.02


def test_q6_contribution_margin_per_order(duck_con, queries, pd_base) -> None:
    sql_df = duck_con.execute(queries["Q6"]).df().set_index("segment")
    post = pd_base["post"]
    night = post[post["is_night"]]
    day = post[~post["is_night"]]

    fixed_total = 16 * 56 * config.NIGHT_STORE_COST_PER_NIGHT
    pd_night_cm = (night["net_rev"].sum() - night["var_cost"].sum() - fixed_total) / len(night)
    pd_day_cm = (day["net_rev"].sum() - day["var_cost"].sum()) / len(day)

    assert abs(sql_df.loc["Night", "cm_per_order_inr"] - (-21.52)) < 0.02
    assert abs(sql_df.loc["Day", "cm_per_order_inr"] - 97.17) < 0.02
    assert abs(sql_df.loc["Night", "cm_per_order_inr"] - pd_night_cm) < 0.01
    assert abs(sql_df.loc["Day", "cm_per_order_inr"] - pd_day_cm) < 0.01


def test_q7_worst_night_city(duck_con, queries, pd_base) -> None:
    sql_df = duck_con.execute(queries["Q7"]).df()
    assert sql_df.iloc[0]["city"] == "Hyderabad"
    expected = {
        "Hyderabad": -52.14,
        "Gurugram": -50.65,
        "Mumbai": -9.41,
        "Bengaluru": -1.77,
    }
    night = pd_base["post"][pd_base["post"]["is_night"]]
    for _, r in sql_df.iterrows():
        city = r["city"]
        sub = night[night["city"] == city]
        pd_cm = (sub["net_rev"].sum() - sub["var_cost"].sum() - 4 * 56 * config.NIGHT_STORE_COST_PER_NIGHT) / len(sub)
        assert abs(r["night_cm_per_order_inr"] - expected[city]) < 0.02
        assert abs(r["night_cm_per_order_inr"] - pd_cm) < 0.01


def test_q8_night_repeat_rate(duck_con, queries, pd_base) -> None:
    r = duck_con.execute(queries["Q8"]).df().iloc[0]
    counts = pd_base["post"][pd_base["post"]["is_night"]].groupby("customer_id").size()
    pd_rep = int((counts >= 2).sum())
    pd_tot = len(counts)
    assert int(r["repeat_customers"]) == pd_rep == 7_687
    assert int(r["total_night_customers"]) == pd_tot == 8_968
    assert abs(r["night_repeat_rate_pct"] - 85.72) < 0.02


def test_q9_refund_rate_linked_to_parent_order(duck_con, queries, pd_base) -> None:
    sql_df = duck_con.execute(queries["Q9"]).df().set_index("day_night")
    post = pd_base["post"]
    night = post[post["is_night"]]
    day = post[~post["is_night"]]
    pd_night_rate = 100.0 * abs(night["refund_gmv"].sum()) / night["gmv"].sum()
    pd_day_rate = 100.0 * abs(day["refund_gmv"].sum()) / day["gmv"].sum()

    assert abs(sql_df.loc["Night", "refund_rate_pct"] - 2.72) < 0.02
    assert abs(sql_df.loc["Day", "refund_rate_pct"] - 1.81) < 0.02
    assert abs(sql_df.loc["Night", "refund_rate_pct"] - pd_night_rate) < 0.02
    assert abs(sql_df.loc["Day", "refund_rate_pct"] - pd_day_rate) < 0.02


def test_q10_duplicates_and_q11_utc(duck_con, queries) -> None:
    q10 = duck_con.execute(queries["Q10"]).df().iloc[0]
    assert int(q10["total_dup_rows_removed"]) == 3_702
    assert int(q10["non_test_dup_rows_removed"]) == 3_685
    assert int(q10["test_dup_rows_removed"]) == 17

    q11 = int(duck_con.execute(queries["Q11"]).fetchone()[0])
    assert q11 == 102_224


def test_q12_experiment_itt(duck_con, queries, pd_base) -> None:
    sql_df = duck_con.execute(queries["Q12"]).df().set_index("experiment_group")
    night_counts = (
        pd_base["post"][pd_base["post"]["is_night"]]
        .groupby("customer_id")
        .size()
        .rename("n")
    )
    panel = pd_base["exp"].merge(night_counts, on="customer_id", how="left")
    panel["n"] = panel["n"].fillna(0)
    means = panel.groupby("experiment_group")["n"].mean()
    pd_lift = 100.0 * (means["free_delivery"] / means["control"] - 1.0)

    assert abs(sql_df.loc["free_delivery", "orders_per_assigned_user"] - 0.7467) < 0.0005
    assert abs(sql_df.loc["control", "orders_per_assigned_user"] - 0.6501) < 0.0005
    assert abs(sql_df.loc["free_delivery", "lift_pct_free_vs_control"] - 14.8550) < 0.01
    assert abs(sql_df.loc["free_delivery", "lift_pct_free_vs_control"] - pd_lift) < 0.01


def test_answer_table_exports_exist() -> None:
    csv_path = config.REPORT_DIR / "q1_q12_answer_table.csv"
    md_path = config.REPORT_DIR / "q1_q12_answer_table.md"
    assert csv_path.exists()
    assert md_path.exists()
    df = pd.read_csv(csv_path)
    assert len(df) == 12
    assert set(df["question_id"]) == {f"Q{i}" for i in range(1, 13)}
