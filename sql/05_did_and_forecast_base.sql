-- =============================================================================
-- 05_did_and_forecast_base.sql
-- Zippto Night Owl — Phase 4 Bonus Base Panels (DuckDB)
--
-- Builds:
--   1. did_daytime_panel         (84,000 rows: 42,000 customers × pre/post)
--   2. did_weekly_event_panel    (672,000 rows: 42,000 customers × W1–W16)
--   3. forecast_daily_night      (56 rows: daily total night orders, W9–W16)
--   4. forecast_daily_night_city (224 rows: 56 days × 4 cities)
-- =============================================================================

-- 1. Balanced 84,000-row customer × period DiD panel (daytime 06:00–23:59 IST)
CREATE OR REPLACE TABLE did_daytime_panel AS
WITH periods AS (
    SELECT 'pre' AS period, 0 AS is_post
    UNION ALL
    SELECT 'post' AS period, 1 AS is_post
),
day_agg AS (
    SELECT
        customer_id,
        CASE WHEN is_post_launch THEN 'post' ELSE 'pre' END AS period,
        COUNT(*) AS day_orders,
        SUM(gmv) AS day_gmv,
        SUM(contribution_margin_pre_fixed) AS day_var_margin
    FROM orders_unit_economics
    WHERE is_night = FALSE
    GROUP BY customer_id, CASE WHEN is_post_launch THEN 'post' ELSE 'pre' END
),
night_adopters AS (
    SELECT DISTINCT
        customer_id,
        1 AS is_night_adopter
    FROM orders_delivered_clean
    WHERE is_post_launch = TRUE
      AND is_night = TRUE
)
SELECT
    e.customer_id,
    e.experiment_group,
    (e.experiment_group = 'free_delivery')::INTEGER AS is_treat,
    c.city,
    p.period,
    p.is_post,
    COALESCE(na.is_night_adopter, 0) AS is_night_adopter,
    COALESCE(da.day_orders, 0) AS day_orders,
    COALESCE(da.day_gmv, 0.0) AS day_gmv,
    COALESCE(da.day_var_margin, 0.0) AS day_var_margin
FROM dim_experiment e
JOIN dim_customers c ON e.customer_id = c.customer_id
CROSS JOIN periods p
LEFT JOIN day_agg da
    ON e.customer_id = da.customer_id AND p.period = da.period
LEFT JOIN night_adopters na
    ON e.customer_id = na.customer_id;

-- 2. Weekly event-study aggregation by customer × week (W1–W16, daytime only)
--    Stored compactly as summary stats per week × group to keep DB lightweight;
--    also build full weekly panel table for econometric checks.
CREATE OR REPLACE TABLE did_weekly_event_panel AS
WITH weeks AS (
    SELECT unnest(generate_series(1, 16)) AS week_num
),
wk_day_agg AS (
    SELECT
        customer_id,
        week_num,
        COUNT(*) AS day_orders,
        SUM(gmv) AS day_gmv,
        SUM(contribution_margin_pre_fixed) AS day_var_margin
    FROM orders_unit_economics
    WHERE is_night = FALSE
    GROUP BY customer_id, week_num
)
SELECT
    e.customer_id,
    (e.experiment_group = 'free_delivery')::INTEGER AS is_treat,
    w.week_num,
    COALESCE(wa.day_orders, 0) AS day_orders,
    COALESCE(wa.day_gmv, 0.0) AS day_gmv,
    COALESCE(wa.day_var_margin, 0.0) AS day_var_margin
FROM dim_experiment e
CROSS JOIN weeks w
LEFT JOIN wk_day_agg wa
    ON e.customer_id = wa.customer_id AND w.week_num = wa.week_num;

-- 3. Daily night orders series (overall, 56 post-launch days)
CREATE OR REPLACE TABLE forecast_daily_night AS
WITH dates AS (
    SELECT CAST(d AS DATE) AS night_date
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
),
agg AS (
    SELECT
        order_date_ist AS night_date,
        COUNT(*) AS night_orders,
        SUM(gmv) AS night_gmv
    FROM orders_unit_economics
    WHERE is_post_launch = TRUE
      AND is_night = TRUE
    GROUP BY order_date_ist
)
SELECT
    d.night_date,
    EXTRACT(ISODOW FROM d.night_date)::INTEGER AS day_of_week,
    (EXTRACT(ISODOW FROM d.night_date)::INTEGER IN (5, 6, 7))::INTEGER AS is_weekend,
    CAST(FLOOR(DATE_DIFF('day', DATE '2026-08-03', d.night_date) / 7) + 1 AS INTEGER) AS week_num,
    COALESCE(a.night_orders, 0) AS night_orders,
    COALESCE(a.night_gmv, 0.0) AS night_gmv
FROM dates d
LEFT JOIN agg a ON d.night_date = a.night_date
ORDER BY d.night_date;

-- 4. Daily night orders series by city (56 × 4 = 224 rows)
CREATE OR REPLACE TABLE forecast_daily_night_city AS
WITH dates AS (
    SELECT CAST(d AS DATE) AS night_date
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
),
cities AS (
    SELECT DISTINCT city FROM dim_stores
),
agg AS (
    SELECT
        city,
        order_date_ist AS night_date,
        COUNT(*) AS night_orders,
        SUM(gmv) AS night_gmv
    FROM orders_unit_economics
    WHERE is_post_launch = TRUE
      AND is_night = TRUE
    GROUP BY city, order_date_ist
)
SELECT
    c.city,
    d.night_date,
    EXTRACT(ISODOW FROM d.night_date)::INTEGER AS day_of_week,
    (EXTRACT(ISODOW FROM d.night_date)::INTEGER IN (5, 6, 7))::INTEGER AS is_weekend,
    CAST(FLOOR(DATE_DIFF('day', DATE '2026-08-03', d.night_date) / 7) + 1 AS INTEGER) AS week_num,
    COALESCE(a.night_orders, 0) AS night_orders,
    COALESCE(a.night_gmv, 0.0) AS night_gmv
FROM cities c
CROSS JOIN dates d
LEFT JOIN agg a ON c.city = a.city AND d.night_date = a.night_date
ORDER BY c.city, d.night_date;
