-- =============================================================================
-- 02_unit_economics.sql
-- Zippto Night Owl — M2 Unit Economics & Explicit Store×Date Spine (DuckDB)
--
-- Cost parameters (from cost_sheet.json & cost_rider_by_hour.csv):
--   gross_margin_on_goods                    = 0.22
--   packaging_cost_per_order                 = 7.00 INR
--   night_store_cost_per_store_per_night_inr = 2300.00 INR
--   net_revenue = 0.22 * (gmv - discount) + delivery_fee
--
-- Refund sensitivity (documented separately alongside primary):
--   contribution_margin_refund_adj = contribution_margin - 0.22 * ABS(refund_amount)
-- =============================================================================

-- 1. Explicit store × date spine for night-enabled stores since launch
--    (16 night-enabled stores × 56 post-launch dates = 896 store-nights)
CREATE OR REPLACE TABLE store_night_spine AS
WITH night_stores AS (
    SELECT store_id, city
    FROM dim_stores
    WHERE night_enabled = TRUE
),
post_launch_dates AS (
    SELECT CAST(d AS DATE) AS night_date
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
),
spine AS (
    SELECT
        s.store_id,
        s.city,
        d.night_date,
        CAST(FLOOR(DATE_DIFF('day', DATE '2026-08-03', d.night_date) / 7) + 1 AS INTEGER) AS week_num,
        CAST(2300.0 AS DOUBLE) AS fixed_night_store_cost
    FROM night_stores s
    CROSS JOIN post_launch_dates d
),
night_orders_agg AS (
    SELECT
        o.store_id,
        o.order_date_ist AS night_date,
        COUNT(*) AS night_orders,
        SUM(o.gmv) AS gross_gmv,
        SUM(o.discount) AS total_discount,
        SUM(o.delivery_fee) AS total_delivery_fee,
        SUM(0.22 * (o.gmv - o.discount) + o.delivery_fee) AS net_revenue,
        SUM(rc.rider_cost_per_order) AS rider_cost,
        SUM(7.0) AS packaging_cost,
        SUM(CASE WHEN o.is_on_time THEN 1 ELSE 0 END) AS on_time_orders
    FROM orders_delivered_clean o
    JOIN dim_rider_cost rc ON o.order_hour_ist = rc.hour
    WHERE o.is_post_launch = TRUE
      AND o.is_night = TRUE
    GROUP BY o.store_id, o.order_date_ist
),
night_refunds_agg AS (
    SELECT
        r.store_id,
        r.orig_date_ist AS night_date,
        SUM(r.refund_gmv) AS refund_amount
    FROM orders_refunds_clean r
    WHERE r.orig_is_post_launch = TRUE
      AND r.orig_is_night = TRUE
    GROUP BY r.store_id, r.orig_date_ist
)
SELECT
    sp.store_id,
    sp.city,
    sp.night_date,
    sp.week_num,
    COALESCE(na.night_orders, 0) AS night_orders,
    (COALESCE(na.night_orders, 0) = 0) AS is_zero_order_night,
    COALESCE(na.gross_gmv, 0.0) AS gross_gmv,
    COALESCE(nr.refund_amount, 0.0) AS refund_amount,
    COALESCE(na.gross_gmv, 0.0) + COALESCE(nr.refund_amount, 0.0) AS net_gmv,
    COALESCE(na.total_discount, 0.0) AS total_discount,
    COALESCE(na.total_delivery_fee, 0.0) AS total_delivery_fee,
    COALESCE(na.net_revenue, 0.0) AS net_revenue,
    COALESCE(na.rider_cost, 0.0) AS rider_cost,
    COALESCE(na.packaging_cost, 0.0) AS packaging_cost,
    sp.fixed_night_store_cost,
    CASE
        WHEN COALESCE(na.night_orders, 0) > 0
            THEN sp.fixed_night_store_cost / na.night_orders
        ELSE NULL
    END AS fixed_cost_per_order,
    COALESCE(na.net_revenue, 0.0)
        - COALESCE(na.rider_cost, 0.0)
        - COALESCE(na.packaging_cost, 0.0)
        - sp.fixed_night_store_cost AS contribution_margin,
    COALESCE(na.net_revenue, 0.0)
        - COALESCE(na.rider_cost, 0.0)
        - COALESCE(na.packaging_cost, 0.0)
        - sp.fixed_night_store_cost
        - 0.22 * ABS(COALESCE(nr.refund_amount, 0.0)) AS contribution_margin_refund_adj,
    COALESCE(na.on_time_orders, 0) AS on_time_orders
FROM spine sp
LEFT JOIN night_orders_agg na
    ON sp.store_id = na.store_id AND sp.night_date = na.night_date
LEFT JOIN night_refunds_agg nr
    ON sp.store_id = nr.store_id AND sp.night_date = nr.night_date;

