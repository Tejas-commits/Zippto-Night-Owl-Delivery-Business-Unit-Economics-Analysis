"""Phase 1 (M1) verification tests: exact counts + independent Pandas vs DuckDB parity."""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd
import pytest

from src import config


@pytest.fixture(scope="module")
def duck_con() -> duckdb.DuckDBPyConnection:
    assert config.DUCKDB_PATH.exists(), "Run `python -m src.pipeline` first."
    con = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    yield con
    con.close()


@pytest.fixture(scope="module")
def pandas_cleaned() -> dict[str, pd.DataFrame | int]:
    """Completely independent Pandas cleaning implementation for parity cross-checks."""
    raw = pd.read_csv(config.RAW_ORDERS_CSV)
    stores = pd.read_csv(config.RAW_STORES_CSV)

    raw_rows = len(raw)
    raw_utc = int((raw["source_system"] == "legacy_pos").sum())

    df = raw.copy()
    df["city_clean"] = df["city"].astype(str).str.strip().str.lower().map(config.CITY_MAP)
    assert df["city_clean"].notna().all(), "Pandas found unmapped city values."

    utc_mask = df["source_system"] == "legacy_pos"
    ts_ist = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    ts_ist.loc[utc_mask] = (
        pd.to_datetime(df.loc[utc_mask, "created_at"], utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    ts_ist.loc[~utc_mask] = pd.to_datetime(df.loc[~utc_mask, "created_at"])
    df["ts_ist"] = ts_ist
    df["is_night"] = df["ts_ist"].dt.hour.isin(config.NIGHT_HOURS)
    df["is_post_launch"] = df["ts_ist"] >= pd.Timestamp(config.LAUNCH_TS_IST)

    # Sort identically to DuckDB tie-breaker
    df["_src_rank"] = np.where(df["source_system"] == "app", 0, 1)
    df["_test_rank"] = np.where(df["is_test"], 1, 0)
    df = df.sort_values(["order_id", "_src_rank", "_test_rank", "created_at"])

    removed_dups = df[df.duplicated(subset=["order_id"], keep="first")]
    dedup = df.drop_duplicates(subset=["order_id"], keep="first")
    non_test = dedup[~dedup["is_test"]].copy()

    delivered = non_test[non_test["status"] == "DELIVERED"].copy()
    cancelled = non_test[non_test["status"] == "CANCELLED"].copy()
    refunds = non_test[non_test["status"] == "REFUNDED"].copy()
    refunds["base_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)

    ref_linked = refunds.merge(
        delivered[["order_id", "is_night", "gmv"]],
        left_on="base_order_id",
        right_on="order_id",
        how="left",
        suffixes=("_ref", "_orig"),
    )

    store_mismatch = int(
        (df.merge(stores[["store_id", "city"]], on="store_id", suffixes=("", "_store"))
           .eval("city_clean != city_store")).sum()
    )

    return {
        "raw_rows": raw_rows,
        "raw_utc": raw_utc,
        "dups_removed_total": len(removed_dups),
        "dups_removed_non_test": int((~removed_dups["is_test"]).sum()),
        "dups_removed_test": int(removed_dups["is_test"].sum()),
        "store_mismatch": store_mismatch,
        "delivered": delivered,
        "cancelled": cancelled,
        "refunds": ref_linked,
    }


def test_exact_cleaning_counts(duck_con: duckdb.DuckDBPyConnection) -> None:
    assert duck_con.execute("SELECT COUNT(*) FROM raw_orders").fetchone()[0] == 340_249
    assert (
        duck_con.execute("SELECT COUNT(*) FROM stg_orders_normalized WHERE is_utc_source").fetchone()[0]
        == 102_224
    )
    assert duck_con.execute("SELECT COUNT(*) FROM stg_orders_removed_dups").fetchone()[0] == 3_702
    assert (
        duck_con.execute(
            "SELECT COUNT(*) FROM stg_orders_removed_dups WHERE NOT is_test"
        ).fetchone()[0]
        == 3_685
    )
    assert (
        duck_con.execute(
            "SELECT COUNT(*) FROM stg_orders_removed_dups WHERE is_test"
        ).fetchone()[0]
        == 17
    )
    assert duck_con.execute("SELECT COUNT(*) FROM orders_delivered_clean").fetchone()[0] == 316_981
    assert duck_con.execute("SELECT COUNT(*) FROM orders_refunds_clean").fetchone()[0] == 10_005
    assert duck_con.execute("SELECT COUNT(*) FROM orders_cancelled_clean").fetchone()[0] == 8_661


def test_city_integrity_and_zero_duplicates(duck_con: duckdb.DuckDBPyConnection) -> None:
    assert (
        duck_con.execute(
            "SELECT COUNT(*) FROM stg_orders_normalized WHERE city_clean IS NULL"
        ).fetchone()[0]
        == 0
    )
    assert (
        duck_con.execute(
            """
            SELECT COUNT(*)
            FROM stg_orders_normalized o
            JOIN dim_stores s ON o.store_id = s.store_id
            WHERE o.city_clean <> s.city
            """
        ).fetchone()[0]
        == 0
    )
    for tbl in ("orders_delivered_clean", "orders_cancelled_clean"):
        total, uniq = duck_con.execute(
            f"SELECT COUNT(*), COUNT(DISTINCT order_id) FROM {tbl}"
        ).fetchone()
        assert total == uniq
    total_r, uniq_r = duck_con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT refund_order_id) FROM orders_refunds_clean"
    ).fetchone()
    assert total_r == uniq_r


def test_refund_linkage_and_timestamp_trap(duck_con: duckdb.DuckDBPyConnection) -> None:
    orphans = duck_con.execute(
        "SELECT COUNT(*) FROM orders_refunds_clean WHERE orig_ts_ist IS NULL"
    ).fetchone()[0]
    assert orphans == 0

    over_refunds = duck_con.execute(
        "SELECT COUNT(*) FROM orders_refunds_clean WHERE (-refund_gmv) > orig_gmv + 0.01"
    ).fetchone()[0]
    assert over_refunds == 0

    night_refunded_in_day = duck_con.execute(
        """
        SELECT COUNT(*)
        FROM orders_refunds_clean
        WHERE orig_is_night = TRUE AND ref_is_night = FALSE
        """
    ).fetchone()[0]
    assert night_refunded_in_day == 1_357


def test_pandas_vs_duckdb_parquet_parity(pandas_cleaned: dict[str, pd.DataFrame | int]) -> None:
    assert pandas_cleaned["raw_rows"] == 340_249
    assert pandas_cleaned["raw_utc"] == 102_224
    assert pandas_cleaned["dups_removed_total"] == 3_702
    assert pandas_cleaned["dups_removed_non_test"] == 3_685
    assert pandas_cleaned["dups_removed_test"] == 17
    assert pandas_cleaned["store_mismatch"] == 0

    pd_deliv = pandas_cleaned["delivered"]
    pd_ref = pandas_cleaned["refunds"]
    pd_canc = pandas_cleaned["cancelled"]

    dk_deliv = pd.read_parquet(config.ORDERS_DELIVERED_PARQUET)
    dk_ref = pd.read_parquet(config.ORDERS_REFUNDS_PARQUET)
    dk_canc = pd.read_parquet(config.ORDERS_CANCELLED_PARQUET)

    # Row counts match exactly
    assert len(pd_deliv) == len(dk_deliv) == 316_981
    assert len(pd_ref) == len(dk_ref) == 10_005
    assert len(pd_canc) == len(dk_canc) == 8_661

    # Night & post-launch splits match exactly
    assert int(pd_deliv["is_night"].sum()) == int(dk_deliv["is_night"].sum())
    assert int(pd_deliv["is_post_launch"].sum()) == int(dk_deliv["is_post_launch"].sum())
    assert int(pd_ref["is_night_orig"].sum()) == int(dk_ref["orig_is_night"].sum())

    # GMV & refund sums match within floating-point precision
    assert abs(pd_deliv["gmv"].sum() - dk_deliv["gmv"].sum()) < 1e-4
    assert abs(pd_deliv["discount"].sum() - dk_deliv["discount"].sum()) < 1e-4
    assert abs(pd_deliv["delivery_fee"].sum() - dk_deliv["delivery_fee"].sum()) < 1e-4
    assert abs(pd_ref["gmv_ref"].sum() - dk_ref["refund_gmv"].sum()) < 1e-4

    # Audit CSV exists and is non-empty
    assert config.CLEANING_AUDIT_CSV.exists()
    audit_df = pd.read_csv(config.CLEANING_AUDIT_CSV)
    assert len(audit_df) >= 20
