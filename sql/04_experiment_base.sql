-- =============================================================================
-- 04_experiment_base.sql
-- Zippto Night Owl — M4 Experiment Readout Base Panels (DuckDB)
--
-- Builds:
--   1. exp_user_panel        (42,000 rows: all assigned users, incl. zero-order)
--   2. exp_weekly_panel      (42,000 × 8 = 336,000 rows: Weeks 9–16 post-launch)
--   3. exp_compliance_audit  (night delivery_fee distribution by experiment_group)
-- =============================================================================

-- 1. 42,000-row assigned-user ITT panel (pre W1–W8 and post W9–W16, day & night)
CREATE OR REPLACE TABLE exp_user_panel AS
WITH agg AS (
    SELECT
        customer_id,
        -- Pre-launch (Weeks 1–8; day only)
        SUM(CASE WHEN NOT is_post_launch THEN 1 ELSE 0 END) AS pre_orders,
        SUM(CASE WHEN NOT is_post_launch THEN gmv ELSE 0.0 END) AS pre_gmv,
        SUM(CASE WHEN NOT is_post_launch THEN net_revenue ELSE 0.0 END) AS pre_net_revenue,
        SUM(CASE WHEN NOT is_post_launch THEN contribution_margin_pre_fixed ELSE 0.0 END) AS pre_var_margin,
        SUM(CASE WHEN NOT is_post_launch THEN refund_amount ELSE 0.0 END) AS pre_refund_amount,
        SUM(CASE WHEN NOT is_post_launch AND discount > 0 THEN 1 ELSE 0 END) AS pre_discounted_orders,

        -- Post-launch Night (Weeks 9–16, 00:00–03:59 IST)
        SUM(CASE WHEN is_post_launch AND is_night THEN 1 ELSE 0 END) AS post_night_orders,
        SUM(CASE WHEN is_post_launch AND is_night THEN gmv ELSE 0.0 END) AS post_night_gmv,
        SUM(CASE WHEN is_post_launch AND is_night THEN discount ELSE 0.0 END) AS post_night_discount,
        SUM(CASE WHEN is_post_launch AND is_night THEN delivery_fee ELSE 0.0 END) AS post_night_delivery_fee,
        SUM(CASE WHEN is_post_launch AND is_night THEN net_revenue ELSE 0.0 END) AS post_night_net_revenue,
        SUM(CASE WHEN is_post_launch AND is_night THEN contribution_margin_pre_fixed ELSE 0.0 END) AS post_night_var_margin,
        SUM(CASE WHEN is_post_launch AND is_night THEN contribution_margin ELSE 0.0 END) AS post_night_cm,
        SUM(CASE WHEN is_post_launch AND is_night THEN contribution_margin_refund_adj ELSE 0.0 END) AS post_night_cm_refund_adj,
        SUM(CASE WHEN is_post_launch AND is_night THEN refund_amount ELSE 0.0 END) AS post_night_refund_amount,
        SUM(CASE WHEN is_post_launch AND is_night AND is_on_time THEN 1 ELSE 0 END) AS post_night_on_time_orders,

        -- Post-launch Day (Weeks 9–16, 06:00–23:59 IST)
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN 1 ELSE 0 END) AS post_day_orders,
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN gmv ELSE 0.0 END) AS post_day_gmv,
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN net_revenue ELSE 0.0 END) AS post_day_net_revenue,
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN contribution_margin_pre_fixed ELSE 0.0 END) AS post_day_var_margin,

        -- Post-launch Total (Day + Night)
        SUM(CASE WHEN is_post_launch THEN 1 ELSE 0 END) AS post_total_orders,
        SUM(CASE WHEN is_post_launch THEN gmv ELSE 0.0 END) AS post_total_gmv,
        SUM(CASE WHEN is_post_launch THEN net_revenue ELSE 0.0 END) AS post_total_net_revenue,
        SUM(CASE WHEN is_post_launch THEN contribution_margin_pre_fixed ELSE 0.0 END) AS post_total_var_margin,
        SUM(CASE WHEN is_post_launch THEN contribution_margin ELSE 0.0 END) AS post_total_cm
    FROM orders_unit_economics
    GROUP BY customer_id
)
SELECT
    e.customer_id,
    e.experiment_group,
    e.assigned_at,
    c.city,
    c.signup_date,
    DATE_DIFF('day', c.signup_date, DATE '2026-09-28') AS tenure_days_at_launch,
    COALESCE(a.pre_orders, 0) AS pre_orders,
    COALESCE(a.pre_gmv, 0.0) AS pre_gmv,
    COALESCE(a.pre_net_revenue, 0.0) AS pre_net_revenue,
    COALESCE(a.pre_var_margin, 0.0) AS pre_var_margin,
    COALESCE(a.pre_refund_amount, 0.0) AS pre_refund_amount,
    COALESCE(a.pre_discounted_orders, 0) AS pre_discounted_orders,
    COALESCE(a.post_night_orders, 0) AS post_night_orders,
    (COALESCE(a.post_night_orders, 0) >= 1)::INTEGER AS post_night_converted,
    COALESCE(a.post_night_gmv, 0.0) AS post_night_gmv,
    COALESCE(a.post_night_discount, 0.0) AS post_night_discount,
    COALESCE(a.post_night_delivery_fee, 0.0) AS post_night_delivery_fee,
    COALESCE(a.post_night_net_revenue, 0.0) AS post_night_net_revenue,
    COALESCE(a.post_night_var_margin, 0.0) AS post_night_var_margin,
    COALESCE(a.post_night_cm, 0.0) AS post_night_cm,
    COALESCE(a.post_night_cm_refund_adj, 0.0) AS post_night_cm_refund_adj,
    COALESCE(a.post_night_refund_amount, 0.0) AS post_night_refund_amount,
    COALESCE(a.post_night_on_time_orders, 0) AS post_night_on_time_orders,
    COALESCE(a.post_day_orders, 0) AS post_day_orders,
    COALESCE(a.post_day_gmv, 0.0) AS post_day_gmv,
    COALESCE(a.post_day_net_revenue, 0.0) AS post_day_net_revenue,
    COALESCE(a.post_day_var_margin, 0.0) AS post_day_var_margin,
    COALESCE(a.post_total_orders, 0) AS post_total_orders,
    COALESCE(a.post_total_gmv, 0.0) AS post_total_gmv,
    COALESCE(a.post_total_net_revenue, 0.0) AS post_total_net_revenue,
    COALESCE(a.post_total_var_margin, 0.0) AS post_total_var_margin,
    COALESCE(a.post_total_cm, 0.0) AS post_total_cm
