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
