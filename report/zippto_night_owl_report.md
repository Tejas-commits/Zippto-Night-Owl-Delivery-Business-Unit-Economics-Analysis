# Zippto Night Owl — Full Analytical Report

India AI Open (Round 2 — Data Analyst Build) · Reproducible DuckDB + Python analysis on cleaned IST data (W1–W16: `2026-08-03` to `2026-11-22`).

See standalone 1-page executive memo: [cfo_memo.md](cfo_memo.md) / [cfo_memo.pdf](cfo_memo.pdf).

## 1. M1 Data Quality & Cleaning Audit

| stage | metric | value | unit |
| --- | --- | --- | --- |
| 1_raw | Raw order rows ingested | 340249.0 | rows |
| 1_raw | Raw orders total GMV (all statuses incl. refunds & test) | 183089049.26 | INR |
| 2_city_normalization | Distinct raw city spellings | 13.0 | distinct_values |
| 2_city_normalization | Distinct cleaned canonical cities | 4.0 | distinct_values |
| 2_city_normalization | Unmapped city rows after cleaning | 0.0 | rows |
| 2_city_normalization | City mismatches vs dim_stores | 0.0 | rows |
| 3_timestamps | Raw rows stamped in UTC (legacy_pos, ISO Z) | 102224.0 | rows |
| 3_timestamps | UTC rows crossing calendar date on +05:30 IST conversion | 10423.0 | rows |
| 3_timestamps | UTC rows falling in Night window (00:00-03:59 IST) | 10206.0 | rows |
| 4_deduplication | Exact full-row duplicates in raw_orders | 1133.0 | rows |
| 4_deduplication | Total duplicate order_id rows removed (Q10 primary) | 3702.0 | rows |
| 4_deduplication | Duplicate order_id rows removed (non-test only) | 3685.0 | rows |
| 4_deduplication | Duplicate order_id rows removed (is_test = TRUE) | 17.0 | rows |
| 4_deduplication | Unique order rows remaining after deduplication | 336547.0 | rows |
| 5_test_quarantine | Unique test rows quarantined (is_test = TRUE) | 900.0 | rows |
| 6_status_split | Cleaned DELIVERED orders (all 16 weeks, Q1) | 316981.0 | orders |
| 6_status_split | Cleaned DELIVERED gross GMV (all 16 weeks) | 179631206.2 | INR |
| 6_status_split | Cleaned REFUNDED rows (linked via -R base_order_id) | 10005.0 | rows |
| 6_status_split | Cleaned REFUNDED total amount (negative) | -3374553.45 | INR |
| 6_status_split | Orphan refunds (missing parent DELIVERED order) | 0.0 | rows |
| 6_status_split | Night-order refunds carrying DAY refund timestamp (trap check) | 1357.0 | rows |
| 6_status_split | Day-order refunds carrying NIGHT refund timestamp (trap check) | 2946.0 | rows |
| 6_status_split | Cleaned CANCELLED orders (excluded from delivered KPIs) | 8661.0 | orders |

## 2. M2 Unit Economics (Post-Launch W9–W16)

