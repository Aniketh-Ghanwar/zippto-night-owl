# Answer table - the 12 business questions

Every answer below is produced by the query underneath it (also in [`sql/`](../sql), results per question in `outputs/question_results/`).

## Q01 - How many delivered orders are there after cleaning (all 16 weeks)?

**Answer: 316,981 delivered orders**

```sql
-- Q1. How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders_after_cleaning
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED';
```

## Q02 - Net GMV (GMV minus refunds) by city since launch, ranked.

**Answer: Net GMV since launch, ranked: 1. Bengaluru Rs 32,123,772 | 2. Mumbai Rs 29,164,027 | 3. Gurugram Rs 17,017,373 | 4. Hyderabad Rs 16,815,853**

```sql
-- Q2. Net GMV (GMV minus refunds) by city since launch, ranked.
-- Refunds are linked to the ORIGINAL order, so they inherit its city and launch flag.
WITH delivered_since_launch AS (
    SELECT city, order_id, gmv
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch
),
refunds_since_launch AS (
    SELECT order_city AS city, SUM(refund_amount) AS refund_total
    FROM read_parquet('data/clean/refunds.parquet')
    WHERE order_since_launch
    GROUP BY order_city
)
SELECT d.city,
       ROUND(SUM(d.gmv), 2)                     AS gmv,
       ROUND(COALESCE(r.refund_total, 0), 2)    AS refunds,
       ROUND(SUM(d.gmv) - COALESCE(r.refund_total, 0), 2) AS net_gmv,
       RANK() OVER (ORDER BY SUM(d.gmv) - COALESCE(r.refund_total, 0) DESC) AS rank
FROM delivered_since_launch d
LEFT JOIN refunds_since_launch r USING (city)
GROUP BY d.city, r.refund_total
ORDER BY rank;
```

## Q03 - What share of orders since launch are night orders (%)?

**Answer: 29,343 of 173,726 orders since launch are night orders = 16.89%**

```sql
-- Q3. What share of orders since launch are night orders (%)?
SELECT COUNT(*) AS orders_since_launch,
       SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
       ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch;
```

## Q04 - Average order value (GMV) of night vs day orders since launch.

**Answer: Night AOV = Rs 475.08 (29,343 orders) vs Day AOV = Rs 575.30 (144,383 orders)**

```sql
-- Q4. Average order value (GMV) of night vs day orders since launch.
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS band,
       COUNT(*)            AS orders,
       ROUND(AVG(gmv), 2)  AS aov_gmv
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch
GROUP BY 1
ORDER BY 1 DESC;
```

## Q05 - On-time % (delivered within the promised minutes) for night and day orders since launch.

**Answer: Night on-time = 80.31% vs Day on-time = 66.58%**

```sql
-- Q5. On-time % (delivered within the promised minutes) night vs day since launch.
-- Night orders promise 15 min, day orders promise 10 min.
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS band,
       COUNT(*) AS orders,
       ROUND(100.0 * AVG(CASE WHEN on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch
GROUP BY 1
ORDER BY 1 DESC;
```

## Q06 - Contribution margin per order for night and day orders since launch (net revenue after discounts, minus rider, packaging and night store cost, including store-nights with no orders).

**Answer: Night: Rs -631,513 over 29,343 orders = Rs -21.52 per order. Day: Rs 14,030,314 over 144,383 orders = Rs 97.17 per order.**

```sql
-- Q6. Contribution margin per order, night vs day, since launch.
-- Net revenue = 22% x (GMV - discount) + delivery fee   (cost_sheet.json)
-- Night store cost = Rs 2,300 x night-enabled stores x EVERY night since launch
-- (including store-nights with zero orders), spread over night orders.
WITH delivered_since_launch AS (
    SELECT is_night, net_revenue, rider_cost, packaging_cost
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch
),
band_totals AS (
    SELECT is_night,
           COUNT(*)             AS orders,
           SUM(net_revenue)     AS net_revenue,
           SUM(rider_cost)      AS rider_cost,
           SUM(packaging_cost)  AS packaging_cost
    FROM delivered_since_launch
    GROUP BY is_night
),
store_night_cost AS (
    SELECT SUM(night_store_cost) AS total_night_store_cost
    FROM read_parquet('data/clean/store_nights.parquet')
)
SELECT CASE WHEN b.is_night THEN 'night' ELSE 'day' END AS band,
       b.orders,
       ROUND(b.net_revenue, 2)    AS net_revenue,
       ROUND(b.rider_cost, 2)     AS rider_cost,
       ROUND(b.packaging_cost, 2) AS packaging_cost,
       ROUND(CASE WHEN b.is_night THEN s.total_night_store_cost ELSE 0 END, 2) AS night_store_cost,
       ROUND(b.net_revenue - b.rider_cost - b.packaging_cost
             - CASE WHEN b.is_night THEN s.total_night_store_cost ELSE 0 END, 2) AS contribution_margin,
       ROUND((b.net_revenue - b.rider_cost - b.packaging_cost
             - CASE WHEN b.is_night THEN s.total_night_store_cost ELSE 0 END) / b.orders, 2) AS margin_per_order
FROM band_totals b
CROSS JOIN store_night_cost s
ORDER BY b.is_night DESC;
```

## Q07 - Which city has the most negative contribution margin per night order?

**Answer: Hyderabad is the most negative: Rs -52.14 per night order (5,061 night orders). Others: Gurugram Rs -50.65, Mumbai Rs -9.41, Bengaluru Rs -1.77**