FROM dim_experiment e
JOIN dim_customers c ON e.customer_id = c.customer_id
LEFT JOIN agg a ON e.customer_id = a.customer_id;

-- 2. Weekly panel (customer_id × week_num for post-launch Weeks 9–16)
CREATE OR REPLACE TABLE exp_weekly_panel AS
WITH weeks AS (
    SELECT unnest(generate_series(9, 16)) AS week_num
),
weekly_agg AS (
    SELECT
        customer_id,
        week_num,
        SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
        SUM(CASE WHEN is_night THEN gmv ELSE 0.0 END) AS night_gmv,
        SUM(CASE WHEN is_night THEN contribution_margin_pre_fixed ELSE 0.0 END) AS night_var_margin,
        SUM(CASE WHEN is_night THEN contribution_margin ELSE 0.0 END) AS night_cm,
        SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS day_orders,
        SUM(CASE WHEN NOT is_night THEN gmv ELSE 0.0 END) AS day_gmv
    FROM orders_unit_economics
    WHERE is_post_launch = TRUE
    GROUP BY customer_id, week_num
)
SELECT
    e.customer_id,
    e.experiment_group,
    c.city,
    w.week_num,
    COALESCE(wa.night_orders, 0) AS night_orders,
    (COALESCE(wa.night_orders, 0) >= 1)::INTEGER AS night_converted,
    COALESCE(wa.night_gmv, 0.0) AS night_gmv,
    COALESCE(wa.night_var_margin, 0.0) AS night_var_margin,
    COALESCE(wa.night_cm, 0.0) AS night_cm,
    COALESCE(wa.day_orders, 0) AS day_orders,
    COALESCE(wa.day_gmv, 0.0) AS day_gmv
FROM dim_experiment e
JOIN dim_customers c ON e.customer_id = c.customer_id
CROSS JOIN weeks w
LEFT JOIN weekly_agg wa
    ON e.customer_id = wa.customer_id AND w.week_num = wa.week_num;

-- 3. Treatment compliance audit (night delivery fee by experiment_group)
CREATE OR REPLACE TABLE exp_compliance_audit AS
SELECT
    experiment_group,
    delivery_fee,
    COUNT(*) AS night_orders,
    ROUND(AVG(gmv), 2) AS avg_gmv,
    ROUND(AVG(delivered_minutes), 3) AS avg_delivered_minutes,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM orders_unit_economics
WHERE is_post_launch = TRUE
  AND is_night = TRUE
GROUP BY experiment_group, delivery_fee
ORDER BY experiment_group, delivery_fee;