-- 2. Order-level full margin waterfall (all cleaned delivered orders, 16 weeks)
CREATE OR REPLACE TABLE orders_unit_economics AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city,
    o.store_night_enabled,
    o.experiment_group,
    o.ts_ist,
    o.order_date_ist,
    o.order_hour_ist,
    o.week_num,
    o.is_post_launch,
    o.is_night,
    CASE WHEN o.is_night THEN 'Night' ELSE 'Day' END AS day_night,
    o.hour_band,
    o.promo_code,
    o.promised_minutes,
    o.delivered_minutes,
    o.is_on_time,
    o.is_on_time_strict,
    o.gmv,
    COALESCE(r.refund_gmv, 0.0) AS refund_amount,
    o.gmv + COALESCE(r.refund_gmv, 0.0) AS net_gmv,
    o.discount,
    0.22 * (o.gmv - o.discount) AS net_goods_margin,
    o.delivery_fee,
    0.22 * (o.gmv - o.discount) + o.delivery_fee AS net_revenue,
    rc.rider_cost_per_order AS rider_cost,
    7.0 AS packaging_cost,
    (0.22 * (o.gmv - o.discount) + o.delivery_fee)
        - rc.rider_cost_per_order - 7.0 AS contribution_margin_pre_fixed,
    CASE
        WHEN o.is_post_launch AND o.is_night THEN COALESCE(sp.fixed_cost_per_order, 0.0)
        ELSE 0.0
    END AS night_store_cost_allocated,
    (0.22 * (o.gmv - o.discount) + o.delivery_fee)
        - rc.rider_cost_per_order
        - 7.0
        - CASE
            WHEN o.is_post_launch AND o.is_night THEN COALESCE(sp.fixed_cost_per_order, 0.0)
            ELSE 0.0
          END AS contribution_margin,
    (0.22 * (o.gmv - o.discount) + o.delivery_fee)
        - rc.rider_cost_per_order
        - 7.0
        - CASE
            WHEN o.is_post_launch AND o.is_night THEN COALESCE(sp.fixed_cost_per_order, 0.0)
            ELSE 0.0
          END
        - 0.22 * ABS(COALESCE(r.refund_gmv, 0.0)) AS contribution_margin_refund_adj
FROM orders_delivered_clean o
JOIN dim_rider_cost rc
    ON o.order_hour_ist = rc.hour
LEFT JOIN orders_refunds_clean r
    ON o.order_id = r.base_order_id
LEFT JOIN store_night_spine sp
    ON o.store_id = sp.store_id
   AND o.order_date_ist = sp.night_date
   AND o.is_post_launch
   AND o.is_night;

-- 3. Summary views (post-launch unless noted)
CREATE OR REPLACE VIEW vw_ue_city_day_night AS
SELECT
    city,
    day_night,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(SUM(refund_amount), 2) AS refund_amount,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(SUM(discount), 2) AS discount,
    ROUND(SUM(net_goods_margin), 2) AS net_goods_margin,
    ROUND(SUM(delivery_fee), 2) AS delivery_fee,
    ROUND(SUM(net_revenue), 2) AS net_revenue,
    ROUND(SUM(rider_cost), 2) AS rider_cost,
    ROUND(SUM(packaging_cost), 2) AS packaging_cost,
    ROUND(SUM(night_store_cost_allocated), 2) AS night_store_cost,
    ROUND(SUM(contribution_margin), 2) AS contribution_margin,
    ROUND(SUM(contribution_margin) / COUNT(*), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin_refund_adj), 2) AS contribution_margin_refund_adj,
    ROUND(SUM(contribution_margin_refund_adj) / COUNT(*), 2) AS cm_per_order_refund_adj,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(100.0 * ABS(SUM(refund_amount)) / NULLIF(SUM(gmv), 0), 2) AS refund_rate_pct
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY city, day_night
ORDER BY city, day_night;

CREATE OR REPLACE VIEW vw_ue_city_hour_band AS
SELECT
    city,
    hour_band,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(SUM(net_revenue), 2) AS net_revenue,
    ROUND(SUM(rider_cost), 2) AS rider_cost,
    ROUND(SUM(packaging_cost), 2) AS packaging_cost,
    ROUND(SUM(night_store_cost_allocated), 2) AS night_store_cost,
    ROUND(SUM(contribution_margin), 2) AS contribution_margin,
    ROUND(SUM(contribution_margin) / COUNT(*), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin_refund_adj) / COUNT(*), 2) AS cm_per_order_refund_adj,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY city, hour_band
ORDER BY city, hour_band;

CREATE OR REPLACE VIEW vw_ue_week_day_night AS
SELECT
    week_num,
    is_post_launch,
    day_night,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(SUM(net_revenue), 2) AS net_revenue,
    ROUND(SUM(rider_cost), 2) AS rider_cost,
    ROUND(SUM(packaging_cost), 2) AS packaging_cost,
    ROUND(SUM(night_store_cost_allocated), 2) AS night_store_cost,
    ROUND(SUM(contribution_margin), 2) AS contribution_margin,
    ROUND(SUM(contribution_margin) / COUNT(*), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin_refund_adj) / COUNT(*), 2) AS cm_per_order_refund_adj,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM orders_unit_economics
GROUP BY week_num, is_post_launch, day_night
ORDER BY week_num, day_night;

CREATE OR REPLACE VIEW vw_ue_store_night AS
SELECT
    store_id,
    city,
    COUNT(*) AS total_store_nights,
    SUM(CASE WHEN is_zero_order_night THEN 1 ELSE 0 END) AS zero_order_nights,
    SUM(night_orders) AS total_night_orders,
    ROUND(AVG(night_orders), 2) AS avg_orders_per_night,
    MIN(night_orders) AS min_orders_per_night,
    MAX(night_orders) AS max_orders_per_night,
    ROUND(SUM(gross_gmv), 2) AS gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    ROUND(SUM(net_revenue), 2) AS net_revenue,
    ROUND(SUM(rider_cost), 2) AS rider_cost,
    ROUND(SUM(packaging_cost), 2) AS packaging_cost,
    ROUND(SUM(fixed_night_store_cost), 2) AS fixed_night_store_cost,
    ROUND(SUM(contribution_margin), 2) AS contribution_margin,
    ROUND(SUM(contribution_margin) / NULLIF(SUM(night_orders), 0), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin_refund_adj) / NULLIF(SUM(night_orders), 0), 2) AS cm_per_order_refund_adj,
    ROUND(100.0 * SUM(on_time_orders) / NULLIF(SUM(night_orders), 0), 2) AS on_time_pct
FROM store_night_spine
GROUP BY store_id, city
ORDER BY cm_per_order ASC;
