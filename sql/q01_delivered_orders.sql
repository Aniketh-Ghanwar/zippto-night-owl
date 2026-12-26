-- Q1. How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders_after_cleaning
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED';