| city | day_night | orders | gmv | refund_amount | net_gmv | aov | discount | net_goods_margin | delivery_fee | net_revenue | rider_cost | packaging_cost | night_store_cost | contribution_margin | cm_per_order | contribution_margin_refund_adj | cm_per_order_refund_adj | on_time_pct | refund_rate_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Bengaluru | Day | 48679 | 27962302.45 | -511351.8 | 27450950.65 | 574.42 | 569550.8 | 6026405.36 | 730185.0 | 6756590.36 | 1694742.0 | 340753.0 | 0.0 | 4721095.36 | 96.98 | 4608597.97 | 94.67 | 66.46 | 1.83 |
| Bengaluru | Night | 10070 | 4806626.25 | -133805.16 | 4672821.09 | 477.32 | 108174.99 | 1033659.28 | 118275.0 | 1151934.28 | 584060.0 | 70490.0 | 515200.0 | -17815.72 | -1.77 | -47252.86 | -4.69 | 80.26 | 2.78 |
| Gurugram | Day | 25770 | 14882048.36 | -266830.85 | 14615217.51 | 577.5 | 306093.25 | 3206710.12 | 386550.0 | 3593260.12 | 897068.0 | 180390.0 | 0.0 | 2515802.12 | 97.63 | 2457099.34 | 95.35 | 66.2 | 1.79 |
| Gurugram | Night | 5239 | 2469618.56 | -67463.41 | 2402155.15 | 471.39 | 57209.25 | 530730.05 | 59625.0 | 590355.05 | 303862.0 | 36673.0 | 515200.0 | -265379.95 | -50.65 | -280221.9 | -53.49 | 79.92 | 2.73 |
| Hyderabad | Day | 25581 | 14712791.02 | -258966.2 | 14453824.82 | 575.15 | 301868.26 | 3170403.01 | 383715.0 | 3554118.01 | 890202.0 | 179067.0 | 0.0 | 2484849.01 | 97.14 | 2427876.44 | 94.91 | 66.81 | 1.76 |
| Hyderabad | Night | 5061 | 2420228.8 | -58201.1 | 2362027.7 | 478.21 | 56052.32 | 520118.83 | 60150.0 | 580268.83 | 293538.0 | 35427.0 | 515200.0 | -263896.17 | -52.14 | -276700.42 | -54.67 | 80.08 | 2.4 |
| Mumbai | Day | 44353 | 25506509.35 | -466633.9 | 25039875.45 | 575.08 | 515594.51 | 5498001.26 | 665295.0 | 6163296.26 | 1544258.0 | 310471.0 | 0.0 | 4308567.26 | 97.14 | 4205907.81 | 94.83 | 66.81 | 1.83 |
| Mumbai | Night | 8973 | 4243680.65 | -119528.61 | 4124152.04 | 472.94 | 96642.38 | 912348.42 | 101675.0 | 1014023.42 | 520434.0 | 62811.0 | 515200.0 | -84421.58 | -9.41 | -110717.87 | -12.34 | 80.73 | 2.82 |

![Margin Waterfall](figures/01_margin_waterfall.png)
![City x Hour Heatmap](figures/02_city_hour_heatmap.png)
![Break-Even Leverage](figures/04_breakeven_leverage.png)

## 3. M3 Q1–Q12 Answer Table & SQL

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


## 4. M4 Experiment Readout (`free_delivery` vs `control`)
- **SRM check:** `chi2 = 0.9147, p = 0.3389` (clean).
- **City balance:** `p = 0.4925` (clean); **100% delivery-fee compliance**.
- **Novelty decay trend:** `slope = -4.258%/wk, p = 0.0022`.

| metric | control_mean | treatment_mean | abs_diff | lift_pct | ci_low | ci_high | p_value |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Night conversion (>=1 night order) | 0.2117500717634676 | 0.21528106929566784 | 0.0035309975322002363 | 1.6675307369645065 | -0.004307049686671501 | 0.011369044751071974 | 0.3772794577213896 |
| Night orders / assigned user (Q12) | 0.6501291742416994 | 0.74670584889563 | 0.0965766746539306 | 14.854997818945147 | 0.06696001601422705 | 0.12619333329363416 | 1.6609750493178335e-10 |
| Night GMV / assigned user | 308.5140680317673 | 355.0854682908333 | 46.571400259066024 | 15.095389508873435 | 32.03056105886523 | 61.11223945926682 | 3.473284514696809e-10 |
| Night AOV (conditional on ordering) | 474.54272205460296 | 475.5359407134696 | 0.9932186588666241 | 0.20930015627809162 | -4.189163552374633 | 6.175600870107881 | 0.7071809123366546 |
| Night variable margin / assigned user (pre-fixed) | 40.298439871782605 | 27.821053189875823 | -12.477386681906783 | -30.96245592039304 | -14.155448192643663 | -10.799325171169903 | 5.50278393640362e-48 |
| Night variable margin / order (pre-fixed) | 61.98528149238354 | 37.25838391519614 | -24.7268975771874 | -39.89156293534898 | -25.862695789601997 | -23.591099364772806 | 0.0 |
| Night contribution margin / assigned user | -5.405773831131601 | -24.576829319446738 | -19.171055488315137 | 354.64035468724046 | -20.49997389469436 | -17.842137081935913 | 4.880992627371461e-174 |
| Night contribution margin / order | -8.314922703533206 | -32.9136692257006 | -24.598746522167396 | 295.8385471426549 | -25.888407510024685 | -23.309085534310107 | 9.307166993739612e-299 |
| Total (Day+Night) net revenue / assigned user | 557.1440948521673 | 557.3239387145701 | 0.17984386240277672 | 0.032279595900686076 | -8.92709485641639 | 9.286782581221944 | 0.9691245812488299 |
| Total (Day+Night) variable margin / assigned user | 371.8356554683762 | 364.3706256043227 | -7.46502986405352 | -2.0076153952074183 | -13.77210549527846 | -1.1579542328285806 | 0.020352544308028533 |

