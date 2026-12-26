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
