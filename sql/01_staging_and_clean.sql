-- =============================================================================
-- 01_staging_and_clean.sql
-- Zippto Night Owl — M1 Data Quality & Cleaning Pipeline (DuckDB)
--
-- Exact cleaning order of operations:
--   1. Ingest raw CSVs read-only (never mutate raw files).
--   2. Standardize city spellings (TRIM + LOWER + canonical mapping).
--   3. Normalize timestamps to IST (legacy_pos = UTC +05:30; app = naive IST)
--      and derive date, hour, week_num (1-16), is_post_launch, is_night, hour_band.
--   4. Deduplicate on order_id (deterministic tie-break: prefer 'app', is_test ASC)
--      after city & IST normalization so near-duplicates resolve cleanly.
--   5. Separate test rows (is_test = TRUE) into quarantine table/audit counts.
--   6. Split non-test deduplicated orders by status:
--        - orders_delivered_clean (DELIVERED, with SLA flag is_on_time)
--        - orders_refunds_clean   (REFUNDED, linked via base_order_id -> parent)
--        - orders_cancelled_clean (CANCELLED)
-- =============================================================================

-- 1. Raw staging tables
--    NOTE: Force created_at to VARCHAR so DuckDB does NOT auto-cast ISO 'Z' timestamps
--    into the host OS local timezone (keeps Windows IST and Linux UTC cloud identical).
CREATE OR REPLACE TABLE raw_orders AS
SELECT *
FROM read_csv_auto(
    'orders.csv',
    header=TRUE,
    sample_size=-1,
    types={'created_at': 'VARCHAR'}
);

CREATE OR REPLACE TABLE dim_customers AS
SELECT
    customer_id,
    city,
    CAST(signup_date AS DATE) AS signup_date
FROM read_csv_auto('customers.csv', header=TRUE);

CREATE OR REPLACE TABLE dim_stores AS
SELECT
    store_id,
    city,
    CAST(night_enabled AS BOOLEAN) AS night_enabled
FROM read_csv_auto('stores.csv', header=TRUE);

CREATE OR REPLACE TABLE dim_riders AS
SELECT
    rider_id,
    city
FROM read_csv_auto('riders.csv', header=TRUE);

CREATE OR REPLACE TABLE dim_experiment AS
SELECT
    customer_id,
    experiment_group,
    CAST(assigned_at AS DATE) AS assigned_at
FROM read_csv_auto('experiment_assignment.csv', header=TRUE);

CREATE OR REPLACE TABLE dim_rider_cost AS
SELECT
    CAST(hour AS INTEGER) AS hour,
    CAST(rider_cost_per_order AS DOUBLE) AS rider_cost_per_order
FROM read_csv_auto('cost_rider_by_hour.csv', header=TRUE);

-- 2 & 3. Standardize city spellings and normalize timestamps to IST
CREATE OR REPLACE TABLE stg_orders_normalized AS
WITH parsed AS (
    SELECT
        order_id,
        customer_id,
        store_id,
        rider_id,
        city AS city_raw,
        CASE LOWER(TRIM(city))
            WHEN 'bengaluru' THEN 'Bengaluru'
            WHEN 'bangalore' THEN 'Bengaluru'
            WHEN 'blr'       THEN 'Bengaluru'
            WHEN 'mumbai'    THEN 'Mumbai'
            WHEN 'bombay'    THEN 'Mumbai'
            WHEN 'gurugram'  THEN 'Gurugram'
            WHEN 'gurgaon'   THEN 'Gurugram'
            WHEN 'hyderabad' THEN 'Hyderabad'
            WHEN 'hyd'       THEN 'Hyderabad'
            ELSE NULL
        END AS city_clean,
        CAST(created_at AS VARCHAR) AS created_at_raw,
        source_system,
        (source_system = 'legacy_pos') AS is_utc_source,
        CASE
            WHEN source_system = 'legacy_pos' THEN
                strptime(REPLACE(CAST(created_at AS VARCHAR), 'Z', ''), '%Y-%m-%dT%H:%M:%S')
                + INTERVAL '5 hours 30 minutes'
            ELSE
                strptime(CAST(created_at AS VARCHAR), '%Y-%m-%d %H:%M:%S')
        END AS ts_ist,
        status,
        CAST(gmv AS DOUBLE) AS gmv,
        CAST(discount AS DOUBLE) AS discount,
        CAST(delivery_fee AS DOUBLE) AS delivery_fee,
        NULLIF(TRIM(CAST(promo_code AS VARCHAR)), '') AS promo_code,
        CAST(promised_minutes AS INTEGER) AS promised_minutes,
        CAST(delivered_minutes AS DOUBLE) AS delivered_minutes,
        CAST(is_test AS BOOLEAN) AS is_test
    FROM raw_orders
)
SELECT
    *,
    CAST(ts_ist AS DATE) AS order_date_ist,
    EXTRACT(HOUR FROM ts_ist)::INTEGER AS order_hour_ist,
    CAST(FLOOR(DATE_DIFF('day', DATE '2026-08-03', CAST(ts_ist AS DATE)) / 7) + 1 AS INTEGER) AS week_num,
    (ts_ist >= TIMESTAMP '2026-09-28 00:00:00') AS is_post_launch,
    (EXTRACT(HOUR FROM ts_ist)::INTEGER IN (0, 1, 2, 3)) AS is_night,
    CASE
        WHEN EXTRACT(HOUR FROM ts_ist)::INTEGER IN (0, 1, 2, 3) THEN 'Night (00-03)'
        WHEN EXTRACT(HOUR FROM ts_ist)::INTEGER BETWEEN 6 AND 11 THEN 'Morning (06-11)'
        WHEN EXTRACT(HOUR FROM ts_ist)::INTEGER BETWEEN 12 AND 16 THEN 'Afternoon (12-16)'
        WHEN EXTRACT(HOUR FROM ts_ist)::INTEGER BETWEEN 17 AND 21 THEN 'Evening (17-21)'
        WHEN EXTRACT(HOUR FROM ts_ist)::INTEGER IN (22, 23) THEN 'Late (22-23)'
        ELSE 'Other (04-05)'
    END AS hour_band