```sql
-- Q7. Which city has the most negative contribution margin per night order?
-- Same margin build-up as Q6, per city, night orders only (since launch).
WITH night_orders AS (
    SELECT city, net_revenue, rider_cost, packaging_cost
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch AND is_night
),
night_store_cost_by_city AS (
    SELECT city, SUM(night_store_cost) AS night_store_cost
    FROM read_parquet('data/clean/store_nights.parquet')
    GROUP BY city
),
per_city AS (
    SELECT n.city,
           COUNT(*)             AS night_orders,
           SUM(n.net_revenue)   AS net_revenue,
           SUM(n.rider_cost)    AS rider_cost,
           SUM(n.packaging_cost) AS packaging_cost,
           c.night_store_cost
    FROM night_orders n
    JOIN night_store_cost_by_city c USING (city)
    GROUP BY n.city, c.night_store_cost
)
SELECT city,
       night_orders,
       ROUND(night_store_cost, 2) AS night_store_cost,
       ROUND(net_revenue - rider_cost - packaging_cost - night_store_cost, 2) AS contribution_margin,
       ROUND((net_revenue - rider_cost - packaging_cost - night_store_cost) / night_orders, 2) AS margin_per_order
FROM per_city
ORDER BY margin_per_order ASC;
```

## Q08 - Night repeat rate: of customers with a night order since launch, what % placed 2 or more?

**Answer: 8,968 customers have a night order since launch; 7,687 placed 2+ -> repeat rate 85.72%**

```sql
-- Q8. Night repeat rate: of customers with a night order since launch,
-- what % placed 2 or more night orders?
WITH night_customers AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch AND is_night
    GROUP BY customer_id
)
SELECT COUNT(*)  AS night_customers,
       SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
       ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS repeat_rate_pct,
       ROUND(AVG(night_orders), 3) AS avg_night_orders_per_night_customer
FROM night_customers;
```

## Q09 - Refund rate (refunded GMV as % of GMV) for night and day orders since launch.

**Answer: Night refund rate = 2.72% vs Day refund rate = 1.81%**

```sql
-- Q9. Refund rate (refunded GMV as % of GMV), night vs day, since launch.
-- Refunds are attributed to the ORIGINAL order's hour band (the refund row
-- itself is stamped ~6h after the order and would land in the wrong band 43% of the time).
WITH gmv_by_band AS (
    SELECT is_night, SUM(gmv) AS gmv
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch
    GROUP BY is_night
),
refunds_by_band AS (
    SELECT order_is_night AS is_night, SUM(refund_amount) AS refunded
    FROM read_parquet('data/clean/refunds.parquet')
    WHERE order_since_launch
    GROUP BY order_is_night
)
SELECT CASE WHEN g.is_night THEN 'night' ELSE 'day' END AS band,
       ROUND(g.gmv, 2)      AS gmv,
       ROUND(r.refunded, 2) AS refunded_gmv,
       ROUND(100.0 * r.refunded / g.gmv, 2) AS refund_rate_pct
FROM gmv_by_band g
JOIN refunds_by_band r USING (is_night)
ORDER BY g.is_night DESC;
```

## Q10 - How many duplicate order rows did you remove?

**Answer: 3,702 duplicate rows in the raw file (the pipeline's dedup step removed 3,685 after test rows were dropped first; 17 copies belonged to test rows)**

```sql
-- Q10. How many duplicate order rows did you remove?
-- Counted on the RAW file: extra rows that share an order_id with another row.
-- (The cleaning pipeline removes test rows first, so its dedup step removes 3,685;
--  the other 17 copies were copies of test rows already deleted.)
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_in_raw
FROM read_csv('data/raw/orders.csv', all_varchar=true);
```

## Q11 - How many raw rows have timestamps in UTC?

**Answer: 102,224 raw rows have UTC timestamps - all of them from legacy_pos (they end with 'Z'); the other 238,025 app rows are already IST**

```sql
-- Q11. How many raw rows have timestamps in UTC?
-- legacy_pos exports end with 'Z' (UTC); app rows are naive local time (IST).
SELECT COUNT(*) AS utc_rows,
       COUNT(DISTINCT source_system) AS source_systems_on_utc
FROM read_csv('data/raw/orders.csv', all_varchar=true)
WHERE ends_with(created_at, 'Z');
```

## Q12 - Experiment: night orders per assigned user in the free-delivery and control groups since launch, and the % lift.

**Answer: Free delivery: 0.747 night orders per user (15,754 orders / 21,098 users). Control: 0.650 (13,589 / 20,902). Lift = +14.9%**

```sql
-- Q12. Night orders per assigned user, free_delivery vs control, since launch.
-- (The % lift is computed from the two per-user rates.)
WITH per_user AS (
    SELECT e.customer_id,
           e.experiment_group,
           COALESCE(n.night_orders, 0) AS night_orders
    FROM read_parquet('data/clean/experiment.parquet') e
    LEFT JOIN (
        SELECT customer_id, COUNT(*) AS night_orders
        FROM read_parquet('data/clean/orders.parquet')
        WHERE status = 'DELIVERED' AND since_launch AND is_night
        GROUP BY customer_id
    ) n USING (customer_id)
)
SELECT experiment_group,
       COUNT(*)                 AS assigned_users,
       SUM(night_orders)        AS night_orders,
       ROUND(AVG(night_orders), 4) AS night_orders_per_user
FROM per_user
GROUP BY experiment_group
ORDER BY experiment_group;
```
