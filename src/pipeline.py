"""Phase 1 (M1) data quality & cleaning pipeline.

Executes sql/01_staging_and_clean.sql in DuckDB (reading raw CSVs strictly
read-only from the repo root), materializes data/processed/zippto.duckdb,
exports compact cleaned Parquet files, and writes data/processed/cleaning_audit.csv.
"""

from __future__ import annotations

import duckdb
import pandas as pd

from src import config


def _build_audit_df(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Compute before/after cleaning audit table from DuckDB tables."""
    queries: list[tuple[str, str, str, str]] = [
        (
            "1_raw",
            "Raw order rows ingested",
            "SELECT COUNT(*) FROM raw_orders",
            "rows",
        ),
        (
            "1_raw",
            "Raw orders total GMV (all statuses incl. refunds & test)",
            "SELECT ROUND(SUM(CAST(gmv AS DOUBLE)), 2) FROM raw_orders",
            "INR",
        ),
        (
            "2_city_normalization",
            "Distinct raw city spellings",
            "SELECT COUNT(DISTINCT city) FROM raw_orders",
            "distinct_values",
        ),
        (
            "2_city_normalization",
            "Distinct cleaned canonical cities",
            "SELECT COUNT(DISTINCT city_clean) FROM stg_orders_normalized",
            "distinct_values",
        ),
        (
            "2_city_normalization",
            "Unmapped city rows after cleaning",
            "SELECT COUNT(*) FROM stg_orders_normalized WHERE city_clean IS NULL",
            "rows",
        ),
        (
            "2_city_normalization",
            "City mismatches vs dim_stores",
            """
            SELECT COUNT(*)
            FROM stg_orders_normalized o
            JOIN dim_stores s ON o.store_id = s.store_id
            WHERE o.city_clean <> s.city
            """,
            "rows",
        ),
        (
            "3_timestamps",
            "Raw rows stamped in UTC (legacy_pos, ISO Z)",
            "SELECT COUNT(*) FROM stg_orders_normalized WHERE is_utc_source",
            "rows",
        ),
        (
            "3_timestamps",
            "UTC rows crossing calendar date on +05:30 IST conversion",
            """
            SELECT COUNT(*)
            FROM stg_orders_normalized
            WHERE is_utc_source
              AND CAST(strptime(REPLACE(created_at_raw, 'Z', ''), '%Y-%m-%dT%H:%M:%S') AS DATE)
                  <> order_date_ist
            """,
            "rows",
        ),
        (
            "3_timestamps",
            "UTC rows falling in Night window (00:00-03:59 IST)",
            "SELECT COUNT(*) FROM stg_orders_normalized WHERE is_utc_source AND is_night",
            "rows",
        ),
        (
            "4_deduplication",
            "Exact full-row duplicates in raw_orders",
            """
            SELECT COUNT(*) - COUNT(DISTINCT (
                order_id, customer_id, store_id, rider_id, city, created_at,
                source_system, status, gmv, discount, delivery_fee,
                promo_code, promised_minutes, delivered_minutes, is_test
            )) FROM raw_orders
            """,
            "rows",
        ),
        (
            "4_deduplication",
            "Total duplicate order_id rows removed (Q10 primary)",
            "SELECT COUNT(*) FROM stg_orders_removed_dups",
            "rows",
        ),
        (
            "4_deduplication",
            "Duplicate order_id rows removed (non-test only)",
            "SELECT COUNT(*) FROM stg_orders_removed_dups WHERE NOT is_test",
            "rows",
        ),
        (
            "4_deduplication",
            "Duplicate order_id rows removed (is_test = TRUE)",
            "SELECT COUNT(*) FROM stg_orders_removed_dups WHERE is_test",
            "rows",
        ),
        (
            "4_deduplication",
            "Unique order rows remaining after deduplication",
            "SELECT COUNT(*) FROM stg_orders_deduped",
            "rows",
        ),
        (
            "5_test_quarantine",
            "Unique test rows quarantined (is_test = TRUE)",
            "SELECT COUNT(*) FROM orders_test_quarantine",
            "rows",
        ),
        (
            "6_status_split",
            "Cleaned DELIVERED orders (all 16 weeks, Q1)",
            "SELECT COUNT(*) FROM orders_delivered_clean",
            "orders",
        ),
        (
            "6_status_split",
            "Cleaned DELIVERED gross GMV (all 16 weeks)",
            "SELECT ROUND(SUM(gmv), 2) FROM orders_delivered_clean",
            "INR",
        ),
        (
            "6_status_split",
            "Cleaned REFUNDED rows (linked via -R base_order_id)",
            "SELECT COUNT(*) FROM orders_refunds_clean",
            "rows",
        ),
        (
            "6_status_split",
            "Cleaned REFUNDED total amount (negative)",
            "SELECT ROUND(SUM(refund_gmv), 2) FROM orders_refunds_clean",
            "INR",
        ),
        (
            "6_status_split",
            "Orphan refunds (missing parent DELIVERED order)",
            "SELECT COUNT(*) FROM orders_refunds_clean WHERE orig_ts_ist IS NULL",
            "rows",
        ),
        (
            "6_status_split",
            "Night-order refunds carrying DAY refund timestamp (trap check)",
            """
            SELECT COUNT(*)
            FROM orders_refunds_clean
            WHERE orig_is_night = TRUE AND ref_is_night = FALSE
            """,
            "rows",
        ),
        (
            "6_status_split",
            "Day-order refunds carrying NIGHT refund timestamp (trap check)",
            """
            SELECT COUNT(*)
            FROM orders_refunds_clean
            WHERE orig_is_night = FALSE AND ref_is_night = TRUE
            """,
            "rows",
        ),
        (
            "6_status_split",
            "Cleaned CANCELLED orders (excluded from delivered KPIs)",
            "SELECT COUNT(*) FROM orders_cancelled_clean",
            "orders",
        ),
    ]

    records = []
    for stage, metric, sql, unit in queries:
        val = con.execute(sql).fetchone()[0]
        records.append({"stage": stage, "metric": metric, "value": val, "unit": unit})
    return pd.DataFrame(records)


def run_cleaning_pipeline() -> pd.DataFrame:
    """Run M1 SQL pipeline, export Parquet files & audit CSV, return audit df."""
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    # Rebuild zippto.duckdb cleanly from raw read-only CSVs
    if config.DUCKDB_PATH.exists():
        config.DUCKDB_PATH.unlink()

    sql_path = config.SQL_DIR / "01_staging_and_clean.sql"
    sql_script = sql_path.read_text(encoding="utf-8")

    con = duckdb.connect(str(config.DUCKDB_PATH))
    try:
        # Execute relative to REPO_ROOT so read_csv_auto('orders.csv') stays portable
        con.execute(sql_script)

        # Export compact Parquet files (committed for fast Streamlit Cloud deploy)
        exports = [
            ("orders_delivered_clean", config.ORDERS_DELIVERED_PARQUET),
            ("orders_refunds_clean", config.ORDERS_REFUNDS_PARQUET),
            ("orders_cancelled_clean", config.ORDERS_CANCELLED_PARQUET),
        ]
        for table_name, out_path in exports:
            posix_path = out_path.as_posix()
            con.execute(
                f"COPY {table_name} TO '{posix_path}' (FORMAT PARQUET, COMPRESSION ZSTD)"
            )

        audit_df = _build_audit_df(con)
        audit_df.to_csv(config.CLEANING_AUDIT_CSV, index=False)
        return audit_df
    finally:
        con.close()


def main() -> None:
    audit_df = run_cleaning_pipeline()
    print("=== M1 CLEANING AUDIT TABLE ===")
    print(audit_df.to_string(index=False))
    print("\nExported Parquet sizes:")
    for path in (
        config.ORDERS_DELIVERED_PARQUET,
        config.ORDERS_REFUNDS_PARQUET,
        config.ORDERS_CANCELLED_PARQUET,
    ):
        size_mb = path.stat().st_size / (1024 * 1024)
        print(f"  {path.relative_to(config.REPO_ROOT)}: {size_mb:.2f} MB")


if __name__ == "__main__":
    main()
