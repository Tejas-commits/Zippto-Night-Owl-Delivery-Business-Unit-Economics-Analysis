-- =============================================================================
-- 03_questions_q1_q12.sql
-- Zippto Night Owl — M3: All 12 Business Questions (DuckDB SQL)
--
-- Definitions (from questions.md):
--   Night        = orders placed 00:00-03:59 IST; everything else = Day
--   Since launch = ts_ist >= 2026-09-28 00:00:00 IST (weeks 9-16)
--   Cleaned data = non-test, deduplicated, city normalized, IST timestamps,
--                  DELIVERED only, refunds linked via base_order_id
-- =============================================================================

-- Q1: Delivered orders after cleaning (all 16 weeks)
-- [Q1]
SELECT COUNT(*) AS delivered_orders
FROM orders_delivered_clean;

-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked
-- [Q2]
SELECT
    city,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunds,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY city
ORDER BY net_gmv DESC;

-- Q3: Share of orders since launch that are night orders (%)
-- [Q3]
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_share_pct
FROM orders_delivered_clean
WHERE is_post_launch = TRUE;

-- Q4: Average order value (GMV) of night and day orders since launch
-- [Q4]
SELECT
    day_night,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_inr
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY day_night
ORDER BY day_night DESC;

-- Q5: On-time % (delivered_minutes <= promised_minutes) night vs day since launch
-- [Q5]
SELECT
    day_night,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(100.0 * AVG(CASE WHEN is_on_time_strict THEN 1.0 ELSE 0.0 END), 2) AS on_time_strict_pct
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY day_night
ORDER BY day_night DESC;

-- Q6: Contribution margin per order (night vs day since launch, incl. zero-order store-nights)
-- [Q6]
WITH day_metrics AS (
    SELECT
        'Day' AS segment,
        COUNT(*) AS orders,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        0.0 AS night_store_cost,
        SUM(contribution_margin) AS total_cm,
        SUM(contribution_margin_refund_adj) AS total_cm_refund_adj
    FROM orders_unit_economics
    WHERE is_post_launch = TRUE
      AND is_night = FALSE
),
night_metrics AS (
    SELECT
        'Night' AS segment,
        SUM(night_orders) AS orders,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(fixed_night_store_cost) AS night_store_cost,
        SUM(contribution_margin) AS total_cm,
        SUM(contribution_margin_refund_adj) AS total_cm_refund_adj
    FROM store_night_spine
)
SELECT
    segment,
    orders,
    ROUND(total_cm, 2) AS total_cm_inr,
    ROUND(total_cm / orders, 2) AS cm_per_order_inr,
    ROUND(total_cm_refund_adj / orders, 2) AS cm_per_order_refund_adj_inr
FROM (
    SELECT * FROM night_metrics
    UNION ALL
    SELECT * FROM day_metrics
);

-- Q7: Which city has the most negative contribution margin per night order?
-- [Q7]
SELECT
    city,
    SUM(night_orders) AS night_orders,
    ROUND(SUM(contribution_margin), 2) AS total_night_cm_inr,
    ROUND(SUM(contribution_margin) / SUM(night_orders), 2) AS night_cm_per_order_inr,
    ROUND(SUM(contribution_margin_refund_adj) / SUM(night_orders), 2) AS night_cm_per_order_refund_adj_inr
FROM store_night_spine
GROUP BY city
ORDER BY night_cm_per_order_inr ASC;

-- Q8: Night repeat rate (% of night customers with >=2 night orders since launch)
-- [Q8]
WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM orders_delivered_clean
    WHERE is_post_launch = TRUE
      AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    COUNT(*) AS total_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct
FROM cust_night;

-- Q9: Refund rate (refunded GMV as % of GMV) night vs day since launch
--     CRITICAL: attributed using parent DELIVERED order's timestamp (orig_is_night)
-- [Q9]
SELECT
    day_night,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(ABS(SUM(refund_amount)), 2) AS refunded_gmv,
    ROUND(100.0 * ABS(SUM(refund_amount)) / SUM(gmv), 2) AS refund_rate_pct
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY day_night
ORDER BY day_night DESC;

-- Q10: How many duplicate order rows were removed?
-- [Q10]
SELECT
    COUNT(*) AS total_dup_rows_removed,
    SUM(CASE WHEN NOT is_test THEN 1 ELSE 0 END) AS non_test_dup_rows_removed,
    SUM(CASE WHEN is_test THEN 1 ELSE 0 END) AS test_dup_rows_removed
FROM stg_orders_removed_dups;

-- Q11: How many raw rows have timestamps stamped in UTC?
-- [Q11]
SELECT COUNT(*) AS raw_utc_rows
FROM stg_orders_normalized
WHERE is_utc_source = TRUE;

-- Q12: Experiment ITT: night orders per assigned user (free_delivery vs control) & % lift
-- [Q12]
WITH user_panel AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COUNT(o.order_id) AS night_orders
    FROM dim_experiment e
    LEFT JOIN orders_delivered_clean o
        ON e.customer_id = o.customer_id
       AND o.is_post_launch = TRUE
       AND o.is_night = TRUE
    GROUP BY e.customer_id, e.experiment_group
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders) AS orders_per_user
    FROM user_panel
    GROUP BY experiment_group
)
SELECT
    g.experiment_group,
    g.assigned_users,
    g.total_night_orders,
    ROUND(g.orders_per_user, 4) AS orders_per_assigned_user,
    ROUND(
        100.0 * (
            (SELECT orders_per_user FROM grp WHERE experiment_group = 'free_delivery')
            / (SELECT orders_per_user FROM grp WHERE experiment_group = 'control')
            - 1.0
        ),
        4
    ) AS lift_pct_free_vs_control
FROM grp g
ORDER BY g.experiment_group DESC;
