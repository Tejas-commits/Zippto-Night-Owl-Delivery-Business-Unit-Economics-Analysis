"""Phase 2 (M2) unit economics builder and summary exporter.

Runs sql/02_unit_economics.sql on data/processed/zippto.duckdb, exports
data/processed/store_night_spine.parquet, and provides helper loaders for
city/hour/week/store summaries.
"""

from __future__ import annotations

import duckdb
import pandas as pd

from src import config


def build_unit_economics() -> dict[str, pd.DataFrame]:
    """Execute 02_unit_economics.sql and export store_night_spine.parquet."""
    assert config.DUCKDB_PATH.exists(), "Run `python -m src.pipeline` first."
    sql_script = (config.SQL_DIR / "02_unit_economics.sql").read_text(encoding="utf-8")

    con = duckdb.connect(str(config.DUCKDB_PATH))
    try:
        con.execute(sql_script)

        # Export explicit store-night spine to Parquet (compact for cloud deploy)
        spine_posix = config.STORE_NIGHT_SPINE_PARQUET.as_posix()
        con.execute(
            f"COPY store_night_spine TO '{spine_posix}' (FORMAT PARQUET, COMPRESSION ZSTD)"
        )

        # Export order-level UE view/parquet? Wait: keep Parquet set minimal & fast;
        # we can export summary CSVs for quick inspection in data/processed/
        outputs = {
            "spine": con.execute("SELECT * FROM store_night_spine").df(),
            "city_day_night": con.execute("SELECT * FROM vw_ue_city_day_night").df(),
            "city_hour_band": con.execute("SELECT * FROM vw_ue_city_hour_band").df(),
            "week_day_night": con.execute("SELECT * FROM vw_ue_week_day_night").df(),
            "store_night": con.execute("SELECT * FROM vw_ue_store_night").df(),
        }
        outputs["city_day_night"].to_csv(config.PROCESSED_DIR / "ue_city_day_night.csv", index=False)
        outputs["city_hour_band"].to_csv(config.PROCESSED_DIR / "ue_city_hour_band.csv", index=False)
        outputs["week_day_night"].to_csv(config.PROCESSED_DIR / "ue_week_day_night.csv", index=False)
        outputs["store_night"].to_csv(config.PROCESSED_DIR / "ue_store_night.csv", index=False)
        return outputs
    finally:
        con.close()


def main() -> None:
    outputs = build_unit_economics()
    spine = outputs["spine"]
    print(f"store_night_spine: {len(spine)} rows | fixed cost sum: INR {spine['fixed_night_store_cost'].sum():,.2f}")
    print(f"Zero-order store-nights: {int(spine['is_zero_order_night'].sum())}")
    print("\n=== CITY × DAY/NIGHT (POST-LAUNCH) ===")
    print(outputs["city_day_night"].to_string(index=False))
    print("\n=== STORE-LEVEL NIGHT ECONOMICS (WORST 5 / BEST 5) ===")
    sn = outputs["store_night"]
    print("Worst 5:")
    print(sn.head(5)[["store_id", "city", "total_night_orders", "avg_orders_per_night", "cm_per_order", "cm_per_order_refund_adj", "on_time_pct"]].to_string(index=False))
    print("Best 5:")
    print(sn.tail(5)[["store_id", "city", "total_night_orders", "avg_orders_per_night", "cm_per_order", "cm_per_order_refund_adj", "on_time_pct"]].to_string(index=False))


if __name__ == "__main__":
    main()