FROM parsed;

-- 4. Deduplicate on order_id (deterministic tie-break)
CREATE OR REPLACE TABLE stg_orders_deduped AS
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY
                CASE WHEN source_system = 'app' THEN 0 ELSE 1 END,
                CASE WHEN is_test THEN 1 ELSE 0 END,
                created_at_raw ASC
        ) AS rn
    FROM stg_orders_normalized
)
SELECT * EXCLUDE (rn)
FROM ranked
WHERE rn = 1;

CREATE OR REPLACE TABLE stg_orders_removed_dups AS
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY
                CASE WHEN source_system = 'app' THEN 0 ELSE 1 END,
                CASE WHEN is_test THEN 1 ELSE 0 END,
                created_at_raw ASC
        ) AS rn
    FROM stg_orders_normalized
)
SELECT * EXCLUDE (rn)
FROM ranked
WHERE rn > 1;

-- 5. Quarantine test rows
CREATE OR REPLACE TABLE orders_test_quarantine AS
SELECT *
FROM stg_orders_deduped
WHERE is_test = TRUE;

-- 6a. Cleaned DELIVERED orders (non-test)
CREATE OR REPLACE TABLE orders_delivered_clean AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city_clean AS city,
    s.night_enabled AS store_night_enabled,
    e.experiment_group,
    o.source_system,
    o.is_utc_source,
    o.ts_ist,
    o.order_date_ist,
    o.order_hour_ist,
    o.week_num,
    o.is_post_launch,
    o.is_night,
    o.hour_band,
    o.status,
    o.gmv,
    o.discount,
    o.delivery_fee,
    o.promo_code,
    o.promised_minutes,
    o.delivered_minutes,
    (o.delivered_minutes <= o.promised_minutes) AS is_on_time,
    (o.delivered_minutes < o.promised_minutes) AS is_on_time_strict
FROM stg_orders_deduped o
LEFT JOIN dim_stores s ON o.store_id = s.store_id
LEFT JOIN dim_experiment e ON o.customer_id = e.customer_id
WHERE o.is_test = FALSE
  AND o.status = 'DELIVERED';

-- 6b. Cleaned REFUNDED rows (non-test), linked to parent DELIVERED order via base_order_id
--     CRITICAL: Refund row timestamps are later than the original order!
--     Always use orig_* fields for day/night, city, and week attribution (e.g. Q9).
CREATE OR REPLACE TABLE orders_refunds_clean AS
SELECT
    r.order_id AS refund_order_id,
    REGEXP_REPLACE(r.order_id, '-R$', '') AS base_order_id,
    r.customer_id,
    r.store_id,
    r.rider_id,
    r.city_clean AS city,
    r.source_system,
    r.is_utc_source,
    r.ts_ist AS refund_ts_ist,
    r.order_date_ist AS refund_date_ist,
    r.is_night AS ref_is_night,
    r.gmv AS refund_gmv,
    r.discount AS refund_discount,
    r.delivery_fee AS refund_delivery_fee,
    d.ts_ist AS orig_ts_ist,
    d.order_date_ist AS orig_date_ist,
    d.order_hour_ist AS orig_hour_ist,
    d.week_num AS orig_week_num,
    d.is_post_launch AS orig_is_post_launch,
    d.is_night AS orig_is_night,
    d.hour_band AS orig_hour_band,
    d.experiment_group AS orig_experiment_group,
    d.gmv AS orig_gmv,
    ROUND((-r.gmv) / NULLIF(d.gmv, 0), 6) AS refund_pct_of_gmv
FROM stg_orders_deduped r
LEFT JOIN orders_delivered_clean d
    ON REGEXP_REPLACE(r.order_id, '-R$', '') = d.order_id
WHERE r.is_test = FALSE
  AND r.status = 'REFUNDED';

-- 6c. Cleaned CANCELLED orders (non-test)
CREATE OR REPLACE TABLE orders_cancelled_clean AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city_clean AS city,
    o.source_system,
    o.is_utc_source,
    o.ts_ist,
    o.order_date_ist,
    o.order_hour_ist,
    o.week_num,
    o.is_post_launch,
    o.is_night,
    o.hour_band,
    o.status,
    o.gmv,
    o.discount,
    o.delivery_fee,
    o.promo_code,
    o.promised_minutes
FROM stg_orders_deduped o
WHERE o.is_test = FALSE
  AND o.status = 'CANCELLED';