![Novelty Decay](figures/05_novelty_decay.png)

## 5. Bonus Analyses: Daytime Halo (DiD) & 4-Week Forecast
- **Parallel trends (W1–W7 vs W8):** `p = 0.1212` (holds).

| outcome | spec | pre_control_mean | did_estimate | se_clustered | t_stat | p_value | ci_low | ci_high | lift_vs_pre_ctrl_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Daytime orders / user (8-wk period) | Main (no city FE) | 3.4141230504257964 | 0.03917875798819017 | 0.025549064510858692 | 1.533471332053613 | 0.1251597649162406 | -0.010896488291783316 | 0.08925400426816366 | 1.147549675554428 |
| Daytime orders / user (8-wk period) | Robustness (+ city FE) | 3.4141230504257964 | 0.03917875798818669 | 0.02554952077810535 | 1.5334439470880763 | 0.12516650759063727 | -0.010897382559157578 | 0.08925489853553095 | 1.147549675554326 |
| Daytime GMV / user (8-wk period, INR) | Main (no city FE) | 1972.910631996938 | 38.52646781640933 | 16.343371888499174 | 2.357314517423445 | 0.018407648698968496 | 6.494047529006579 | 70.55888810381208 | 1.9527730851860057 |
| Daytime GMV / user (8-wk period, INR) | Robustness (+ city FE) | 1972.910631996938 | 38.52646781640709 | 16.343663756144228 | 2.357272420140403 | 0.018409735799091394 | 6.493475478931785 | 70.5594601538824 | 1.9527730851858924 |
| Daytime variable margin / user (8-wk period, INR) | Main (no city FE) | 333.56922748062385 | 7.183363452899099 | 2.933489037095936 | 2.4487439230420334 | 0.014335532703684643 | 1.4338305911479816 | 12.932896314650215 | 2.1534850523093776 |
| Daytime variable margin / user (8-wk period, INR) | Robustness (+ city FE) | 333.56922748062385 | 7.183363452898691 | 2.9335414247269966 | 2.4487001929987042 | 0.014337273119650157 | 1.4337279132774592 | 12.932998992519924 | 2.153485052309255 |

![DiD Event Study](figures/06_did_event_study.png)

- **Winning forecast model:** `holt_winters_damped` (train D1–42, test D43–56).

| model | mae | rmse | mape_pct | pi80_coverage_pct | pi95_coverage_pct |
| --- | --- | --- | --- | --- | --- |
| holt_winters_damped | 15.4923567893328 | 20.26980791128116 | 3.116245048602681 | 92.85714285714286 | 100.0 |
| sarimax_100x100_7 | 18.29479824734357 | 25.48320857281139 | 3.730808187453288 | 92.85714285714286 | 92.85714285714286 |
| seasonal_naive_7d | 19.357142857142858 | 27.33260742357795 | 3.9121208305246236 | 85.71428571428571 | 92.85714285714286 |

![4-Week Forecast](figures/07_forecast_28d.png)

## 6. M7 AI Judgment Log Summary
Full log available in [../AI_JUDGMENT_LOG.md](../AI_JUDGMENT_LOG.md).