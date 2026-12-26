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
