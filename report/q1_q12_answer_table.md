# Zippto Night Owl — Q1 to Q12 Answer Table

All answers computed on **cleaned** data (`orders_delivered_clean`, `orders_refunds_clean`, `store_night_spine`, `dim_experiment`) via [03_questions_q1_q12.sql](../sql/03_questions_q1_q12.sql).

| ID | Question | Answer | Unit | Footnote |
|---|---|---|---|---|
| **Q1** | How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 | orders | All non-test, deduplicated DELIVERED orders (2026-08-03 to 2026-11-22 IST). |
| **Q2** | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | 1. Bengaluru: ₹32,123,771.74; 2. Mumbai: ₹29,164,027.49; 3. Gurugram: ₹17,017,372.66; 4. Hyderabad: ₹16,815,852.52 | INR (ranked) | Refunds linked to parent DELIVERED order via base_order_id. |
| **Q3** | What share of orders since launch are night orders (%)? | 16.8904% (29,343 / 173,726) | % | Night = 00:00–03:59 IST; since launch = >= 2026-09-28 00:00 IST. |
| **Q4** | What is the average order value (GMV) of night and day orders since launch? | Night: ₹475.08; Day: ₹575.30 | INR / order | Gross GMV per DELIVERED order. |
| **Q5** | What is the on-time % (delivered within promised minutes) for night and day since launch? | Night: 80.31% (strict <: 71.66%); Day: 66.58% (strict <: 55.62%) | % | Inclusive SLA `delivered_minutes <= promised_minutes` (strict `<` also shown in query). |
| **Q6** | What is the contribution margin per order for night and day since launch (incl. zero-order store-nights)? | Night: ₹-21.52 (refund-adj: ₹-24.36); Day: ₹+97.17 (refund-adj: ₹+94.88) | INR / order | Primary follows `cost_sheet.json` verbatim (`0.22*(GMV-discount)+delivery_fee - rider - packaging - fixed_night_store`). Refund-adjusted sensitivity (`-0.22*abs(refund_gmv)`) shown alongside. |
| **Q7** | Which city has the most negative contribution margin per night order? | Hyderabad (₹-52.14); others: Gurugram ₹-50.65, Mumbai ₹-9.41, Bengaluru ₹-1.77 | INR / night order | Computed from explicit `store_night_spine` (₹2,300/store/night fixed cost). |
| **Q8** | What is the night repeat rate (% of night customers with >=2 night orders since launch)? | 85.72% (7,687 / 8,968) | % | Denominator = unique customers with >=1 delivered night order post-launch. |
| **Q9** | What is the refund rate (refunded GMV as % of GMV) for night and day since launch? | Night: 2.72%; Day: 1.81% | % of GMV | Attributed using parent DELIVERED order's `orig_is_night` (avoids refund timestamp trap). |
| **Q10** | How many duplicate order rows did you remove? | 3,702 (3,685 non-test + 17 test) | rows | 3,702 total duplicate `order_id` rows removed (3,685 non-test + 17 test duplicate rows; 1,133 were exact full-row duplicates). |
| **Q11** | How many raw rows have timestamps stamped in UTC? | 102,224 | rows | 100% of `legacy_pos` rows carry ISO-8601 UTC (`Z`) timestamps. |
| **Q12** | Experiment: night orders per assigned user (`free_delivery` vs `control`) and % lift? | free_delivery: 0.7467; control: 0.6501; lift: +14.8550% | orders / assigned user | True ITT across all 42,000 assigned customers (includes zero-order users). |

## Reproducible SQL Queries

### Q1: How many delivered orders are there after cleaning (all 16 weeks)?
```sql
SELECT COUNT(*) AS delivered_orders
FROM orders_delivered_clean;
```

### Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
```sql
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
```

### Q3: What share of orders since launch are night orders (%)?
```sql
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_share_pct
FROM orders_delivered_clean
WHERE is_post_launch = TRUE;
```

### Q4: What is the average order value (GMV) of night and day orders since launch?
```sql
SELECT
    day_night,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_inr
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY day_night
ORDER BY day_night DESC;
```

### Q5: What is the on-time % (delivered within promised minutes) for night and day since launch?
```sql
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
```

### Q6: What is the contribution margin per order for night and day since launch (incl. zero-order store-nights)?
```sql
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
```

### Q7: Which city has the most negative contribution margin per night order?
```sql
SELECT
    city,
    SUM(night_orders) AS night_orders,
    ROUND(SUM(contribution_margin), 2) AS total_night_cm_inr,
    ROUND(SUM(contribution_margin) / SUM(night_orders), 2) AS night_cm_per_order_inr,
    ROUND(SUM(contribution_margin_refund_adj) / SUM(night_orders), 2) AS night_cm_per_order_refund_adj_inr
FROM store_night_spine
GROUP BY city
ORDER BY night_cm_per_order_inr ASC;
```

### Q8: What is the night repeat rate (% of night customers with >=2 night orders since launch)?
```sql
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
```

### Q9: What is the refund rate (refunded GMV as % of GMV) for night and day since launch?
```sql
SELECT
    day_night,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(ABS(SUM(refund_amount)), 2) AS refunded_gmv,
    ROUND(100.0 * ABS(SUM(refund_amount)) / SUM(gmv), 2) AS refund_rate_pct
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY day_night
ORDER BY day_night DESC;
```

### Q10: How many duplicate order rows did you remove?
```sql
SELECT
    COUNT(*) AS total_dup_rows_removed,
    SUM(CASE WHEN NOT is_test THEN 1 ELSE 0 END) AS non_test_dup_rows_removed,
    SUM(CASE WHEN is_test THEN 1 ELSE 0 END) AS test_dup_rows_removed
FROM stg_orders_removed_dups;
```

### Q11: How many raw rows have timestamps stamped in UTC?
```sql
SELECT COUNT(*) AS raw_utc_rows
FROM stg_orders_normalized
WHERE is_utc_source = TRUE;
```

### Q12: Experiment: night orders per assigned user (`free_delivery` vs `control`) and % lift?
```sql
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
```
