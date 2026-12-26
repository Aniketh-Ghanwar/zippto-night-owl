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
