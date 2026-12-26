-- Q3. What share of orders since launch are night orders (%)?
SELECT COUNT(*) AS orders_since_launch,
       SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
       ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch;
